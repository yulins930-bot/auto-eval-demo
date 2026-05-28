#!/usr/bin/env python3
"""
大模型 API 质检：支持 Gemini 与 GPT（OpenAI Chat Completions）两种后端。

按模型分目录、在脚本顶部手写配置，请使用 model_runs/<模型目录>/run_verify.py。

用法：
    python test_api.py -i --csv data/prior_test_100.csv -o out.csv
    python test_api.py --provider gemini --api-key KEY --model gemini-2.0-flash --csv data/prior_test_100.csv

环境变量：GEMINI_API_KEY / GOOGLE_API_KEY / OPENAI_API_KEY
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from llm_verify_core import (
    DEFAULT_MODEL,
    DEFAULT_OCR,
    DEFAULT_STEM,
    LLM_PROMPT_TEMPLATE,
    build_stem_block,
    call_gemini,
    call_openai_chat,
    default_max_workers,
    extract_text_from_llm_response,
    load_csv_rows,
    parse_llm_json_text,
    resolve_api_key,
    verify_with_llm,
    write_verified_csv,
)


def interactive_setup(args: argparse.Namespace) -> None:
    """在开头交互输入：provider、API Key、模型、max rows（有 CSV 时）、输出路径。"""
    print('=== API 配置（回车使用括号内默认值）===\n')
    p = (input('后端 [1=Gemini  2=GPT(OpenAI)] (1): ').strip() or '1')
    args.provider = 'gemini' if p in ('', '1') else 'gpt'

    env_hint = 'GEMINI/GOOGLE_API_KEY' if args.provider == 'gemini' else 'OPENAI_API_KEY'
    default_key = resolve_api_key(args.provider, '')
    k = input(f'API Key（已设环境变量可回车）[{env_hint}]: ').strip()
    args.api_key = k or default_key

    dm = DEFAULT_MODEL[args.provider]
    m = input(f'模型 ({dm}): ').strip()
    args.model = m or dm

    if args.csv:
        cur = '' if args.limit is None else str(args.limit)
        hint = f' [{cur}]' if cur else ''
        mr = input(f'Max rows 最多处理行数（空=全部）{hint}: ').strip()
        if mr:
            try:
                args.limit = int(mr)
            except ValueError:
                print('  Max rows 非法，忽略。', file=sys.stderr)

        o = input('输出 CSV 路径（回车=不写出文件）: ').strip()
        if o:
            args.output = o

    print()


def main() -> None:
    parser = argparse.ArgumentParser(
        description='古诗词 OCR 质检：Gemini / GPT 二选一',
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        '-i', '--interactive',
        action='store_true',
        help='启动时在终端交互输入 API Key、模型、max rows 等',
    )
    parser.add_argument(
        '--provider',
        choices=('gemini', 'gpt'),
        default='gemini',
        help='大模型后端',
    )
    parser.add_argument('--api-key', default='', help='API Key（Gemini 或 OpenAI）')
    parser.add_argument(
        '--openai-base-url',
        default='https://api.openai.com/v1',
        help='仅 GPT：OpenAI 兼容 API 根路径',
    )
    parser.add_argument('--model', default='', help='模型名，空则用各后端默认')
    parser.add_argument('--stem', default='', help='单条测试：题干')
    parser.add_argument('--ocr', default='', help='单条测试：待校验文本')
    parser.add_argument('--csv', type=str, default='', help='批处理 CSV 路径')
    parser.add_argument(
        '--limit',
        type=int,
        default=None,
        help='CSV 最多处理前 N 行，默认全部',
    )
    parser.add_argument('-o', '--output', type=str, default='', help='批处理结果 CSV')
    parser.add_argument(
        '--per-row',
        action='store_true',
        help='逐行调用 API（旧行为）；默认按 trace_id+topic_id+sub_topic_id 合并同一小题多空',
    )
    parser.add_argument(
        '--workers',
        type=int,
        default=24,
        metavar='N',
        help='CSV 批处理时并发上限（默认 24；1 表示串行）。可用环境变量 LLM_MAX_WORKERS 覆盖',
    )
    args = parser.parse_args()

    if args.interactive:
        interactive_setup(args)

    if not (args.model or '').strip():
        args.model = DEFAULT_MODEL[args.provider]

    api_key = resolve_api_key(args.provider, args.api_key)
    if not api_key and sys.stdin.isatty() and not args.interactive:
        print(
            '未检测到 API Key，进入交互配置（也可使用 -i 或设置环境变量）\n',
            file=sys.stderr,
        )
        interactive_setup(args)

    if not (args.model or '').strip():
        args.model = DEFAULT_MODEL[args.provider]

    api_key = resolve_api_key(args.provider, args.api_key)
    if not api_key:
        print(
            '请设置 API Key：--api-key，或环境变量 '
            '(Gemini: GEMINI_API_KEY / GOOGLE_API_KEY，GPT: OPENAI_API_KEY)，'
            '或使用 -i 交互输入。',
            file=sys.stderr,
        )
        sys.exit(1)

    if args.csv:
        rows = load_csv_rows(args.csv, args.limit)
        if not rows:
            print('CSV 无数据行', file=sys.stderr)
            sys.exit(1)

        verify_with_llm(
            rows,
            args.provider,
            api_key,
            args.model,
            openai_base_url=args.openai_base_url,
            group_by_subtopic=not args.per_row,
            max_workers=default_max_workers(max(1, args.workers)),
        )
        print('\n--- 最后一条 ---')
        print(json.dumps(rows[-1], ensure_ascii=False, indent=2))

        if args.output:
            write_verified_csv(rows, args.output)
            print(f'\n已写出: {args.output} ({len(rows)} 行)')
        return

    stem_block = build_stem_block(None, args.stem or DEFAULT_STEM)
    ocr_text = args.ocr or DEFAULT_OCR
    prompt = LLM_PROMPT_TEMPLATE.format(stem_block=stem_block, ocr_text=ocr_text)

    print(f'请求中... [{args.provider}] {args.model}')
    try:
        if args.provider == 'gpt':
            body = call_openai_chat(api_key, prompt, args.model, base_url=args.openai_base_url)
        else:
            body = call_gemini(api_key, prompt, args.model)
        text = extract_text_from_llm_response(args.provider, body)
        parsed = parse_llm_json_text(text)
    except Exception as e:
        print(f'请求或解析失败: {e}', file=sys.stderr)
        sys.exit(2)

    print('解析成功:')
    print(json.dumps(parsed, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
