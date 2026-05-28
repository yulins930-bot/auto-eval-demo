# -*- coding: utf-8 -*-
"""
==========================================
古典文言 OCR 标答质检 — 火山方舟 Seed（OpenAI 兼容）——无题干 · 仅 OCR
==========================================

与 v0/v1 共用同一套 CSV 与并发逻辑，但 **不向模型提供** topic_title / sub_topic_stem 等题干；
主质检根据 `ocr_standard_answer` 与通行古籍/教材原文对齐（诗词、古文、语录等，见 `llm_verify_core` 中 OCR-only 模板）。

**多空**：`GROUP_BY_SUBTOPIC=False` 时为「一空一请求」——每行一条记录单独调用模型，不把同一小题多个空合并成一个 prompt。
若需合并同一小题多空到一次请求，改为 `GROUP_BY_SUBTOPIC=True`。

模型：`doubao-seed-2-0-lite-260215`（方舟控制台「模型 ID」；若只用接入点，请改为 ep-xxxx）

环境变量：ARK_API_KEY（或 VOLCENGINE_API_KEY）；脚本内 API_KEY 可留空仅走环境变量。

网关：https://ark.cn-beijing.volces.com/api/v3

使用方式（在项目根目录）：
    python model_runs/seed_2_0_lite_260228_v2/run_verify.py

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

API_KEY = 'ark-5eda1fe7-2301-4fd3-808a-0e010d8f9353-6ec0b'
MODEL_NAME = 'ep-20260513211526-9cp6w'

MAX_ROWS = None

INPUT_CSV = _PROJECT_ROOT / 'data' / 'v5.csv'
OUTPUT_CSV = _THIS / 'result.csv'

OPENAI_BASE_URL = 'https://ark.cn-beijing.volces.com/api/v3'
GROUP_BY_SUBTOPIC = False
MAX_WORKERS = 24

# 与 v1 的核心差异：仅 OCR、无题干
OCR_ONLY = True
# 先跑「古典」过滤器（与 wrong_format 无关，0/1 都跑）；非古典则 llm_* 为 NA，不跑主质检
CLASSICAL_PREFILTER = False

# Seed 2.0 思考档位：minimal | low | medium | high（默认 medium）
REASONING_EFFORT = 'medium'

# 每次 API 调用的用量日志（JSONL + 汇总 JSON）；设 None 关闭
USAGE_LOG_JSONL = _THIS / 'logs' / 'usage_calls.jsonl'
USAGE_SUMMARY_JSON = _THIS / 'logs' / 'usage_summary.json'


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

    print(
        f'输入: {INPUT_CSV}  行数: {len(rows)}  MAX_ROWS={MAX_ROWS}  '
        f'OCR_ONLY={OCR_ONLY}  CLASSICAL_PREFILTER={CLASSICAL_PREFILTER}  '
        f'GROUP_BY_SUBTOPIC={GROUP_BY_SUBTOPIC}  REASONING_EFFORT={REASONING_EFFORT}'
    )
    if USAGE_LOG_JSONL:
        USAGE_LOG_JSONL.parent.mkdir(parents=True, exist_ok=True)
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
        usage_log_path=USAGE_LOG_JSONL,
        usage_summary_path=USAGE_SUMMARY_JSON,
        reasoning_effort=REASONING_EFFORT,
    )
    write_verified_csv(rows, OUTPUT_CSV)
    print(f'\n已写出: {OUTPUT_CSV}')


if __name__ == '__main__':
    main()
