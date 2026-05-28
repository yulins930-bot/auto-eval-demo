# -*- coding: utf-8 -*-
"""
==========================================
古诗词 OCR 标答质检脚本 - Gemini 3.1 Flash Lite
==========================================

功能说明：
---------
本脚本使用 Google Gemini 3.1 Flash Lite API，对「老师答案卷 OCR 标答」做语境与诗句一致性质检。
从项目根目录 data/prior_test_500_crop.csv（可在配置区修改）读取 topic_title / sub_topic_stem / ocr_standard_answer，
将**同一 trace_id + topic_id + sub_topic_id 下的一小题多空**合并为一次请求（避免误判模型能力），
结果写入本目录 result.csv（含 llm_* 列）。

输入要求：
---------
CSV 需包含（与 extract 导出一致）：
- topic_title, sub_topic_stem, ocr_standard_answer 等列

使用方式：
---------
    cd 本脚本所在目录
    python run_verify.py

或在项目根目录：
    python model_runs/gemini_3.1_flash_lite_v0/run_verify.py

依赖：
-----
- 项目根目录 llm_verify_core.py（请勿破坏相对路径）
- 无需 google-genai 包（当前为 REST 调用）

版本：v0（对齐 test_chinese/v3 的配置区书写方式）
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

# Configuration
INPUT_CSV = _PROJECT_ROOT / 'data' / 'sample_2.csv'
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY') or os.getenv('GOOGLE_API_KEY') or 'AIzaSyDTKuThkb34K8YQYDykVMjwfDOal4opSHs'
# 与 llm_verify_core 中 Gemini generateContent 一致，改模型时只改此处
GEMINI_MODEL_NAME = 'gemini-3.1-flash-lite-preview'

# Row limit for testing (None = 跑完 INPUT_CSV，默认约 500 行样本）
MAX_ROWS = None

OUTPUT_CSV = _THIS / 'result.csv'

# 与 core 中 verify_with_llm 接口一致；本脚本仅使用 Gemini
PROVIDER = 'gemini'
OPENAI_BASE_URL = 'https://api.openai.com/v1'
# True：按小题合并多空（推荐）；False：逐行逐空（旧行为）
GROUP_BY_SUBTOPIC = True
# API 并发线程数（1=串行，与旧版一致）
MAX_WORKERS = 24


def main() -> None:
    api_key = resolve_api_key(PROVIDER, GEMINI_API_KEY)
    if not api_key:
        print(
            '请设置 GEMINI_API_KEY / GOOGLE_API_KEY，或在上方 Configuration 中填写 GEMINI_API_KEY。',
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
        GEMINI_MODEL_NAME,
        openai_base_url=OPENAI_BASE_URL,
        group_by_subtopic=GROUP_BY_SUBTOPIC,
        max_workers=default_max_workers(MAX_WORKERS),
    )
    write_verified_csv(rows, OUTPUT_CSV)
    print(f'\n已写出: {OUTPUT_CSV}')


if __name__ == '__main__':
    main()
