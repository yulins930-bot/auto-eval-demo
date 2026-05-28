#!/usr/bin/env python3
"""
古诗词答案卷 OCR 结构化提取 — 仅生成数据集（不做大模型调用）。

支持两种输入：
- 单个 TSV 文件：每行 trace_id \\t request_body \\t response_body
- 目录（默认 ./e2e_logs）：递归读取各分区下的 part-* 文件，流式写出，适合大数据

用法：
    python extract.py                          # 默认读当前目录下的 e2e_logs，写出 data/structured_blanks.csv
    python extract.py -o data/structured_blanks.csv
    python extract.py 样本.tsv -o out.csv
    python extract.py e2e_logs -o data/structured_blanks.csv --include-student

prepare_dataset.py 与「目录模式」等价，可任选其一。
"""

import argparse
import csv
import itertools
import json
import re
import sys
from pathlib import Path


def clean_stem(raw_stem: str) -> str:
    """清理题干文本"""
    if not raw_stem:
        return ""
    s = raw_stem
    s = re.sub(r'\\?\\?ifly_answer_\d+', '____', s)
    s = s.replace('\\\\', '').replace('\\ ', ' ')
    s = re.sub(r'\s+', ' ', s)
    return s.strip()


def extract_from_request(trace_id: str, req: dict) -> list[dict]:
    """从 request_body 提取每个填空位信息"""
    rows = []
    content_infos = req.get('contentInfos', [])
    template_infos = req.get('templateInfos', [])

    coord_map = {}
    for tpl in template_infos:
        page_idx = tpl.get('pageIndex', 0)
        img_url = tpl.get('image', {}).get('imageData', '')
        for layout in tpl.get('layoutInfos', []):
            for sub_layout in layout.get('subLayoutInfo', []):
                for area in sub_layout.get('answerAreas', []):
                    area_id = area.get('id', '')
                    coords = area.get('coords', [{}])
                    coord_map[area_id] = {
                        'coords': coords[0] if coords else {},
                        'img_url': img_url,
                        'page_index': page_idx,
                    }

    global_blank_seq = 0

    for ci in content_infos:
        topic_id = ci.get('id', '')
        topic_detail = ci.get('topicDetail', {})
        topic_title = clean_stem(topic_detail.get('stem', ''))

        for st in topic_detail.get('subTopicDetails', []):
            sub_topic_id = st.get('id', '')
            sub_topic_stem = clean_stem(st.get('stem', ''))

            for ans in st.get('answers', []):
                blank_idx = ans.get('id', '')
                standard_answers = ans.get('standardAnswer', [])
                ocr_text = standard_answers[0] if standard_answers else ''

                coord_info = _find_coord(coord_map, topic_id, sub_topic_id, blank_idx)

                rows.append({
                    'trace_id': trace_id,
                    'topic_id': topic_id,
                    'topic_title': topic_title,
                    'sub_topic_id': sub_topic_id,
                    'sub_topic_stem': sub_topic_stem,
                    'blank_index_in_topic': blank_idx,
                    'global_blank_seq': global_blank_seq,
                    'ocr_standard_answer': ocr_text,
                    'answer_img_url': coord_info.get('img_url', ''),
                    'answer_img_page': coord_info.get('page_index', ''),
                    'blank_coord': json.dumps(coord_info.get('coords', {}), ensure_ascii=False),
                })
                global_blank_seq += 1

    return rows


def _find_coord(coord_map, topic_id, sub_topic_id, blank_idx):
    """模糊匹配坐标"""
    blank_idx_str = str(blank_idx)
    sub_str = str(sub_topic_id)

    for area_id, info in coord_map.items():
        parts = area_id.split('_')
        if len(parts) >= 4:
            if (topic_id in parts[1:3] and
                    parts[-1] == blank_idx_str and
                    sub_str in parts):
                return info

    for area_id, info in coord_map.items():
        if area_id.endswith(f'_{blank_idx_str}'):
            if f'_{topic_id}_' in area_id:
                return info
    return {}


def extract_student_from_response(resp: dict) -> dict:
    """
    从 response_body 提取学生卷 OCR。
    用 (topic_id, blank_index_in_topic) 做 key 避免跨大题冲突。
    """
    student_map = {}

    for cr in resp.get('correctResults', []):
        cr_id = cr.get('id', '')
        cr_parts = cr_id.split('_')
        cr_topic_id = cr_parts[1] if len(cr_parts) >= 2 else ''

        rd = cr.get('resultDetail', {})
        for str_result in rd.get('subTopicResults', []):
            for area in str_result.get('answerAreas', []):
                idx = area.get('index', '')
                std_answers = area.get('standardAnswers', [])
                hand_infos = area.get('handInfos', [])

                student_ocr = ''
                student_conf = 0.0
                candidates_json = '[]'

                if hand_infos:
                    ua = hand_infos[0].get('userAnswer', {})
                    student_ocr = ua.get('content', '')
                    student_conf = ua.get('conf', 0.0)
                    candidates_json = json.dumps(ua.get('candidates', []), ensure_ascii=False)

                score_info = area.get('correctInfo', {}).get('scoreInfo', {})
                score = score_info.get('wholeScore', None)

                key = (cr_topic_id, idx)
                student_map[key] = {
                    'student_ocr': student_ocr,
                    'student_conf': student_conf,
                    'student_score': score,
                    'student_candidates': candidates_json,
                    'standard_answers_in_resp': json.dumps(std_answers, ensure_ascii=False),
                }

    return student_map


def process_tsv(input_path, output_path, include_student=False):
    fieldnames = [
        'trace_id', 'topic_id', 'topic_title',
        'sub_topic_id', 'sub_topic_stem',
        'blank_index_in_topic', 'global_blank_seq',
        'ocr_standard_answer',
        'answer_img_url', 'answer_img_page', 'blank_coord',
    ]
    if include_student:
        fieldnames += [
            'student_ocr', 'student_conf', 'student_score',
            'student_candidates', 'standard_answers_in_resp',
        ]

    all_rows = []
    parse_errors = 0

    with open(input_path, 'r', encoding='utf-8') as f:
        reader = csv.reader(f, delimiter='\t')
        header = next(reader, None)

        first_row = header
        if header and header[0].lower().replace('_', '').replace(' ', '') in (
                'traceid', 'id', 'trace'):
            first_row = None

        row_iter = itertools.chain([first_row], reader) if first_row else reader

        for line_no, row in enumerate(row_iter, start=1):
            if not row or len(row) < 2:
                continue

            trace_id = row[0].strip()
            req_str = row[1].strip()
            resp_str = row[2].strip() if len(row) >= 3 else ''

            try:
                req = json.loads(req_str)
                extracted = extract_from_request(trace_id, req)
            except json.JSONDecodeError:
                print(f"[ERROR] line={line_no} trace={trace_id[:20]}... request 解析失败")
                parse_errors += 1
                continue

            if include_student and resp_str:
                try:
                    resp = json.loads(resp_str)
                    student_map = extract_student_from_response(resp)
                    for r in extracted:
                        key = (r['topic_id'], r['blank_index_in_topic'])
                        si = student_map.get(key, {})
                        r['student_ocr'] = si.get('student_ocr', '')
                        r['student_conf'] = si.get('student_conf', '')
                        r['student_score'] = si.get('student_score', '')
                        r['student_candidates'] = si.get('student_candidates', '[]')
                        r['standard_answers_in_resp'] = si.get(
                            'standard_answers_in_resp', '[]')
                except json.JSONDecodeError:
                    pass

            all_rows.extend(extracted)

    print(f"\n结构化完成：{len(all_rows)} 个填空，{parse_errors} 条解析失败")

    with open(output_path, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(all_rows)

    print(f"输出: {output_path}  ({len(all_rows)} 行)")


def main():
    parser = argparse.ArgumentParser(
        description='古诗词答案卷 OCR 结构化提取（数据集）。默认读取当前目录下的 e2e_logs 目录。',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python extract.py
  python extract.py -o data/structured_blanks.csv
  python extract.py 样本.tsv -o out.csv
  python extract.py e2e_logs -o data/structured_blanks.csv --include-student

prepare_dataset.py 与指定目录时的行为相同（流式）。
""",
    )
    parser.add_argument(
        'input',
        nargs='?',
        default=None,
        help='TSV 文件，或含 part-* 的目录（省略时默认使用当前目录下的 e2e_logs）',
    )
    parser.add_argument('-o', '--output', default='data/structured_blanks.csv')
    parser.add_argument('--include-student', action='store_true',
                        help='同时提取学生卷 OCR（从 response_body）')
    parser.add_argument(
        '--max-files',
        type=int,
        default=None,
        help='仅目录模式：最多处理前 N 个非空 part 文件（调试）',
    )
    parser.add_argument(
        '--max-lines',
        type=int,
        default=None,
        help='仅目录模式：最多处理 N 行 TSV（调试）',
    )
    parser.add_argument(
        '--error-log',
        type=Path,
        default=None,
        help='仅目录模式：解析失败行写入该文件',
    )
    args = parser.parse_args()

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)

    root = args.input
    if root is None:
        root = Path('e2e_logs')
    else:
        root = Path(root)

    root = root.resolve()

    if not root.exists():
        parser.print_help()
        print(
            f'\n错误: 不存在 {root}。请放置 e2e_logs 目录或指定 TSV/目录路径。',
            file=sys.stderr,
        )
        sys.exit(2)

    if root.is_dir():
        from prepare_dataset import prepare_dataset

        stats = prepare_dataset(
            root,
            Path(args.output).resolve(),
            include_student=args.include_student,
            max_files=args.max_files,
            max_lines=args.max_lines,
            error_log=args.error_log,
        )
        print('完成。')
        print(f"  输出: {stats['output_path']}")
        print(f"  目录下 part 文件数: {stats['files_scanned']}")
        print(f"  实际使用文件数: {stats['files_used']}")
        print(f"  读取 TSV 行数: {stats['lines_read']}")
        print(f"  写出填空行数: {stats['blanks_written']}")
        print(f"  JSON/列解析失败: {stats['parse_errors']}")
        if stats['stopped_by_limit']:
            print('  （因 --max-lines 提前结束）')
        return

    process_tsv(str(root), args.output, include_student=args.include_student)


if __name__ == '__main__':
    main()
