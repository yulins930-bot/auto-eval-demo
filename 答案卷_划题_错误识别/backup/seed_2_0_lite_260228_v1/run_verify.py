# -*- coding: utf-8 -*-
"""
==========================================
古诗词 OCR 标答质检 — 火山方舟 Seed（OpenAI 兼容）
==========================================

模型：`doubao-seed-2-0-lite-260215`（方舟控制台「模型 ID」；若只用接入点，请改为 ep-xxxx）

环境变量：ARK_API_KEY（或 VOLCENGINE_API_KEY）
网关：https://ark.cn-beijing.volces.com/api/v3

使用方式（在项目根目录）：
    python model_runs/seed_2_0_lite_260228_v0/run_verify.py

输出：本目录 result.csv
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

_THIS = Path(__file__).resolve().parent
_PROJECT_ROOT = _THIS.parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from llm_verify_core import (
    default_max_workers,
    load_csv_rows,
    resolve_api_key,
    verify_with_llm,
    write_verified_csv,
)

PROVIDER = 'gpt'

API_KEY = 'cd24a06c-4822-4100-a241-80681e6577db'
# 须与火山方舟控制台开通的模型一致；错误示例 seed-2-0-lite-260228 会 404
MODEL_NAME = 'doubao-seed-2-0-lite-260215'

MAX_ROWS = None

INPUT_CSV = _PROJECT_ROOT / 'data' / 'sample_2.csv'
OUTPUT_CSV = _THIS / 'result.csv'

OPENAI_BASE_URL = 'https://ark.cn-beijing.volces.com/api/v3'
GROUP_BY_SUBTOPIC = True
MAX_WORKERS = 24


def main() -> None:
    api_key = resolve_api_key(
        PROVIDER,
        API_KEY,
        env_fallback=('ARK_API_KEY', 'VOLCENGINE_API_KEY'),
    )
    if not api_key:
        print(
            '请设置环境变量 ARK_API_KEY（或 VOLCENGINE_API_KEY），或在脚本中填写 API_KEY。',
            file=sys.stderr,
        )
        sys.exit(1)

    if not INPUT_CSV.is_file():
        print(f'找不到输入文件: {INPUT_CSV}', file=sys.stderr)
        sys.exit(1)

    rows = load_csv_rows(INPUT_CSV, MAX_ROWS)
    if not rows:
        print('输入 CSV 无数据行', file=sys.stderr)
        sys.exit(1)

    print(f'输入: {INPUT_CSV}  行数: {len(rows)}  MAX_ROWS={MAX_ROWS}')
    verify_with_llm(
        rows,
        PROVIDER,
        api_key,
        MODEL_NAME,
        openai_base_url=OPENAI_BASE_URL,
        group_by_subtopic=GROUP_BY_SUBTOPIC,
        max_workers=default_max_workers(MAX_WORKERS),
    )
    write_verified_csv(rows, OUTPUT_CSV)
    print(f'\n已写出: {OUTPUT_CSV}')


if __name__ == '__main__':
    main()
