#!/usr/bin/env python3
"""将语文错别字评测集从宽表（biezi_N/cuozi_N）迁移为 v2（judge_gt 串）。"""
from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

V2_COLUMNS = [
    "trace_id",
    "image",
    "正确答案",
    "ocr识别结果",
    "judge_gt",
    "judge",
    "explanation",
]

# 仅匹配人工列 biezi_N / cuozi_N（不含 biezi_ocr_N、biezi_ai_N）
_POS_RE = re.compile(r"^(biezi|cuozi)_(\d+)$", re.I)


def _read_table(path: Path) -> Tuple[List[str], List[Dict[str, str]]]:
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            cols = list(reader.fieldnames or [])
            return cols, [dict(r) for r in reader]
    if path.suffix.lower() in (".xlsx", ".xlsm", ".xls"):
        import openpyxl

        wb = openpyxl.load_workbook(path, data_only=True)
        ws = wb.active
        rows_iter = ws.iter_rows(values_only=True)
        header = [str(c).strip() if c is not None else "" for c in next(rows_iter)]
        out: List[Dict[str, str]] = []
        for rv in rows_iter:
            row = {
                header[i]: ("" if rv[i] is None else str(rv[i]).strip())
                for i in range(len(header))
            }
            out.append(row)
        return header, out
    raise SystemExit(f"不支持的格式: {path.suffix}")


def _write_csv(path: Path, rows: List[Dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=V2_COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def _collect_human_labels(row: Dict[str, str]) -> Dict[int, Tuple[str, str]]:
    labels: Dict[int, Tuple[str, str]] = {}
    for key in row:
        m = _POS_RE.match(key.strip())
        if not m:
            continue
        kind, pos = m.group(1).lower(), int(m.group(2))
        b, c = labels.get(pos, ("", ""))
        val = (row.get(key) or "").strip()
        if kind == "biezi":
            b = val
        else:
            c = val
        labels[pos] = (b, c)
    return labels


def _char_verdict(b: str, c: str) -> Optional[str]:
    if b == "1" and c == "1":
        return None
    if b == "1":
        return "b"
    if c == "1":
        return "c"
    if b == "0" and c == "0":
        return "a"
    return None


def build_judge_gt(row: Dict[str, str]) -> Tuple[str, List[str]]:
    """按「正确答案」字数生成 judge_gt；字位 N 对应 biezi_N / cuozi_N。"""
    warnings: List[str] = []
    gt = (row.get("正确答案") or "").replace(" ", "")
    n = len(gt)
    if n == 0:
        return "", ["正确答案为空"]

    human = _collect_human_labels(row)
    parts: List[str] = []
    for i in range(1, n + 1):
        b, c = human.get(i, ("", ""))
        v = _char_verdict(b, c)
        if v:
            parts.append(v)
            continue
        parts.append("?")
        warnings.append(f"字位{i}无有效人工标注(biezi={b!r}, cuozi={c!r})")

    return "".join(parts), warnings


def migrate_row(row: Dict[str, str], row_idx: int) -> Tuple[Dict[str, str], List[str]]:
    judge_gt, warns = build_judge_gt(row)
    out = {
        "trace_id": (row.get("trace_id") or "").strip(),
        "image": row.get("image") or "",
        "正确答案": (row.get("正确答案") or "").replace(" ", ""),
        "ocr识别结果": (row.get("ocr识别结果") or "").replace(" ", ""),
        "judge_gt": judge_gt,
        "judge": (row.get("judge") or "").strip(),
        "explanation": (row.get("explanation") or "").strip(),
    }
    if not out["trace_id"]:
        warns.append("trace_id 为空")
    if "?" in judge_gt:
        warns.append("含未标注字位 ?")
    return out, [f"行{row_idx}: {w}" for w in warns]


def annotate_xlsx_with_judge_gt(
    src: Path,
    dst: Path,
    migrated_rows: List[Dict[str, str]],
) -> None:
    """在 xlsx 末尾追加 judge_gt 列（保留内嵌图），供跑批上传。"""
    import openpyxl

    shutil.copy2(src, dst)
    wb = openpyxl.load_workbook(dst)
    ws = wb.active
    col = ws.max_column + 1
    ws.cell(1, col, "judge_gt")
    for i, row in enumerate(migrated_rows):
        ws.cell(i + 2, col, row.get("judge_gt", ""))
    wb.save(dst)


def migrate_file(
    src: Path,
    dst: Path,
    report_path: Optional[Path] = None,
    *,
    annotate_xlsx: Optional[Path] = None,
) -> Dict[str, Any]:
    _, rows = _read_table(src)
    out_rows: List[Dict[str, str]] = []
    all_warns: List[str] = []
    stats: Dict[str, Any] = {
        "total": len(rows),
        "need_review": 0,
        "max_answer_len": 0,
    }

    for i, row in enumerate(rows, start=2):
        gt = (row.get("正确答案") or "").replace(" ", "")
        stats["max_answer_len"] = max(stats["max_answer_len"], len(gt))
        migrated, warns = migrate_row(row, i)
        out_rows.append(migrated)
        all_warns.extend(warns)
        if "?" in migrated["judge_gt"]:
            stats["need_review"] += 1

    _write_csv(dst, out_rows)

    if annotate_xlsx:
        annotate_xlsx_with_judge_gt(src, annotate_xlsx, out_rows)

    if report_path:
        lines = [
            f"源文件: {src}",
            f"输出 CSV: {dst}",
            f"行数: {stats['total']}",
            f"标答最长: {stats['max_answer_len']} 字",
            f"含 ? 需复核: {stats['need_review']} 行",
            "",
            "明细:",
            *all_warns[:500],
        ]
        if len(all_warns) > 500:
            lines.append(f"... 另有 {len(all_warns) - 500} 条警告")
        if annotate_xlsx:
            lines.insert(3, f"输出 XLSX(含图): {annotate_xlsx}")
        report_path.write_text("\n".join(lines), encoding="utf-8")

    stats["warnings"] = len(all_warns)
    return stats


def main() -> None:
    ap = argparse.ArgumentParser(description="语文错别字评测集 → v2")
    ap.add_argument("source", type=Path, help="sample.xlsx 或 CSV")
    ap.add_argument("-o", "--output", type=Path, required=True, help="输出窄表 CSV")
    ap.add_argument("--report", type=Path, default=None, help="迁移报告")
    ap.add_argument(
        "--annotate-xlsx",
        type=Path,
        default=None,
        help="复制源 xlsx 并在末尾追加 judge_gt 列（保留切图）",
    )
    args = ap.parse_args()
    stats = migrate_file(
        args.source,
        args.output,
        args.report,
        annotate_xlsx=args.annotate_xlsx,
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
