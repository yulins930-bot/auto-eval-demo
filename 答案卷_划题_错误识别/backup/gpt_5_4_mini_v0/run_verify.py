# -*- coding: utf-8 -*-
"""
==========================================
古诗词 OCR 标答质检 — GPT-5.4 mini（OpenAI Chat Completions）
==========================================

功能：读取项目根目录 data/ 下先验测试集 CSV（默认 prior_test_500_crop.csv），调用大模型判断 ocr_standard_answer 是否有偏差。

使用方式：
    cd 本脚本所在目录
    python run_verify.py

配置：修改下方「配置」区的 API Key、模型名、MAX_ROWS（风格对齐 test_chinese/v3）。

输出：本目录 result.csv。

依赖：项目根目录的 llm_verify_core.py。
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
    load_csv_rows,
    resolve_api_key,
    verify_with_llm,
    write_verified_csv,
)

# ============================================================
# 配置（请按需修改）
# ============================================================
PROVIDER = 'gpt'

# API Key：建议 OPENAI_API_KEY；也可在下面填写（勿提交仓库）
API_KEY = os.getenv('OPENAI_API_KEY') or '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'

# 模型名（换模型只改这里）
MODEL_NAME = 'gpt-5.4-mini'

# 仅测试前 N 行；None 表示跑完 INPUT_CSV（默认 prior_test_500_crop 约 500 行）
MAX_ROWS = None

INPUT_CSV = _PROJECT_ROOT / 'data' / 'prior_test_500_crop.csv'
OUTPUT_CSV = _THIS / 'result.csv'

# OpenAI 兼容网关根路径（官方默认即可；第三方网关可改）
OPENAI_BASE_URL = 'https://api.openai.com/v1'
# True：按 trace+topic+sub_topic 合并同一小题多空；False：逐行
GROUP_BY_SUBTOPIC = True

# ============================================================


def main() -> None:
    api_key = resolve_api_key(PROVIDER, API_KEY)
    if not api_key:
        print(
            '请在本脚本「配置」中填写 API_KEY，或设置环境变量 OPENAI_API_KEY。',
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
    )
    write_verified_csv(rows, OUTPUT_CSV)
    print(f'\n已写出: {OUTPUT_CSV}')


if __name__ == '__main__':
    main()
