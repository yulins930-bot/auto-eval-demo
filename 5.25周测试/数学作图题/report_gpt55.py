# -*- coding: utf-8 -*-
"""生成 GPT 5.5 数学作图题 HTML 评测报告（含外行可读的差异化说明）。"""

from __future__ import annotations

import html
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from analyze_g35_gpt55 import (  # noqa: E402
    CSV_PATH,
    MATH_RULES,
    _clean_str,
    _scores_equal,
    _to_num,
    eval_model,
    extract_model_scores,
    load_df,
    parse_response_json,
    reason_match,
)
from rules_parser import parse_rules_file  # noqa: E402

ROOT = Path(__file__).resolve().parent
OUT_HTML = ROOT / "评测报告_GPT5.5.html"
OUT_JSON = ROOT / "gpt55_report_data.json"

GPT_CFG = {
    "key": "GPT_5_5",
    "label": "GPT 5.5",
    "pred": "GPT_5_5_预测",
    "resp": "GPT_5_5_响应",
    "fail": "GPT_5_5_失败原因",
}

TOPIC_LABELS = {
    "75442b9f41de4e7090f35b67a6c3d543#21+": "题1 · 射线/直线/作图弧线（5 个采分点）",
    "99d4d9cfdbb34e7b804940c545903992#9++": "题2 · 三采分点作图题",
    "a5efe6aa54ce4126b273a331af1839c2#24+": "题3 · 三采分点作图题",
}

REPORT_CSS = """
* { box-sizing: border-box; }
body { font-family: 'Microsoft YaHei', 'Segoe UI', sans-serif; margin: 0; background: #eef1f5; color: #1e293b; }
.wrap { max-width: 1200px; margin: 0 auto; padding: 24px 20px 56px; }
h1 { margin: 0 0 8px; font-size: 26px; }
.meta { color: #64748b; font-size: 14px; line-height: 1.7; margin-bottom: 20px; }
.nav { background: #fff; border-radius: 10px; padding: 14px 18px; margin-bottom: 24px; font-size: 14px; box-shadow: 0 1px 3px rgba(0,0,0,.06); }
.nav a { color: #2563eb; text-decoration: none; margin-right: 16px; }
.nav a:hover { text-decoration: underline; }
h2 { font-size: 18px; margin: 36px 0 14px; padding-bottom: 8px; border-bottom: 2px solid #cbd5e1; }
h3 { font-size: 16px; margin: 0 0 12px; color: #334155; }
.section { background: #fff; border-radius: 12px; padding: 20px 22px; margin: 16px 0; box-shadow: 0 1px 4px rgba(15,23,42,.07); }
.lead { font-size: 15px; line-height: 1.75; color: #334155; }
.lead strong { color: #0f172a; }
.callout { border-left: 4px solid #3b82f6; background: #eff6ff; padding: 14px 16px; border-radius: 0 8px 8px 0; margin: 14px 0; font-size: 14px; line-height: 1.65; }
.callout.warn { border-color: #f59e0b; background: #fffbeb; }
.callout.ok { border-color: #22c55e; background: #f0fdf4; }
.cards { display: flex; flex-wrap: wrap; gap: 12px; margin: 14px 0; }
.card { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px 16px; min-width: 160px; flex: 1; }
.card .label { font-size: 12px; color: #64748b; margin-bottom: 4px; }
.card .value { font-size: 22px; font-weight: 700; color: #2563eb; }
.card .value.green { color: #16a34a; }
.card .value.amber { color: #d97706; }
.card .sub { font-size: 12px; color: #94a3b8; margin-top: 6px; line-height: 1.4; }
.bar-row { display: flex; align-items: center; gap: 10px; margin: 8px 0; font-size: 13px; }
.bar-label { width: 88px; color: #475569; }
.bar-track { flex: 1; height: 10px; background: #e2e8f0; border-radius: 999px; overflow: hidden; }
.bar-fill-h { height: 100%; background: #f59e0b; border-radius: 999px; }
.bar-fill-m { height: 100%; background: #3b82f6; border-radius: 999px; }
.bar-pct { width: 48px; text-align: right; font-weight: 600; }
table { width: 100%; border-collapse: collapse; font-size: 13px; margin: 10px 0; }
th, td { border: 1px solid #e2e8f0; padding: 8px 10px; text-align: left; vertical-align: top; }
th { background: #f1f5f9; color: #475569; }
.topic-block { margin-top: 24px; }
details.sample { border: 1px solid #e2e8f0; border-radius: 10px; margin: 10px 0; background: #fff; }
details.sample summary { padding: 10px 14px; cursor: pointer; font-size: 13px; background: #f8fafc; border-radius: 10px; }
details.sample[open] summary { border-bottom: 1px solid #e2e8f0; border-radius: 10px 10px 0 0; }
.sample-inner { display: grid; grid-template-columns: 200px 1fr; }
.img-box { padding: 12px; background: #fafafa; border-right: 1px solid #e2e8f0; text-align: center; }
.img-box img { max-width: 100%; max-height: 220px; border: 1px solid #cbd5e1; border-radius: 6px; }
.badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; }
.badge.ok { background: #dcfce7; color: #166534; }
.badge.ng { background: #fee2e2; color: #991b1b; }
.small { font-size: 12px; color: #64748b; }
.footnote { font-size: 12px; color: #94a3b8; margin-top: 12px; }
@media (max-width: 800px) { .sample-inner { grid-template-columns: 1fr; } }
"""


def _fmt_score(v: Any) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "—"
    if float(v) == int(float(v)):
        return str(int(float(v)))
    return str(v)


def compute_differentiation(
    df: pd.DataFrame,
    rules: Dict[str, Dict],
    model_cfg: Dict[str, str],
) -> Dict[str, Any]:
    """外行可读的「有没有差异化打分」指标。"""
    pred_col, resp_col, fail_col = model_cfg["pred"], model_cfg["resp"], model_cfg["fail"]
    triples: List[Tuple[float, float, float]] = []  # human, model, max_score
    by_point: Dict[str, List[Tuple[float, float, float]]] = defaultdict(list)

    for _, row in df.iterrows():
        topic_rules = rules.get(row["topic_id"])
        if not topic_rules:
            continue
        pred_scores, _ = extract_model_scores(row, topic_rules, pred_col, resp_col, fail_col)
        for p in topic_rules["points"]:
            name = p["name"]
            human_s = _to_num(row.get(name))
            model_s = pred_scores.get(name)
            max_s = float(p.get("max_score") or 2)
            if human_s is None or model_s is None:
                continue
            triples.append((human_s, model_s, max_s))
            by_point[name].append((human_s, model_s, max_s))

    n = len(triples)
    if not n:
        return {}

    def _is_zero(s: float) -> bool:
        return abs(s) < 0.01

    def _is_full(s: float, mx: float) -> bool:
        return abs(s - mx) < 0.01

    human_zero = sum(1 for h, _, _ in triples if _is_zero(h))
    model_zero = sum(1 for _, m, _ in triples if _is_zero(m))
    human_full = sum(1 for h, _, mx in triples if _is_full(h, mx))
    model_full = sum(1 for _, m, mx in triples if _is_full(m, mx))

    human_zero_cases = [(h, m, mx) for h, m, mx in triples if _is_zero(h)]
    deduct_recall = (
        sum(1 for h, m, mx in human_zero_cases if _is_zero(m)) / len(human_zero_cases)
        if human_zero_cases
        else None
    )
    false_full = sum(
        1 for h, m, mx in human_zero_cases if _is_full(m, mx)
    )
    false_full_rate = false_full / len(human_zero_cases) if human_zero_cases else 0

    # 分布差异：满分率差值（模型 - 人工），接近 0 说明没有「一味给满分」
    full_rate_gap = (model_full - human_full) / n

    point_diff = {}
    for pname, pts in sorted(by_point.items()):
        hn = len(pts)
        hz = sum(1 for h, _, _ in pts if _is_zero(h))
        mz = sum(1 for _, m, _ in pts if _is_zero(m))
        hf = sum(1 for h, _, mx in pts if _is_full(h, mx))
        mf = sum(1 for _, m, mx in pts if _is_full(m, mx))
        hz_cases = [(h, m, mx) for h, m, mx in pts if _is_zero(h)]
        ff = sum(1 for h, m, mx in hz_cases if _is_full(m, mx))
        point_diff[pname] = {
            "n": hn,
            "human_zero_pct": round(hz / hn * 100, 1) if hn else 0,
            "model_zero_pct": round(mz / hn * 100, 1) if hn else 0,
            "human_full_pct": round(hf / hn * 100, 1) if hn else 0,
            "model_full_pct": round(mf / hn * 100, 1) if hn else 0,
            "deduct_recall_pct": round(
                sum(1 for h, m, _ in hz_cases if _is_zero(m)) / len(hz_cases) * 100, 1
            )
            if hz_cases
            else None,
            "false_full_pct": round(ff / len(hz_cases) * 100, 1) if hz_cases else None,
            "human_zero_count": hz,
        }

    # 混淆：人工0/满 vs 模型0/满（四格，外行版）
    both_zero = sum(1 for h, m, _ in triples if _is_zero(h) and _is_zero(m))
    both_full = sum(
        1 for h, m, mx in triples if _is_full(h, mx) and _is_full(m, mx)
    )
    human0_model_full = false_full
    human_full_model0 = sum(
        1 for h, m, mx in triples if _is_full(h, mx) and _is_zero(m)
    )

    verdict = "pass"
    notes = []
    if abs(full_rate_gap) > 0.05:
        verdict = "caution"
        notes.append(
            f"模型满分率与人工相差 {abs(full_rate_gap)*100:.1f} 个百分点，需关注是否偏向给满分。"
        )
    else:
        notes.append(
            f"模型满分率 {model_full/n*100:.1f}% 与人工 {human_full/n*100:.1f}% 接近，未见明显「全给满分」。"
        )
    if model_zero >= human_zero * 0.8:
        notes.append(
            f"模型给出 0 分的比例 {model_zero/n*100:.1f}% ≥ 人工 {human_zero/n*100:.1f}%，说明有在扣分。"
        )
    if deduct_recall is not None:
        notes.append(
            f"人工判 0 分时，模型也判 0 分的比例为 {deduct_recall*100:.1f}%（扣分识别率）。"
        )
        if deduct_recall < 0.5:
            verdict = "caution"
            notes.append("扣分识别率偏低，存在「该扣仍给分」风险。")
    if false_full_rate > 0.35:
        verdict = "caution"
        notes.append(
            f"人工已扣为 0 分时，模型仍给满分的比例为 {false_full_rate*100:.1f}%（乱给满分率）。"
        )

    return {
        "n": n,
        "human_zero_pct": round(human_zero / n * 100, 1),
        "model_zero_pct": round(model_zero / n * 100, 1),
        "human_full_pct": round(human_full / n * 100, 1),
        "model_full_pct": round(model_full / n * 100, 1),
        "full_rate_gap_pp": round(full_rate_gap * 100, 1),
        "deduct_recall_pct": round(deduct_recall * 100, 1) if deduct_recall is not None else None,
        "false_full_pct": round(false_full_rate * 100, 1),
        "false_full_count": false_full,
        "human_zero_count": human_zero,
        "confusion": {
            "both_zero": both_zero,
            "both_full": both_full,
            "human0_model_full": human0_model_full,
            "human_full_model0": human_full_model0,
        },
        "by_point": point_diff,
        "verdict": verdict,
        "verdict_notes": notes,
    }


def build_sample_records(
    df: pd.DataFrame,
    rules: Dict[str, Dict],
    model_cfg: Dict[str, str],
) -> List[Dict[str, Any]]:
    pred_col, resp_col, fail_col = model_cfg["pred"], model_cfg["resp"], model_cfg["fail"]
    records = []
    for idx, row in df.iterrows():
        topic_id = row["topic_id"]
        topic_rules = rules.get(topic_id)
        if not topic_rules:
            continue
        pred_scores, parse_failed = extract_model_scores(
            row, topic_rules, pred_col, resp_col, fail_col
        )
        parsed_json = parse_response_json(str(row.get(resp_col, "") or ""))
        entry: Dict[str, Any] = {
            "row_index": int(idx),
            "topic_id": topic_id,
            "topic_label": TOPIC_LABELS.get(topic_id, topic_id),
            "student_image_url": str(row.get("学生作答原图", "") or ""),
            "parse_failed": parse_failed,
            "fail_reason": _clean_str(row.get(fail_col)),
            "points": {},
        }
        for p in topic_rules["points"]:
            name = p["name"]
            num = name.replace("采分点", "")
            human_s = _to_num(row.get(name))
            human_r = _clean_str(row.get(f"原因{num}"))
            model_s = pred_scores.get(name)
            model_r = None
            if parsed_json:
                if f"原因{num}" in parsed_json:
                    model_r = _clean_str(parsed_json.get(f"原因{num}"))
                elif isinstance(parsed_json.get(f"采分点{num}"), dict):
                    model_r = _clean_str(parsed_json[f"采分点{num}"].get("reason"))
            entry["points"][name] = {
                "human_score": human_s,
                "human_reason": human_r,
                "model_score": model_s,
                "model_reason": model_r,
                "score_ok": _scores_equal(human_s, model_s) if model_s is not None else None,
            }
        records.append(entry)
    return records


def _dist_bar(label: str, human_pct: float, model_pct: float) -> str:
    return (
        f"<div class='bar-row'>"
        f"<span class='bar-label'>{html.escape(label)}</span>"
        f"<span class='small' style='width:36px'>人工</span>"
        f"<div class='bar-track'><div class='bar-fill-h' style='width:{min(human_pct,100)}%'></div></div>"
        f"<span class='bar-pct'>{human_pct:.1f}%</span></div>"
        f"<div class='bar-row'>"
        f"<span class='bar-label'></span>"
        f"<span class='small' style='width:36px'>模型</span>"
        f"<div class='bar-track'><div class='bar-fill-m' style='width:{min(model_pct,100)}%'></div></div>"
        f"<span class='bar-pct'>{model_pct:.1f}%</span></div>"
    )


def build_html(
    stats: Dict[str, Any],
    diff: Dict[str, Any],
    records: List[Dict[str, Any]],
    rules: Dict[str, Dict],
) -> str:
    acc = stats["micro_accuracy"] * 100
    exact = stats["exact_sample_match_rate"] * 100
    kappa = stats.get("micro_cohen_kappa")
    verdict = diff.get("verdict", "pass")
    callout_cls = "ok" if verdict == "pass" else "warn"

    parts = [
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        "<title>数学作图题评测 · GPT 5.5</title>",
        f"<style>{REPORT_CSS}</style></head><body><div class='wrap'>",
        "<h1>数学作图题评测报告 · GPT 5.5</h1>",
        "<div class='meta'>",
        f"数据源：<code>sample_作图题_g3.5flash+GPT5.5.csv</code><br>",
        f"范围：数学 3 道题 · 去重后 <b>{stats['samples_dedup']}</b> 条学生作答<br>",
        f"生成日期：{date.today().isoformat()} · ",
        "<a href='README.md'>文档索引</a> · ",
        "<a href='评测说明.md'>指标说明</a>",
        "</div>",
        "<nav class='nav'>",
        "<a href='#summary'>结论摘要</a>",
        "<a href='#diff'>差异化验证</a>",
        "<a href='#metrics'>一致率</a>",
        "<a href='#points'>分采分点</a>",
        "<a href='#topics'>分题</a>",
        "<a href='#samples'>样本明细</a>",
        "</nav>",
        # --- 摘要 ---
        "<h2 id='summary'>一、结论摘要（给业务看）</h2>",
        "<div class='section'>",
        "<p class='lead'>",
        f"GPT 5.5 在 <b>{stats['scored_instances']}</b> 个采分点判断上，与人工得分一致率为 <b>{acc:.1f}%</b>；",
        f"整份作答所有采分点全部一致的比例为 <b>{exact:.1f}%</b>（{stats['exact_sample_match']}/{stats['exact_sample_valid']} 条）。",
        "</p>",
        (
            f"<div class='callout {callout_cls}'>"
            "<b>有没有「不差异化、全给对」？</b><br>"
            + "<br>".join(html.escape(n) for n in diff.get("verdict_notes", []))
            + "</div>"
        ),
        "<div class='cards'>",
        f"<div class='card'><div class='label'>得分一致率</div><div class='value'>{acc:.1f}%</div>"
        f"<div class='sub'>与人工标注完全相同</div></div>",
        f"<div class='card'><div class='label'>整卷全对一致</div><div class='value'>{exact:.1f}%</div>"
        f"<div class='sub'>该生所有采分点均一致</div></div>",
    ]
    if diff.get("deduct_recall_pct") is not None:
        parts.append(
            f"<div class='card'><div class='label'>扣分识别率</div>"
            f"<div class='value green'>{diff['deduct_recall_pct']:.1f}%</div>"
            f"<div class='sub'>人工=0 分时模型也判 0 分</div></div>"
        )
    parts.append(
        f"<div class='card'><div class='label'>乱给满分率</div>"
        f"<div class='value amber'>{diff.get('false_full_pct', 0):.1f}%</div>"
        f"<div class='sub'>人工=0 分但模型仍给满分（{diff.get('false_full_count',0)}/{diff.get('human_zero_count',0)} 次）</div></div>"
    )
    parts.append("</div></div>")

    # --- 差异化 ---
    parts.extend([
        "<h2 id='diff'>二、差异化验证（外行可读）</h2>",
        "<div class='section'>",
        "<p class='lead'>",
        "若模型「不会差异化」，通常表现为：<b>满分率远高于人工</b>、<b>几乎从不给 0 分</b>。",
        "下面直接对比人工与 GPT 5.5 的打分分布。",
        "</p>",
        "<h3>2.1 得分分布对比（全局）</h3>",
        _dist_bar("给 0 分（扣分）", diff["human_zero_pct"], diff["model_zero_pct"]),
        _dist_bar("给满分", diff["human_full_pct"], diff["model_full_pct"]),
        "<p class='footnote'>",
        f"满分率差：模型比人工 {diff['full_rate_gap_pp']:+.1f} 个百分点（接近 0 表示分布一致，而非一味满分）。",
        "</p>",
        "<h3>2.2 四格对照（人工 vs 模型）</h3>",
        "<table><thead><tr><th>情况</th><th>次数</th><th>含义</th></tr></thead><tbody>",
    ])
    conf = diff.get("confusion", {})
    rows_conf = [
        ("人工 0 · 模型 0", conf.get("both_zero", 0), "该扣都扣到了"),
        ("人工满分 · 模型满分", conf.get("both_full", 0), "该对都对了"),
        ("人工 0 · 模型仍满分", conf.get("human0_model_full", 0), "⚠ 可能乱给满分"),
        ("人工满分 · 模型 0", conf.get("human_full_model0", 0), "过严，误扣"),
    ]
    for label, cnt, meaning in rows_conf:
        parts.append(
            f"<tr><td>{html.escape(label)}</td><td><b>{cnt}</b></td><td>{html.escape(meaning)}</td></tr>"
        )
    parts.append("</tbody></table>")

    parts.append("<h3>2.3 分采分点：扣分与满分比例</h3><table>")
    parts.append(
        "<thead><tr><th>采分点</th><th>n</th>"
        "<th>人工0分%</th><th>模型0分%</th>"
        "<th>人工满分%</th><th>模型满分%</th>"
        "<th>扣分识别率</th><th>乱给满分率</th></tr></thead><tbody>"
    )
    for pname, ps in sorted(diff.get("by_point", {}).items()):
        dr = f"{ps['deduct_recall_pct']:.1f}%" if ps.get("deduct_recall_pct") is not None else "—"
        ff = f"{ps['false_full_pct']:.1f}%" if ps.get("false_full_pct") is not None else "—"
        parts.append(
            f"<tr><td>{html.escape(pname)}</td><td>{ps['n']}</td>"
            f"<td>{ps['human_zero_pct']}%</td><td>{ps['model_zero_pct']}%</td>"
            f"<td>{ps['human_full_pct']}%</td><td>{ps['model_full_pct']}%</td>"
            f"<td>{dr}</td><td>{ff}</td></tr>"
        )
    parts.append("</tbody></table></div>")

    # --- 一致率 ---
    parts.extend([
        "<h2 id='metrics'>三、一致率指标</h2>",
        "<div class='section'>",
        "<div class='callout'>",
        "<b>主指标（建议对外）：得分一致率</b> = 模型得分与人工完全相同的比例。<br>",
        "<b>辅助（专业）：Cohen's κ</b> = "
        + (f"{kappa:.3f}（扣除偶然一致，越高越可靠）" if kappa is not None else "N/A")
        + " — 详见 <a href='评测说明.md'>评测说明</a>。",
        "</div>",
        "<table><thead><tr><th>采分点</th><th>n</th><th>一致率</th><th>κ</th><th>平均误差(分)</th></tr></thead><tbody>",
    ])
    for pname, s in sorted(stats.get("by_point", {}).items()):
        k = s.get("cohen_kappa")
        k_disp = f"{k:.3f}" if k is not None else "—"
        parts.append(
            f"<tr><td>{html.escape(pname)}</td><td>{s['n']}</td>"
            f"<td><b>{s['accuracy']*100:.1f}%</b></td><td>{k_disp}</td><td>{s['mae']}</td></tr>"
        )
    parts.append(
        f"</tbody></table><p class='footnote'>解析失败 {stats['parse_fail_rows']} 条，未计入上表。</p></div>"
    )

    # --- 分题 ---
    parts.append("<h2 id='topics'>四、分题一致率</h2><div class='section'><table>")
    parts.append("<thead><tr><th>题目</th><th>采分点</th><th>n</th><th>一致率</th></tr></thead><tbody>")
    for tid, pmap in sorted(stats.get("by_topic", {}).items()):
        label = TOPIC_LABELS.get(tid, tid)
        first = True
        for pname, ps in sorted(pmap.items()):
            td_label = html.escape(label) if first else ""
            first = False
            parts.append(
                f"<tr><td>{td_label}</td><td>{html.escape(pname)}</td>"
                f"<td>{ps['n']}</td><td>{ps['accuracy']*100:.1f}%</td></tr>"
            )
    parts.append("</tbody></table></div>")

    # --- 样本 ---
    parts.append("<h2 id='samples'>五、样本明细（可展开）</h2>")
    by_topic: Dict[str, List[Dict]] = defaultdict(list)
    for rec in records:
        by_topic[rec["topic_id"]].append(rec)

    for tid in sorted(by_topic.keys()):
        label = TOPIC_LABELS.get(tid, tid)
        parts.append(f"<div class='topic-block'><h3>{html.escape(label)}</h3>")
        for rec in by_topic[tid]:
            n_ok = sum(
                1 for v in rec["points"].values() if v.get("score_ok") is True
            )
            n_tot = sum(1 for v in rec["points"].values() if v.get("model_score") is not None)
            badge = (
                "<span class='badge ok'>全一致</span>"
                if n_tot and n_ok == n_tot
                else f"<span class='badge ng'>不一致 {n_tot - n_ok}/{n_tot}</span>"
            )
            img = rec.get("student_image_url") or ""
            img_esc = html.escape(img)
            summary = f"样本 #{rec['row_index']+1} {badge}"
            rows = []
            for pname in sorted(rec["points"].keys()):
                v = rec["points"][pname]
                hs, ms = v.get("human_score"), v.get("model_score")
                ok = v.get("score_ok")
                badge_s = (
                    "<span class='badge ok'>一致</span>"
                    if ok
                    else ("<span class='badge ng'>不一致</span>" if ok is False else "<span class='badge na'>—</span>")
                )
                rows.append(
                    f"<tr><td>{html.escape(pname)}</td>"
                    f"<td>{_fmt_score(hs)}</td><td>{_fmt_score(ms)}</td><td>{badge_s}</td></tr>"
                )
            img_html = (
                f"<a href='{img_esc}' target='_blank'><img src='{img_esc}' loading='lazy'/></a>"
                if img
                else "无图"
            )
            fail = ""
            if rec.get("parse_failed"):
                fail = f"<p class='small' style='color:#991b1b'>⚠ {html.escape(rec.get('fail_reason') or '解析失败')}</p>"
            parts.append(
                f"<details class='sample'><summary>{summary}</summary>"
                f"<div class='sample-inner'><div class='img-box'>{img_html}</div>"
                f"<div style='padding:10px'><table><thead><tr>"
                f"<th>采分点</th><th>人工</th><th>GPT5.5</th><th></th></tr></thead>"
                f"<tbody>{''.join(rows)}</tbody></table>{fail}</div></div></details>"
            )
        parts.append("</div>")

    parts.extend(["</div></body></html>"])
    return "\n".join(parts)


def main() -> None:
    rules = parse_rules_file(MATH_RULES)
    df = load_df(CSV_PATH, set(rules.keys()))
    stats = eval_model(df, rules, GPT_CFG)
    diff = compute_differentiation(df, rules, GPT_CFG)
    records = build_sample_records(df, rules, GPT_CFG)

    payload = {"stats": stats, "differentiation": diff, "sample_count": len(records)}
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    html_text = build_html(stats, diff, records, rules)
    OUT_HTML.write_text(html_text, encoding="utf-8")
    print("已生成:", OUT_HTML)
    print("数据:", OUT_JSON)
    print("\n差异化结论:")
    for note in diff.get("verdict_notes", []):
        print(" ", note)


if __name__ == "__main__":
    main()
