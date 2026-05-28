#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
将 v4.csv（古诗词类 OCR 样本）与 wrong_format.csv（非古诗词/散文案例）纵向合并为 v5.csv。

- v4 来源行：wrong_format = 0
- wrong_format.csv 来源行：保持其 wrong_format = 1（列已存在则不改）

用法（在项目根或本目录）：
    python data/merge_v4_wrong_format_to_v5.py
"""
from __future__ import annotations

import csv
import io
from pathlib import Path

HERE = Path(__file__).resolve().parent
V4 = HERE / 'v4.csv'
WRONG_FORMAT = HERE / 'wrong_format.csv'
OUT = HERE / 'v5.csv'


def _read(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    raw = path.read_bytes()
    text: str | None = None
    for enc in ('utf-8-sig', 'utf-8', 'gb18030', 'gbk'):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise UnicodeDecodeError('unknown', b'', 0, 1, '无法解码 CSV')

    f = io.StringIO(text)
    r = csv.DictReader(f)
    fn = list(r.fieldnames or [])
    rows = [dict(row) for row in r]
    return fn, rows


def _write(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, '') for k in fieldnames})


def main() -> None:
    if not V4.is_file():
        raise SystemExit(f'缺少 {V4}')
    if not WRONG_FORMAT.is_file():
        raise SystemExit(f'缺少 {WRONG_FORMAT}')

    fn_v4, rows_v4 = _read(V4)
    fn_wf, rows_wf = _read(WRONG_FORMAT)

    # 列：先 v4 顺序，再补上 wrong_format 里多出的列
    extra = [c for c in fn_wf if c not in fn_v4]
    fieldnames = fn_v4 + extra
    if 'wrong_format' not in fieldnames:
        fieldnames.append('wrong_format')

    out_rows: list[dict[str, str]] = []

    for row in rows_v4:
        r = {k: row.get(k, '') for k in fieldnames}
        r['wrong_format'] = '0'
        out_rows.append(r)

    for row in rows_wf:
        r = {k: row.get(k, '') for k in fieldnames}
        # wrong_format.csv 中应为 1；缺列时默认 1
        v = (r.get('wrong_format') or '').strip()
        r['wrong_format'] = v if v in ('0', '1') else '1'
        out_rows.append(r)

    _write(OUT, fieldnames, out_rows)
    print(f'已写入: {OUT}  （v4={len(rows_v4)} 行 wrong_format=0，'
          f'wrong_format.csv={len(rows_wf)} 行 wrong_format=1，合计 {len(out_rows)} 行）')


if __name__ == '__main__':
    main()
