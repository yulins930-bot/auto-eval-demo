# -*- coding: utf-8 -*-
"""
LLM 调用用量解析、费用估算与线程安全 JSONL 日志。

面向火山方舟 OpenAI 兼容 Chat Completions（含 reasoning_tokens / cached_tokens）。
"""

from __future__ import annotations

import contextvars
import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


# doubao-seed-2-0-mini 公开阶梯价（元 / 1000 tokens），按单次请求 prompt_tokens 分档
SEED_2_0_MINI_TIERS: tuple[tuple[str, int, float, float], ...] = (
    ('le_32k', 32_000, 0.00025, 0.0021),
    ('le_128k', 128_000, 0.00045, 0.00425),
    ('gt_128k', 10**12, 0.00085, 0.00825),
)
# 方舟上下文缓存命中输入的折算比例（公开文档常见为未命中价的 10%~20%，默认 20% 供估算）
CACHE_HIT_INPUT_RATE_RATIO = 0.2

_usage_log_ctx: contextvars.ContextVar['UsageLogWriter | None'] = contextvars.ContextVar(
    'usage_log_writer', default=None,
)
_call_meta_ctx: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    'usage_call_meta', default=None,
)
# ThreadPoolExecutor 工作线程不继承 contextvars，并发质检时用模块级回退
_global_usage_writer: UsageLogWriter | None = None
_thread_call_meta = threading.local()


def set_usage_log_writer(writer: UsageLogWriter | None) -> contextvars.Token:
    global _global_usage_writer
    _global_usage_writer = writer
    return _usage_log_ctx.set(writer)


def get_usage_log_writer() -> UsageLogWriter | None:
    w = _usage_log_ctx.get()
    if w is not None:
        return w
    return _global_usage_writer


def set_call_meta(meta: dict[str, Any] | None) -> contextvars.Token:
    _thread_call_meta.current = dict(meta or {})
    return _call_meta_ctx.set(meta)


def get_call_meta() -> dict[str, Any]:
    m = _call_meta_ctx.get()
    if m is not None:
        return dict(m)
    cur = getattr(_thread_call_meta, 'current', None)
    return dict(cur) if cur else {}


def pricing_tier_for_prompt_tokens(prompt_tokens: int) -> tuple[str, float, float]:
    pt = max(0, int(prompt_tokens or 0))
    for name, limit, rate_in, rate_out in SEED_2_0_MINI_TIERS:
        if pt <= limit:
            return name, rate_in, rate_out
    return SEED_2_0_MINI_TIERS[-1][0], SEED_2_0_MINI_TIERS[-1][2], SEED_2_0_MINI_TIERS[-1][3]


def normalize_usage(usage: dict[str, Any] | None) -> dict[str, int]:
    u = usage or {}
    prompt = int(u.get('prompt_tokens') or 0)
    completion = int(u.get('completion_tokens') or 0)
    total = int(u.get('total_tokens') or (prompt + completion))

    ptd = u.get('prompt_tokens_details') or {}
    ctd = u.get('completion_tokens_details') or {}
    if not isinstance(ptd, dict):
        ptd = {}
    if not isinstance(ctd, dict):
        ctd = {}

    cached = int(ptd.get('cached_tokens') or 0)
    reasoning = int(ctd.get('reasoning_tokens') or 0)
    visible_est = max(0, completion - reasoning)

    return {
        'prompt_tokens': prompt,
        'completion_tokens': completion,
        'total_tokens': total,
        'cached_tokens': cached,
        'reasoning_tokens': reasoning,
        'visible_completion_tokens_est': visible_est,
        'prompt_tokens_uncached_est': max(0, prompt - cached),
    }


def compute_cost_cny(
    usage: dict[str, Any] | None,
    *,
    model: str = '',
    pricing_table: tuple[tuple[str, int, float, float], ...] | None = None,
) -> dict[str, Any]:
    norm = normalize_usage(usage)
    pt = norm['prompt_tokens']
    ct = norm['completion_tokens']
    table = pricing_table or SEED_2_0_MINI_TIERS
    tier_name, rate_in, rate_out = pricing_tier_for_prompt_tokens(pt)
    if pricing_table is not None:
        for name, limit, ri, ro in table:
            if pt <= limit:
                tier_name, rate_in, rate_out = name, ri, ro
                break

    cached = int(norm.get('cached_tokens') or 0)
    uncached = max(0, pt - cached)
    cost_in_no_cache = pt * rate_in / 1000.0
    cost_in_cached_est = (
        uncached * rate_in + cached * rate_in * CACHE_HIT_INPUT_RATE_RATIO
    ) / 1000.0
    cost_out = ct * rate_out / 1000.0
    cost_total_no_cache = cost_in_no_cache + cost_out
    cost_total_cached_est = cost_in_cached_est + cost_out

    return {
        'model': model,
        'tier': tier_name,
        'rate_input_per_1k_cny': rate_in,
        'rate_output_per_1k_cny': rate_out,
        'cache_hit_input_rate_ratio': CACHE_HIT_INPUT_RATE_RATIO,
        'cost_input_cny': round(cost_in_no_cache, 8),
        'cost_input_cached_estimate_cny': round(cost_in_cached_est, 8),
        'cost_output_cny': round(cost_out, 8),
        'cost_total_cny': round(cost_total_no_cache, 8),
        'cost_total_cached_estimate_cny': round(cost_total_cached_est, 8),
        'note': (
            'cost_total_cny 按全额输入计价（上界）；'
            'cost_total_cached_estimate_cny 按缓存命中输入×'
            f'{CACHE_HIT_INPUT_RATE_RATIO} 估算（下界，以控制台账单为准）。'
            'completion_tokens 含 reasoning_tokens，按输出单价计。'
        ),
    }


def extract_usage_from_chat_body(body: dict[str, Any]) -> dict[str, Any]:
    """保留 API 返回的 usage 原样并附 normalized / cost。"""
    raw = body.get('usage')
    if raw is None:
        return {'usage_raw': None, 'usage_normalized': normalize_usage(None)}
    if not isinstance(raw, dict):
        raw = {'_non_dict_usage': raw}
    model = str(body.get('model') or '')
    return {
        'usage_raw': raw,
        'usage_normalized': normalize_usage(raw),
        'cost_cny': compute_cost_cny(raw, model=model),
    }


@dataclass
class UsageLogWriter:
    """线程安全：每条 API 调用一行 JSONL，结束时写 summary。"""

    jsonl_path: Path
    summary_path: Path | None = None
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _records: list[dict[str, Any]] = field(default_factory=list, repr=False)

    def log_call(
        self,
        *,
        stage: str,
        provider: str,
        model_requested: str,
        body: dict[str, Any] | None,
        latency_ms: float,
        prompt: str = '',
        attempt: int = 0,
        error: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> str:
        call_id = uuid.uuid4().hex
        meta = get_call_meta()
        usage_pack = extract_usage_from_chat_body(body or {})
        choices = (body or {}).get('choices') or []
        finish_reason = ''
        if choices and isinstance(choices[0], dict):
            finish_reason = str(choices[0].get('finish_reason') or '')

        record: dict[str, Any] = {
            'schema': 'llm_usage_call_v1',
            'call_id': call_id,
            'run_id': self.run_id,
            'ts_utc': datetime.now(timezone.utc).isoformat(),
            'stage': stage,
            'attempt': attempt,
            'provider': provider,
            'model_requested': model_requested,
            'model_response': (body or {}).get('model'),
            'latency_ms': round(latency_ms, 2),
            'finish_reason': finish_reason,
            'prompt_chars': len(prompt),
            'prompt_bytes_utf8': len(prompt.encode('utf-8')),
            'error': error,
            **usage_pack,
            **meta,
        }
        if extra:
            record['extra'] = extra
        if body is not None and error is None:
            record['response_id'] = body.get('id')
            record['system_fingerprint'] = body.get('system_fingerprint')
            # 不记录 choices 全文，避免日志膨胀；需要时可开 debug
            msg = {}
            if choices and isinstance(choices[0], dict):
                msg = choices[0].get('message') or {}
            if isinstance(msg, dict):
                rc = msg.get('reasoning_content')
                if rc is not None:
                    record['reasoning_content_chars'] = len(str(rc))
                content = msg.get('content')
                if content is not None:
                    record['content_chars'] = len(str(content))

        with self._lock:
            self._records.append(record)
            self.jsonl_path.parent.mkdir(parents=True, exist_ok=True)
            with self.jsonl_path.open('a', encoding='utf-8') as f:
                f.write(json.dumps(record, ensure_ascii=False) + '\n')

        norm = usage_pack.get('usage_normalized') or {}
        cost = usage_pack.get('cost_cny') or {}
        _print_usage_line(stage, attempt, meta, norm, cost, latency_ms, error)
        return call_id

    def write_summary(self, *, run_config: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            records = list(self._records)

        summary = aggregate_usage_records(records)
        summary['run_id'] = self.run_id
        summary['jsonl_path'] = str(self.jsonl_path)
        summary['call_count'] = len(records)
        if run_config:
            summary['run_config'] = run_config

        if self.summary_path:
            self.summary_path.parent.mkdir(parents=True, exist_ok=True)
            self.summary_path.write_text(
                json.dumps(summary, ensure_ascii=False, indent=2),
                encoding='utf-8',
            )
        return summary


def aggregate_usage_records(records: list[dict[str, Any]]) -> dict[str, Any]:
    totals = {
        'prompt_tokens': 0,
        'completion_tokens': 0,
        'total_tokens': 0,
        'reasoning_tokens': 0,
        'cached_tokens': 0,
        'visible_completion_tokens_est': 0,
        'cost_input_cny': 0.0,
        'cost_input_cached_estimate_cny': 0.0,
        'cost_output_cny': 0.0,
        'cost_total_cny': 0.0,
        'cost_total_cached_estimate_cny': 0.0,
    }
    by_stage: dict[str, dict[str, Any]] = {}
    errors = 0
    latencies: list[float] = []

    for rec in records:
        if rec.get('error'):
            errors += 1
        lat = rec.get('latency_ms')
        if isinstance(lat, (int, float)):
            latencies.append(float(lat))

        norm = rec.get('usage_normalized') or {}
        cost = rec.get('cost_cny') or {}
        for k in (
            'prompt_tokens', 'completion_tokens', 'total_tokens',
            'reasoning_tokens', 'cached_tokens', 'visible_completion_tokens_est',
        ):
            totals[k] = totals.get(k, 0) + int(norm.get(k) or 0)
        for ck in (
            'cost_input_cny', 'cost_input_cached_estimate_cny',
            'cost_output_cny', 'cost_total_cny', 'cost_total_cached_estimate_cny',
        ):
            totals[ck] = totals.get(ck, 0) + float(cost.get(ck) or 0)

        stage = str(rec.get('stage') or 'unknown')
        bucket = by_stage.setdefault(stage, {
            'calls': 0, 'errors': 0, **{k: 0 for k in totals if k.startswith('cost')},
            'prompt_tokens': 0, 'completion_tokens': 0, 'reasoning_tokens': 0,
            'cost_total_cny': 0.0,
        })
        bucket['calls'] += 1
        if rec.get('error'):
            bucket['errors'] += 1
        bucket['prompt_tokens'] += int(norm.get('prompt_tokens') or 0)
        bucket['completion_tokens'] += int(norm.get('completion_tokens') or 0)
        bucket['reasoning_tokens'] += int(norm.get('reasoning_tokens') or 0)
        bucket['cost_total_cny'] = round(
            bucket.get('cost_total_cny', 0) + float(cost.get('cost_total_cny') or 0), 8,
        )

    for k in (
        'cost_input_cny', 'cost_input_cached_estimate_cny',
        'cost_output_cny', 'cost_total_cny', 'cost_total_cached_estimate_cny',
    ):
        if k in totals:
            totals[k] = round(totals[k], 8)

    reasoning_share = (
        totals['reasoning_tokens'] / totals['completion_tokens']
        if totals['completion_tokens'] else 0.0
    )

    summary: dict[str, Any] = {
        'schema': 'llm_usage_summary_v1',
        'ts_utc': datetime.now(timezone.utc).isoformat(),
        'totals': totals,
        'reasoning_tokens_share_of_completion': round(reasoning_share, 4),
        'by_stage': by_stage,
        'errors': errors,
        'latency_ms': _latency_stats(latencies),
    }
    if totals['completion_tokens']:
        summary['avg_cost_cny_per_completion_1k'] = round(
            totals['cost_total_cny'] / totals['completion_tokens'] * 1000, 8,
        )
    if records:
        ok_calls = [r for r in records if not r.get('error')]
        if ok_calls:
            summary['avg_cost_cny_per_successful_call'] = round(
                totals['cost_total_cny'] / len(ok_calls), 8,
            )
    return summary


def _latency_stats(latencies: list[float]) -> dict[str, float]:
    if not latencies:
        return {}
    s = sorted(latencies)
    n = len(s)

    def pct(p: float) -> float:
        if n == 1:
            return s[0]
        idx = min(n - 1, int((n - 1) * p))
        return s[idx]

    return {
        'count': float(n),
        'mean': round(sum(s) / n, 2),
        'p50': round(pct(0.5), 2),
        'p95': round(pct(0.95), 2),
        'max': round(s[-1], 2),
    }


def _print_usage_line(
    stage: str,
    attempt: int,
    meta: dict[str, Any],
    norm: dict[str, int],
    cost: dict[str, Any],
    latency_ms: float,
    error: str | None,
) -> None:
    tag = meta.get('line_tag') or meta.get('row_index') or ''
    eff = meta.get('reasoning_effort') or ''
    pt = norm.get('prompt_tokens', 0)
    ct = norm.get('completion_tokens', 0)
    rt = norm.get('reasoning_tokens', 0)
    cny = cost.get('cost_total_cny', 0)
    if error:
        print(
            f'  [usage] {tag} {stage} attempt={attempt} FAILED {error[:120]}',
            flush=True,
        )
        return
    print(
        f'  [usage] {tag} {stage} attempt={attempt} '
        f'effort={eff} prompt={pt} completion={ct} reasoning={rt} '
        f'cost_cny={cny:.6f} {latency_ms:.0f}ms',
        flush=True,
    )


def call_meta_scope(**kwargs: Any):
    """with call_meta_scope(stage=\"main\", row_index=3): ..."""

    class _Scope:
        def __enter__(self):
            self._token = set_call_meta(kwargs)
            return self

        def __exit__(self, *exc):
            _call_meta_ctx.reset(self._token)

    return _Scope()


def usage_log_scope(writer: UsageLogWriter | None):
    class _Scope:
        def __enter__(self):
            self._token = set_usage_log_writer(writer)
            return self

        def __exit__(self, *exc):
            global _global_usage_writer
            _usage_log_ctx.reset(self._token)
            _global_usage_writer = _usage_log_ctx.get()

    return _Scope()
