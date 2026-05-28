# -*- coding: utf-8 -*-
"""
==========================================
古典文言 OCR 标答质检 — 智谱 GLM（OpenAI 兼容）——无题干 · 仅 OCR
==========================================

与 `llm_verify_core` 当前流水线一致：**不向模型提供** topic_title / sub_topic_stem；
主质检仅 OCR，层一古典分流 + 层二按 entry_type 选用诗文溯源或专名模板（详见根目录 `llm_verify_core`）。

**多空**：`GROUP_BY_SUBTOPIC=False` 时一空一请求；合并同一小题多空则设为 `True`。

环境变量：ZHIPU_API_KEY（脚本内 `API_KEY` 可留空，仅走环境变量）

网关：https://open.bigmodel.cn/api/paas/v4

使用方式（在项目根目录）：
    python model_runs/glm_4_flash_v0/run_verify.py

输出：本目录 result.csv
"""

from __future__ import annotations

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

API_KEY = ''
MODEL_NAME = 'glm-4-flash'

MAX_ROWS = None

INPUT_CSV = _PROJECT_ROOT / 'data' / 'v5.csv'
OUTPUT_CSV = _THIS / 'result.csv'

OPENAI_BASE_URL = 'https://open.bigmodel.cn/api/paas/v4'
GROUP_BY_SUBTOPIC = False
MAX_WORKERS = 24

# 无题干、仅 OCR · 层一古典分流（与 wrong_format 无关）
OCR_ONLY = True
CLASSICAL_PREFILTER = True


def main() -> None:
    api_key = resolve_api_key(
        PROVIDER,
        API_KEY,
        env_fallback=('ZHIPU_API_KEY',),
    )
    if not api_key:
        print(
            '请设置环境变量 ZHIPU_API_KEY，或在脚本中填写 API_KEY。',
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

    print(
        f'输入: {INPUT_CSV}  行数: {len(rows)}  MAX_ROWS={MAX_ROWS}  '
        f'OCR_ONLY={OCR_ONLY}  CLASSICAL_PREFILTER={CLASSICAL_PREFILTER}  '
        f'GROUP_BY_SUBTOPIC={GROUP_BY_SUBTOPIC}'
    )
    verify_with_llm(
        rows,
        PROVIDER,
        api_key,
        MODEL_NAME,
        openai_base_url=OPENAI_BASE_URL,
        group_by_subtopic=GROUP_BY_SUBTOPIC,
        max_workers=default_max_workers(MAX_WORKERS),
        ocr_only=OCR_ONLY,
        classical_prefilter=CLASSICAL_PREFILTER,
    )
    write_verified_csv(rows, OUTPUT_CSV)
    print(f'\n已写出: {OUTPUT_CSV}')


if __name__ == '__main__':
    main()
