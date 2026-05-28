#!/usr/bin/env python3
"""
从全量 structured_blanks.csv 中随机抽取先验测试集。

模式：
  subtopic — 随机 N 个小题（每小题含全部空行）
  blank    — 随机 N 个填空行
  crop_subtopic — 小题键为 (trace_id, topic_id, sub_topic_id)，且：
                  - 仅「全切图」小题；--max-traces 为 0 表示 trace 不限；
                  - --max-topic-id / --max-subtopics-per-topic 为 0 表示不限制（否则分别为大题号上限、同一大题下小题个数上限）；
                  - --n 为**目标行数**：整组累加至行数 ≥ n，不拆组，末组可能略超。

用法：
    python extract_data.py
    python extract_data.py -i data/structured_blanks.csv -o data/prior_test_100.csv
    python extract_data.py --mode crop_subtopic -o data/prior_test_500_crop.csv --n 500 --max-traces 5
    # crop_subtopic 下 --n 表示目标行数（整组小题累加，可能略超 n）
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections import defaultdict
from pathlib import Path


def load_rows(path: Path) -> list[dict]:
    with open(path, 'r', encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def group_subtopic(rows: list[dict]) -> dict[tuple[str, str, str], list[dict]]:
    groups: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for row in rows:
        key = (
            row.get('trace_id', ''),
            row.get('topic_id', ''),
            row.get('sub_topic_id', ''),
        )
        groups[key].append(row)
    return groups


def row_has_crop(row: dict) -> bool:
    """有答案卷切图：URL 非空且 blank_coord 为含内容的 JSON 对象。"""
    url = (row.get('answer_img_url') or '').strip()
    if not url:
        return False
    coord = (row.get('blank_coord') or '').strip()
    if not coord or coord == '{}':
        return False
    try:
        d = json.loads(coord)
    except json.JSONDecodeError:
        return False
    return isinstance(d, dict) and len(d) > 0


def groups_with_full_crop(rows: list[dict]) -> dict[tuple[str, str, str], list[dict]]:
    """仅保留「该小题每一空都有切图」的整组。"""
    groups = group_subtopic(rows)
    out: dict[tuple[str, str, str], list[dict]] = {}
    for k, grp in groups.items():
        if all(row_has_crop(r) for r in grp):
            out[k] = grp
    return out


def _parse_pos_int(s: str) -> int | None:
    try:
        v = int(str(s).strip())
        return v if v >= 0 else None
    except (TypeError, ValueError):
        return None


def apply_topic_and_subtopic_caps(
    eligible: dict[tuple[str, str, str], list[dict]],
    *,
    max_topic_id: int,
    max_subtopics_per_topic: int,
) -> dict[tuple[str, str, str], list[dict]]:
    """
    小题粒度为 (trace_id, topic_id, sub_topic_id)。
    - max_topic_id <= 0：不按大题号过滤（仍按 trace+topic 分组）。
    - 否则只保留 1 <= topic_id <= max_topic_id（无法解析为整数的 topic 丢弃）。
    - max_subtopics_per_topic <= 0：同一 (trace_id, topic_id) 不限制小题个数。
    - 否则该组下最多保留这么多个 sub_topic（按 sub_topic_id 升序）。
    """
    no_topic = max_topic_id <= 0
    no_sub_cap = max_subtopics_per_topic <= 0
    if no_topic and no_sub_cap:
        return dict(eligible)

    sub_limit = (
        max_subtopics_per_topic
        if max_subtopics_per_topic > 0
        else 10**9
    )

    filtered: dict[tuple[str, str, str], list[dict]] = {}
    by_trace_topic: dict[tuple[str, str], list[tuple[str, str, str]]] = defaultdict(list)

    for k, grp in eligible.items():
        trace_id, topic_s, sub_s = k[0], k[1], k[2]
        if not no_topic:
            ti = _parse_pos_int(topic_s)
            if ti is None or ti < 1 or ti > max_topic_id:
                continue
        by_trace_topic[(trace_id, str(topic_s))].append(k)

    for (_tr, _to), keys in by_trace_topic.items():
        def sub_key(key: tuple[str, str, str]):
            si = _parse_pos_int(key[2])
            return (0, si) if si is not None else (1, key[2])

        keys_sorted = sorted(keys, key=sub_key)
        for k in keys_sorted[:sub_limit]:
            filtered[k] = eligible[k]

    return filtered


def _best_traces_for_pool(
    eligible: dict[tuple[str, str, str], list[dict]],
    max_traces: int,
) -> set[str]:
    """
    在全体 trace 中选出至多 max_traces 个（可少于 max_traces，如全库只有 2 个 trace 有题则只用 2 个），
    使「含全切图小题」的题量之和最大（贪心：按小题数降序取前 M 个）。
    """
    trace_count: dict[str, int] = defaultdict(int)
    for k in eligible:
        trace_count[k[0]] += 1
    ordered = sorted(
        trace_count.keys(),
        key=lambda t: trace_count[t],
        reverse=True,
    )
    if max_traces <= 0:
        return set(ordered)
    m = max(1, min(max_traces, len(ordered)))
    return set(ordered[:m])


def sample_crop_subtopics(
    rows: list[dict],
    n: int,
    max_traces: int,
    rng: random.Random,
    *,
    max_topic_id: int = 5,
    max_subtopics_per_topic: int = 5,
) -> tuple[list[dict], dict]:
    """
    在至多 max_traces 个 trace_id 下抽样：n 表示**目标行数**（不是小题个数）。
    将 pool 内小题键打乱后，按整组依次累加，直到总行数 >= n 或 pool 用尽（不拆组，最后一组可能使行数略大于 n）。
    每组必有全切图。
    """
    eligible_full = groups_with_full_crop(rows)
    eligible = apply_topic_and_subtopic_caps(
        eligible_full,
        max_topic_id=max_topic_id,
        max_subtopics_per_topic=max_subtopics_per_topic,
    )
    if not eligible:
        return [], {
            'eligible_groups': 0,
            'picked_groups': 0,
            'picked_traces': 0,
            'picked_rows': 0,
            'note': '无「全空有切图」小题，或 topic/sub 过滤后为空',
            'eligible_full_crop': len(eligible_full),
        }

    picked_traces = _best_traces_for_pool(eligible, max_traces)

    pool_keys = [k for k in eligible if k[0] in picked_traces]
    rng.shuffle(pool_keys)

    chosen_keys: list[tuple[str, str, str]] = []
    row_acc = 0
    for k in pool_keys:
        sz = len(eligible[k])
        chosen_keys.append(k)
        row_acc += sz
        if row_acc >= n:
            break

    out_rows: list[dict] = []
    for k in chosen_keys:
        out_rows.extend(eligible[k])

    # 稳定输出：按 trace、topic、sub、blank 排序
    def sort_key(r: dict):
        return (
            str(r.get('trace_id', '')),
            str(r.get('topic_id', '')),
            str(r.get('sub_topic_id', '')),
            str(r.get('blank_index_in_topic', '')),
        )

    out_rows.sort(key=sort_key)

    stats = {
        'eligible_full_crop': len(eligible_full),
        'eligible_after_caps': len(eligible),
        'eligible_in_pool': len(pool_keys),
        'pool_trace_count': len(picked_traces),
        'picked_groups': len(chosen_keys),
        'picked_traces': len({k[0] for k in chosen_keys}),
        'picked_rows': len(out_rows),
        'trace_ids_used': sorted({k[0] for k in chosen_keys}),
        'max_topic_id': max_topic_id,
        'max_subtopics_per_topic': max_subtopics_per_topic,
        'target_rows': n,
    }
    if row_acc < n:
        stats['note'] = (
            f' pool 内仅凑够 {row_acc} 行（目标 {n} 行），'
            f'eligible 小题组 {len(pool_keys)} 组已用尽'
        )
    return out_rows, stats


def sample_subtopics(rows: list[dict], n: int, rng: random.Random) -> list[dict]:
    groups = group_subtopic(rows)
    keys = list(groups.keys())
    if len(keys) <= n:
        picked = keys
    else:
        picked = rng.sample(keys, n)
    out: list[dict] = []
    for k in picked:
        out.extend(groups[k])
    return out


def sample_blanks(rows: list[dict], n: int, rng: random.Random) -> list[dict]:
    if len(rows) <= n:
        return list(rows)
    return rng.sample(rows, n)


def main() -> None:
    parser = argparse.ArgumentParser(
        description='从 structured_blanks 随机抽取先验测试集',
    )
    parser.add_argument(
        '-i', '--input',
        type=Path,
        default=Path('data/structured_blanks.csv'),
        help='全量结构化 CSV',
    )
    parser.add_argument(
        '-o', '--output',
        type=Path,
        default=Path('data/prior_test_100.csv'),
        help='输出 CSV',
    )
    parser.add_argument(
        '--n',
        type=int,
        default=None,
        help='抽样数量：subtopic=小题数；blank=行数；crop_subtopic=目标行数（默认 500，整组累加可略超）',
    )
    parser.add_argument(
        '--seed',
        type=int,
        default=42,
        help='随机种子',
    )
    parser.add_argument(
        '--mode',
        choices=('subtopic', 'blank', 'crop_subtopic'),
        default='subtopic',
        help='crop_subtopic=仅全切图小题，且限制 trace 数（见 --max-traces）',
    )
    parser.add_argument(
        '--max-traces',
        type=int,
        default=0,
        help='仅 crop_subtopic：trace 个数上限；0=不限制（尽量满足行数）',
    )
    parser.add_argument(
        '--max-topic-id',
        type=int,
        default=0,
        help='仅 crop_subtopic：大题号上限 1..N；0=不限制',
    )
    parser.add_argument(
        '--max-subtopics-per-topic',
        type=int,
        default=0,
        help='仅 crop_subtopic：同一大题下最多保留几个小题；0=不限制',
    )
    args = parser.parse_args()

    inp = args.input.resolve()
    if not inp.is_file():
        print(f'找不到输入文件: {inp}', file=sys.stderr)
        sys.exit(1)

    rows = load_rows(inp)
    if not rows:
        print('输入 CSV 无数据行', file=sys.stderr)
        sys.exit(1)

    rng = random.Random(args.seed)

    if args.mode == 'crop_subtopic':
        n = args.n if args.n is not None else 500
        n = max(1, n)
        sampled, stats = sample_crop_subtopics(
            rows,
            n,
            args.max_traces,
            rng,
            max_topic_id=args.max_topic_id,
            max_subtopics_per_topic=args.max_subtopics_per_topic,
        )
        def _lim(v: int) -> str:
            return '不限' if v <= 0 else str(v)

        print(
            f'模式=crop_subtopic: trace上限={_lim(args.max_traces)}  '
            f'topic_id上限={_lim(args.max_topic_id)}  '
            f'每大题小题数上限={_lim(args.max_subtopics_per_topic)}  '
            f'目标行数={n}'
        )
        print(
            f'  全切图小题数: {stats.get("eligible_full_crop", 0)}  '
            f'经 topic/sub 限幅后: {stats.get("eligible_after_caps", stats.get("eligible_groups_total", 0))}'
        )
        if stats.get('pool_trace_count') is not None:
            print(
                f'  构建 pool 时使用的 trace 数（≤上限）: {stats["pool_trace_count"]}'
            )
        print(
            f'  上述 trace pool 内可抽小题组数: {stats.get("eligible_in_pool", 0)}'
        )
        print(
            f'  实际: 小题组 {stats.get("picked_groups", 0)}  行数 {stats.get("picked_rows", 0)}  '
            f'trace 数 {stats.get("picked_traces", 0)}'
        )
        if stats.get('trace_ids_used'):
            print(f'  trace_id 列表: {stats["trace_ids_used"]}')
        if stats.get('note'):
            print(f'  提示: {stats["note"]}', file=sys.stderr)
        if not sampled:
            print('无可用数据，退出', file=sys.stderr)
            sys.exit(1)
    else:
        n = args.n if args.n is not None else 100
        n = max(1, n)
        if args.mode == 'subtopic':
            groups = group_subtopic(rows)
            n_eff = min(n, len(groups))
            if n_eff < n:
                print(
                    f'提示: 全库仅有 {len(groups)} 个小题，将只抽取 {n_eff} 题。',
                    file=sys.stderr,
                )
            sampled = sample_subtopics(rows, n_eff, rng)
            print(
                f'模式=subtopic: 抽取 {n_eff} 小题，共 {len(sampled)} 行。'
            )
        else:
            n_eff = min(n, len(rows))
            sampled = sample_blanks(rows, n_eff, rng)
            print(f'模式=blank: 随机抽取 {n_eff} 行填空。')

    out = args.output.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(rows[0].keys())
    with open(out, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
        w.writeheader()
        w.writerows(sampled)

    print(f'已写入: {out} ({len(sampled)} 行)')


if __name__ == '__main__':
    main()
