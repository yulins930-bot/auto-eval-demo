# -*- coding: utf-8 -*-
"""
Seed 2.0 Mini 成本精准评估 — 与 run_verify 同管线，全量 usage JSONL + 汇总。

用法（项目根目录）：
    python model_runs/seed_2_0_mini_test/estimate_cost.py
    python model_runs/seed_2_0_mini_test/estimate_cost.py --efforts medium minimal
    python model_runs/seed_2_0_mini_test/estimate_cost.py --efforts medium --repeat 3

输出目录：model_runs/seed_2_0_mini_test/cost_runs/<timestamp>/
  - usage_<effort>.jsonl       每次 API 调用一行（含 usage_raw）
  - usage_<effort>_summary.json
  - compare_report.json        多档位对比（若 >1 effort）
  - run_manifest.json          运行配置快照
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

_THIS = Path(__file__).resolve().parent
_PROJECT_ROOT = _THIS.parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))
if str(_THIS) not in sys.path:
    sys.path.insert(0, str(_THIS))

from llm_verify_core import (
    default_max_workers,
    load_csv_rows,
    resolve_api_key,
    verify_with_llm,
    write_verified_csv,
)

# 与 run_verify.py 共用配置（改 run_verify 即可同步）
import run_verify as _cfg

PROVIDER = _cfg.PROVIDER
API_KEY = _cfg.API_KEY
MODEL_NAME = _cfg.MODEL_NAME
OPENAI_BASE_URL = _cfg.OPENAI_BASE_URL
INPUT_CSV = _cfg.INPUT_CSV
MAX_ROWS = _cfg.MAX_ROWS
GROUP_BY_SUBTOPIC = _cfg.GROUP_BY_SUBTOPIC
MAX_WORKERS = _cfg.MAX_WORKERS
OCR_ONLY = _cfg.OCR_ONLY
CLASSICAL_PREFILTER = _cfg.CLASSICAL_PREFILTER
DEFAULT_REASONING_EFFORT = getattr(_cfg, 'REASONING_EFFORT', 'medium')


def _parse_efforts(s: str) -> list[str]:
    return [x.strip() for x in s.split(',') if x.strip()]


def _gold_label(row: dict) -> int | None:
    v = row.get('识别结果（0=错误）')
    if v is None or str(v).strip() == '':
        return None
    try:
        return int(str(v).strip())
    except ValueError:
        return None


def _llm_pred_wrong(row: dict) -> bool | None:
    c = row.get('llm_correct')
    if c is None or str(c).strip() == '':
        return None
    s = str(c).strip().lower()
    if s in ('true', '1', 'yes'):
        return False
    if s in ('false', '0', 'no'):
        return True
    return None


def quality_metrics(rows: list[dict]) -> dict:
    """与金标列对比（有金标且 llm 有结果时）。"""
    n_gold = 0
    n_match = 0
    n_llm_called = 0
    n_program_na = 0
    for r in rows:
        gold = _gold_label(r)
        pred_wrong = _llm_pred_wrong(r)
        reason = str(r.get('llm_reason') or '')
        if pred_wrong is None:
            if '不质检' in reason or 'NA' in str(r.get('llm_error_type') or ''):
                n_program_na += 1
            continue
        n_llm_called += 1
        if gold is None:
            continue
        n_gold += 1
        gold_wrong = gold == 0
        if pred_wrong == gold_wrong:
            n_match += 1
    acc = (n_match / n_gold) if n_gold else None
    return {
        'rows': len(rows),
        'llm_judged_rows': n_llm_called,
        'program_skip_na_rows': n_program_na,
        'gold_labeled_rows': n_gold,
        'gold_match_rows': n_match,
        'gold_accuracy': round(acc, 4) if acc is not None else None,
    }


def run_one_effort(
    *,
    effort: str,
    rows: list[dict],
    api_key: str,
    out_dir: Path,
    repeat_idx: int,
) -> dict:
    tag = effort if repeat_idx == 0 else f'{effort}_r{repeat_idx + 1}'
    log_path = out_dir / f'usage_{tag}.jsonl'
    summary_path = out_dir / f'usage_{tag}_summary.json'
    result_csv = out_dir / f'result_{tag}.csv'

    work_rows = [dict(r) for r in rows]
    verify_with_llm(
        work_rows,
        PROVIDER,
        api_key,
        MODEL_NAME,
        openai_base_url=OPENAI_BASE_URL,
        group_by_subtopic=GROUP_BY_SUBTOPIC,
        max_workers=default_max_workers(MAX_WORKERS),
        ocr_only=OCR_ONLY,
        classical_prefilter=CLASSICAL_PREFILTER,
        usage_log_path=log_path,
        usage_summary_path=summary_path,
        reasoning_effort=effort,
    )
    write_verified_csv(work_rows, result_csv)

    summary = json.loads(summary_path.read_text(encoding='utf-8'))
    qm = quality_metrics(work_rows)
    cost = summary.get('totals') or {}
    per_judged = (
        float(cost.get('cost_total_cny') or 0) / qm['llm_judged_rows']
        if qm['llm_judged_rows'] else None
    )
    per_gold_ok = (
        float(cost.get('cost_total_cny') or 0) / qm['gold_match_rows']
        if qm.get('gold_match_rows') else None
    )
    return {
        'effort': effort,
        'repeat': repeat_idx,
        'tag': tag,
        'usage_jsonl': str(log_path),
        'usage_summary': str(summary_path),
        'result_csv': str(result_csv),
        'usage_summary_data': summary,
        'quality': qm,
        'cost_per_llm_judged_row_cny': round(per_judged, 8) if per_judged else None,
        'cost_per_gold_match_cny': round(per_gold_ok, 8) if per_gold_ok else None,
    }


def build_compare_report(runs: list[dict]) -> dict:
    by_effort: dict[str, list[dict]] = {}
    for r in runs:
        by_effort.setdefault(r['effort'], []).append(r)

    comparison = []
    for effort, items in by_effort.items():
        costs = [
            float((it['usage_summary_data'].get('totals') or {}).get('cost_total_cny') or 0)
            for it in items
        ]
        reasoning = [
            int((it['usage_summary_data'].get('totals') or {}).get('reasoning_tokens') or 0)
            for it in items
        ]
        completion = [
            int((it['usage_summary_data'].get('totals') or {}).get('completion_tokens') or 0)
            for it in items
        ]
        accs = [it['quality'].get('gold_accuracy') for it in items if it['quality'].get('gold_accuracy') is not None]

        def _avg(xs: list[float]) -> float | None:
            return round(sum(xs) / len(xs), 8) if xs else None

        comparison.append({
            'reasoning_effort': effort,
            'repeat_count': len(items),
            'cost_total_cny_mean': _avg(costs),
            'cost_total_cny_min': round(min(costs), 8) if costs else None,
            'cost_total_cny_max': round(max(costs), 8) if costs else None,
            'reasoning_tokens_mean': _avg([float(x) for x in reasoning]),
            'completion_tokens_mean': _avg([float(x) for x in completion]),
            'reasoning_share_mean': _avg([
                r / c if c else 0.0 for r, c in zip(reasoning, completion)
            ]),
            'gold_accuracy_mean': _avg([float(a) for a in accs]) if accs else None,
            'runs': items,
        })

    baseline = next((c for c in comparison if c['reasoning_effort'] == 'medium'), None)
    if baseline and baseline['cost_total_cny_mean']:
        for c in comparison:
            if c['reasoning_effort'] != 'medium' and c['cost_total_cny_mean']:
                c['cost_ratio_vs_medium'] = round(
                    c['cost_total_cny_mean'] / baseline['cost_total_cny_mean'], 4,
                )

    return {
        'schema': 'seed_mini_cost_compare_v1',
        'ts_utc': datetime.now(timezone.utc).isoformat(),
        'comparison': comparison,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description='Seed 2.0 Mini 成本评估（全量 usage 日志）')
    parser.add_argument(
        '--efforts',
        default=DEFAULT_REASONING_EFFORT,
        help='逗号分隔：minimal,low,medium,high（默认 medium）',
    )
    parser.add_argument('--repeat', type=int, default=1, help='同一 effort 重复次数（测波动）')
    parser.add_argument('--max-rows', type=int, default=None)
    args = parser.parse_args()

    api_key = resolve_api_key(
        PROVIDER, API_KEY, env_fallback=('ARK_API_KEY', 'VOLCENGINE_API_KEY'),
    )
    if not api_key:
        print('请设置 ARK_API_KEY / VOLCENGINE_API_KEY 或在脚本中填写 API_KEY', file=sys.stderr)
        sys.exit(1)

    if not INPUT_CSV.is_file():
        print(f'找不到: {INPUT_CSV}', file=sys.stderr)
        sys.exit(1)

    efforts = _parse_efforts(args.efforts)
    rows = load_csv_rows(INPUT_CSV, args.max_rows or MAX_ROWS)
    if not rows:
        print('CSV 无数据', file=sys.stderr)
        sys.exit(1)

    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    out_dir = _THIS / 'cost_runs' / ts
    out_dir.mkdir(parents=True, exist_ok=True)

    manifest = {
        'ts': ts,
        'model': MODEL_NAME,
        'base_url': OPENAI_BASE_URL,
        'input_csv': str(INPUT_CSV),
        'row_count': len(rows),
        'ocr_only': OCR_ONLY,
        'classical_prefilter': CLASSICAL_PREFILTER,
        'group_by_subtopic': GROUP_BY_SUBTOPIC,
        'max_workers': MAX_WORKERS,
        'efforts': efforts,
        'repeat': args.repeat,
        'pricing_note': 'doubao-seed-2-0-mini 公开阶梯价，见 llm_usage_cost.SEED_2_0_MINI_TIERS',
    }
    (out_dir / 'run_manifest.json').write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8',
    )

    print(f'成本评估 → {out_dir}')
    print(f'  行数={len(rows)}  efforts={efforts}  repeat={args.repeat}')

    all_runs: list[dict] = []
    for effort in efforts:
        for rep in range(args.repeat):
            print(f'\n=== reasoning_effort={effort} repeat={rep + 1}/{args.repeat} ===')
            rec = run_one_effort(
                effort=effort,
                rows=rows,
                api_key=api_key,
                out_dir=out_dir,
                repeat_idx=rep,
            )
            all_runs.append(rec)
            t = rec['usage_summary_data'].get('totals') or {}
            print(
                f'  完成: cost_cny={t.get("cost_total_cny", 0):.6f}  '
                f'calls={rec["usage_summary_data"].get("call_count")}  '
                f'prompt={t.get("prompt_tokens")}  completion={t.get("completion_tokens")}  '
                f'reasoning={t.get("reasoning_tokens")}  '
                f'accuracy={rec["quality"].get("gold_accuracy")}',
            )

    compare = build_compare_report(all_runs)
    compare_path = out_dir / 'compare_report.json'
    compare_path.write_text(
        json.dumps(compare, ensure_ascii=False, indent=2), encoding='utf-8',
    )

    print(f'\n对比报告: {compare_path}')
    for c in compare['comparison']:
        line = (
            f'  {c["reasoning_effort"]}: cost_cny={c.get("cost_total_cny_mean")}  '
            f'reasoning_share≈{c.get("reasoning_share_mean")}  '
            f'acc={c.get("gold_accuracy_mean")}'
        )
        if c.get('cost_ratio_vs_medium'):
            line += f'  ratio_vs_medium={c["cost_ratio_vs_medium"]}'
        print(line)


if __name__ == '__main__':
    main()
