#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""将 测试数据集.txt 转为与 v5.csv 同列结构的 CSV，仅填充 ocr_standard_answer。"""
from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
INPUT_TXT = HERE / '测试数据集.txt'
TEMPLATE_CSV = HERE / 'v5.csv'
OUTPUT_CSV = HERE / '测试数据集.csv'

_LINE_RE = re.compile(r'^数据\d+[：:]\s*(\{.*\})\s*$')


def _decode_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ('utf-8-sig', 'utf-8', 'gb18030', 'gbk'):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError('unknown', b'', 0, 1, f'无法解码 {path}')


def _read_fieldnames(template: Path) -> list[str]:
    return list(csv.reader(io.StringIO(_decode_text(template))))[0]


def _parse_lines(path: Path) -> list[dict]:
    records: list[dict] = []
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line:
            continue
        m = _LINE_RE.match(line)
        if not m:
            raise ValueError(f'无法解析行: {line[:80]}...')
        records.append(json.loads(m.group(1)))
    return records


def main() -> None:
    if not INPUT_TXT.is_file():
        raise SystemExit(f'缺少 {INPUT_TXT}')
    if not TEMPLATE_CSV.is_file():
        raise SystemExit(f'缺少 {TEMPLATE_CSV}')

    fieldnames = _read_fieldnames(TEMPLATE_CSV)
    rows: list[dict[str, str]] = []

    for rec in _parse_lines(INPUT_TXT):
        for item in rec.get('items') or []:
            answer = (item.get('answer') or '').strip()
            row = {k: '' for k in fieldnames}
            row['ocr_standard_answer'] = answer
            rows.append(row)

    with open(OUTPUT_CSV, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)

    print(f'已写入: {OUTPUT_CSV}（{len(rows)} 行）')


if __name__ == '__main__':
    main()
