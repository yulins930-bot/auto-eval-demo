#!/usr/bin/env python3
"""
从 e2e_logs（Spark 分区目录）读取 TSV，清洗并输出「每填空一行」的结构化 CSV。

每行原始格式：trace_id \\t request_body \\t response_body（与任务指导一致）

与 extract.py 共用同一套解析逻辑，本脚本面向大目录流式写出，避免一次性占满内存。

用法：
    python prepare_dataset.py e2e_logs -o data/e2e_structured_blanks.csv
    python prepare_dataset.py e2e_logs -o out.csv --include-student
    # 调试：只处理少量文件/行
    python prepare_dataset.py e2e_logs -o sample.csv --max-files 1 --max-lines 50
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from extract import extract_from_request, extract_student_from_response


def iter_part_files(root: Path) -> list[Path]:
    """收集所有分区下的 part 数据文件（排除 _SUCCESS、空分区）。"""
    files: list[Path] = []
    for p in sorted(root.rglob("part-*")):
        if not p.is_file() or p.name.startswith(("_", ".")):
            continue
        try:
            if p.stat().st_size == 0:
                continue
        except OSError:
            continue
        files.append(p)
    return files


def prepare_dataset(
    input_root: Path,
    output_path: Path,
    *,
    include_student: bool = False,
    max_files: int | None = None,
    max_lines: int | None = None,
    error_log: Path | None = None,
) -> dict:
    fieldnames = [
        "trace_id",
        "topic_id",
        "topic_title",
        "sub_topic_id",
        "sub_topic_stem",
        "blank_index_in_topic",
        "global_blank_seq",
        "ocr_standard_answer",
        "answer_img_url",
        "answer_img_page",
        "blank_coord",
    ]
    if include_student:
        fieldnames += [
            "student_ocr",
            "student_conf",
            "student_score",
            "student_candidates",
            "standard_answers_in_resp",
        ]

    output_path = Path(output_path).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    files = iter_part_files(input_root)
    if max_files is not None:
        files = files[: max(0, max_files)]

    total_blanks = 0
    total_lines = 0
    parse_errors = 0
    files_used = 0
    stopped_by_limit = False

    err_f = open(error_log, "w", encoding="utf-8") if error_log else None

    with open(output_path, "w", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(
            fieldnames=fieldnames, extrasaction="ignore", f=out
        )
        writer.writeheader()

        global_seq = 0

        for fp in files:
            files_used += 1
            with open(fp, "r", encoding="utf-8") as f:
                for line_no, line in enumerate(f, start=1):
                    if max_lines is not None and total_lines >= max_lines:
                        stopped_by_limit = True
                        break

                    line = line.rstrip("\n\r")
                    if not line:
                        continue

                    total_lines += 1
                    row = line.split("\t")
                    if len(row) < 2:
                        parse_errors += 1
                        if err_f:
                            err_f.write(
                                f"{fp}\tline={line_no}\treason=too_few_columns\n"
                            )
                        continue

                    trace_id = row[0].strip()
                    req_str = row[1].strip()
                    resp_str = row[2].strip() if len(row) >= 3 else ""

                    try:
                        req = json.loads(req_str)
                    except json.JSONDecodeError as e:
                        parse_errors += 1
                        if err_f:
                            err_f.write(
                                f"{fp}\tline={line_no}\ttrace={trace_id}\t"
                                f"reason=request_json:{e}\n"
                            )
                        continue

                    extracted = extract_from_request(trace_id, req)
                    for r in extracted:
                        r["global_blank_seq"] = global_seq
                        global_seq += 1

                    if include_student and resp_str:
                        try:
                            resp = json.loads(resp_str)
                            student_map = extract_student_from_response(resp)
                            for r in extracted:
                                key = (r["topic_id"], r["blank_index_in_topic"])
                                si = student_map.get(key, {})
                                r["student_ocr"] = si.get("student_ocr", "")
                                r["student_conf"] = si.get("student_conf", "")
                                r["student_score"] = si.get("student_score", "")
                                r["student_candidates"] = si.get(
                                    "student_candidates", "[]"
                                )
                                r["standard_answers_in_resp"] = si.get(
                                    "standard_answers_in_resp", "[]"
                                )
                        except json.JSONDecodeError:
                            pass

                    for r in extracted:
                        writer.writerow(r)
                    total_blanks += len(extracted)

                    if stopped_by_limit:
                        break

            if stopped_by_limit:
                break

    if err_f:
        err_f.close()

    return {
        "output_path": str(output_path),
        "files_scanned": len(iter_part_files(input_root)),
        "files_used": files_used,
        "lines_read": total_lines,
        "blanks_written": total_blanks,
        "parse_errors": parse_errors,
        "stopped_by_limit": stopped_by_limit,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="从 e2e_logs 目录结构化导出填空 CSV（Step 1 数据集）"
    )
    parser.add_argument(
        "input",
        type=Path,
        help="e2e_logs 根目录（其下含 part=日期/part-00000-* 等）",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("data/e2e_structured_blanks.csv"),
        help="输出 CSV 路径",
    )
    parser.add_argument(
        "--include-student",
        action="store_true",
        help="同时从 response_body 合并学生卷 OCR 字段",
    )
    parser.add_argument(
        "--max-files",
        type=int,
        default=None,
        help="最多处理前 N 个 part 文件（调试用）",
    )
    parser.add_argument(
        "--max-lines",
        type=int,
        default=None,
        help="最多处理 N 行 TSV（调试用，跨文件累计）",
    )
    parser.add_argument(
        "--error-log",
        type=Path,
        default=None,
        help="解析失败行写入该路径（TSV：文件、行号、原因）",
    )
    args = parser.parse_args()

    root = args.input.resolve()
    if not root.is_dir():
        print(f"错误：目录不存在 {root}", file=sys.stderr)
        sys.exit(1)

    stats = prepare_dataset(
        root,
        args.output.resolve(),
        include_student=args.include_student,
        max_files=args.max_files,
        max_lines=args.max_lines,
        error_log=args.error_log,
    )

    print("完成。")
    print(f"  输出: {stats['output_path']}")
    print(f"  目录下 part 文件数: {stats['files_scanned']}")
    print(f"  实际使用文件数: {stats['files_used']}")
    print(f"  读取 TSV 行数: {stats['lines_read']}")
    print(f"  写出填空行数: {stats['blanks_written']}")
    print(f"  JSON/列解析失败: {stats['parse_errors']}")
    if stats["stopped_by_limit"]:
        print("  （因 --max-lines 提前结束）")


if __name__ == "__main__":
    main()
