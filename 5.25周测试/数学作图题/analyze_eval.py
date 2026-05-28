# -*- coding: utf-8 -*-
"""从 AI 跑批 CSV 生成数学作图题评测报告（仅数学题目）。"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

ROOT = Path(__file__).resolve().parent
PARENT = ROOT.parent.parent / "数学作图题"
sys.path.insert(0, str(PARENT))

from rules_parser import parse_rules_file  # noqa: E402
from run_eval import _scores_equal, compute_stats_by_point, reason_match  # noqa: E402

DEFAULT_CSV = ROOT / "sample_作图题_AI跑批结果_1464515464.csv"
MATH_RULES = PARENT / "数学评分规则.txt"
OUTPUT_JSON = ROOT / "model_outputs.json"
OUTPUT_STATS = ROOT / "stats_by_point.json"
OUTPUT_REPORT = ROOT / "评测报告.html"

REPORT_CSS = """
* { box-sizing: border-box; }
body { font-family: 'Microsoft YaHei', 'Segoe UI', sans-serif; margin: 0; background: #eef1f5; color: #2c3e50; }
.wrap { max-width: 1280px; margin: 0 auto; padding: 24px 20px 48px; }
h1 { margin: 0 0 6px; font-size: 24px; }
.meta { color: #64748b; font-size: 14px; margin-bottom: 24px; line-height: 1.6; }
h2 { font-size: 18px; margin: 32px 0 12px; padding-bottom: 8px; border-bottom: 2px solid #cbd5e1; }
h3 { font-size: 16px; margin: 0 0 10px; color: #334155; }
.cards { display: flex; flex-wrap: wrap; gap: 12px; margin: 12px 0 20px; }
.card { background: #fff; border-radius: 10px; padding: 14px 16px; min-width: 150px; flex: 1; box-shadow: 0 1px 4px rgba(15,23,42,.08); }
.card-title { font-weight: 700; margin-bottom: 10px; }
.metric { display: flex; justify-content: space-between; font-size: 13px; color: #64748b; margin: 6px 0 2px; }
.metric strong { color: #2563eb; font-size: 15px; }
.metric strong.green { color: #16a34a; }
.bar { height: 6px; background: #e2e8f0; border-radius: 999px; overflow: hidden; margin-bottom: 8px; }
.bar-fill { height: 100%; border-radius: 999px; }
.bar-fill.score { background: #3b82f6; }
.bar-fill.reason { background: #22c55e; }
.card-meta { font-size: 12px; color: #94a3b8; }
.topic-block { background: #fff; border-radius: 12px; padding: 18px 20px; margin: 20px 0; box-shadow: 0 1px 4px rgba(15,23,42,.08); }
.rules { font-size: 13px; color: #475569; margin: 0 0 14px; padding-left: 18px; }
.sample { border: 1px solid #e2e8f0; border-radius: 10px; margin: 16px 0; overflow: hidden; background: #fff; }
.sample-head { display: flex; align-items: center; gap: 12px; padding: 10px 14px; background: #f8fafc; border-bottom: 1px solid #e2e8f0; font-size: 13px; }
.sample-head .idx { font-weight: 700; color: #334155; }
.sample-body { display: grid; grid-template-columns: 220px 1fr; gap: 0; }
.img-box { padding: 12px; background: #fafafa; border-right: 1px solid #e2e8f0; text-align: center; }
.img-label { font-size: 12px; font-weight: 700; color: #475569; margin-bottom: 8px; }
.img-box img { max-width: 100%; max-height: 280px; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; cursor: pointer; }
.img-box a.link { font-size: 12px; color: #2563eb; word-break: break-all; display: block; margin-top: 6px; }
.fail-banner { padding: 8px 14px; background: #fef2f2; color: #991b1b; font-size: 12px; border-top: 1px solid #fecaca; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { border-bottom: 1px solid #eef2f7; padding: 8px 10px; text-align: left; vertical-align: top; }
th { background: #f1f5f9; color: #475569; font-weight: 600; }
tr:last-child td { border-bottom: none; }
.col-point { width: 72px; font-weight: 600; color: #334155; }
.col-human { background: #fffbeb; }
.col-model { background: #eff6ff; }
.score { font-weight: 700; font-size: 14px; }
.reason { color: #64748b; font-size: 12px; margin-top: 4px; word-break: break-all; }
.badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; }
.badge.ok { background: #dcfce7; color: #166534; }
.badge.ng { background: #fee2e2; color: #991b1b; }
.badge.na { background: #f1f5f9; color: #64748b; }
@media (max-width: 900px) {
  .sample-body { grid-template-columns: 1fr; }
  .img-box { border-right: none; border-bottom: 1px solid #e2e8f0; }
}
"""


def _to_num(v: Any) -> Optional[float]:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _clean_str(v: Any) -> Optional[str]:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = str(v).strip()
    return s if s else None


def _fmt_score(v: Any) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "—"
    if float(v) == int(float(v)):
        return str(int(float(v)))
    return str(v)


def parse_prediction_text(text: str) -> Dict[str, float]:
    out: Dict[str, float] = {}
    if not text or (isinstance(text, float) and pd.isna(text)):
        return out
    for m in re.finditer(r"采分点(\d+)\s*=\s*([0-9.]+)", str(text)):
        out[f"采分点{m.group(1)}"] = float(m.group(2))
    return out


def parse_response_json(raw: str) -> Dict[str, Any]:
    if not raw or (isinstance(raw, float) and pd.isna(raw)):
        return {}
    text = str(raw).strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.I)
    if fence:
        text = fence.group(1).strip()
    else:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            text = text[start : end + 1]
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def detect_model_columns(df: pd.DataFrame) -> Tuple[str, str, str]:
    pred = fail = resp = None
    for c in df.columns:
        if c.endswith("_预测"):
            pred = c
        elif c.endswith("_失败原因"):
            fail = c
        elif c.endswith("_响应"):
            resp = c
    if not pred:
        raise ValueError("未找到模型预测列（*_预测）")
    return pred, fail or "", resp or ""


def load_csv(path: Path, math_topics: set[str]) -> pd.DataFrame:
    df = pd.read_csv(path, encoding="utf-8-sig")
    df = df[df["topic_id"].isin(math_topics)].copy()
    dedup_key = df["topic_id"].astype(str) + "|" + df["学生作答原图"].astype(str)
    df = df.loc[~dedup_key.duplicated(keep="first")].copy()
    df.reset_index(drop=False, inplace=True)
    return df


def row_to_output(
    idx: int,
    row: pd.Series,
    rules: Dict[str, Dict],
    pred_col: str,
    fail_col: str,
    resp_col: str,
) -> Optional[Dict[str, Any]]:
    topic_id = row.get("topic_id")
    topic_rules = rules.get(topic_id)
    if not topic_rules:
        return None

    fail_reason = _clean_str(row.get(fail_col)) if fail_col else None
    pred_text = row.get(pred_col)
    parsed_json = parse_response_json(row.get(resp_col, "")) if resp_col else {}
    pred_scores = parse_prediction_text(str(pred_text) if pd.notna(pred_text) else "")
    if not pred_scores and parsed_json:
        for p in topic_rules["points"]:
            name = p["name"]
            num = name.replace("采分点", "")
            if name in parsed_json:
                pred_scores[name] = _to_num(parsed_json[name])
            elif f"采分点{num}" in parsed_json:
                pred_scores[name] = _to_num(parsed_json[f"采分点{num}"])

    entry: Dict[str, Any] = {
        "row_index": int(row.get("index", idx)),
        "topic_id": topic_id,
        "student_image_url": str(row.get("学生作答原图", "") or ""),
        "parse_failed": bool(fail_reason) or not pred_scores,
        "fail_reason": fail_reason,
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
            elif isinstance(parsed_json.get(name), dict):
                model_r = _clean_str(parsed_json[name].get("reason"))
        entry[name] = {
            "human_score": human_s,
            "human_reason": human_r,
            "model_score": model_s,
            "model_reason": model_r,
        }
    return entry


def build_outputs(df: pd.DataFrame, rules: Dict[str, Dict]) -> Tuple[List[Dict], str]:
    pred_col, fail_col, resp_col = detect_model_columns(df)
    model_name = pred_col[: -len("_预测")]
    outputs = []
    for i, row in df.iterrows():
        rec = row_to_output(i, row, rules, pred_col, fail_col, resp_col)
        if rec:
            outputs.append(rec)
    return outputs, model_name


def _topic_point_stats(records: List[Dict], points: List[Dict]) -> List[Dict[str, Any]]:
    rows = []
    for p in points:
        pname = p["name"]
        scored = [
            r.get(pname, {})
            for r in records
            if r.get(pname, {}).get("model_score") is not None
        ]
        n = len(scored)
        failed = len(records) - n
        sa = sum(
            1 for v in scored
            if v.get("human_score") is not None and _scores_equal(v["human_score"], v["model_score"])
        )
        ra = sum(
            1 for v in scored
            if reason_match(str(v.get("human_reason") or ""), str(v.get("model_reason") or ""))
        )
        rows.append({
            "name": pname,
            "count": n,
            "failed": failed,
            "score_rate": sa / n if n else 0,
            "reason_rate": ra / n if n else 0,
            "score_agree": sa,
            "reason_agree": ra,
        })
    return rows


def _render_stat_cards(items: List[Tuple[str, float, float, int, int, str]]) -> str:
    parts = ["<div class='cards'>"]
    for title, score_rate, reason_rate, n, failed, extra in items:
        fail_tip = f"，失败 {failed} 条" if failed else ""
        parts.append(
            f"<div class='card'>"
            f"<div class='card-title'>{html.escape(title)}</div>"
            f"<div class='metric'><span>得分一致</span><strong>{score_rate * 100:.0f}%</strong></div>"
            f"<div class='bar'><div class='bar-fill score' style='width:{score_rate * 100:.1f}%'></div></div>"
            f"<div class='metric'><span>原因一致</span><strong class='green'>{reason_rate * 100:.0f}%</strong></div>"
            f"<div class='bar'><div class='bar-fill reason' style='width:{reason_rate * 100:.1f}%'></div></div>"
            f"<div class='card-meta'>有效 n={n}{html.escape(fail_tip)}{html.escape(extra)}</div>"
            f"</div>"
        )
    parts.append("</div>")
    return "".join(parts)


def _render_sample_block(rec: Dict, points: List[Dict], model_name: str) -> str:
    img_url = rec.get("student_image_url") or ""
    img_esc = html.escape(img_url)
    fail = rec.get("parse_failed")
    fail_reason = rec.get("fail_reason") or "模型未返回有效预测"

    rows_html: List[str] = []
    for p in points:
        pname = p["name"]
        v = rec.get(pname, {})
        hs, hr = v.get("human_score"), v.get("human_reason") or ""
        ms, mr = v.get("model_score"), v.get("model_reason") or ""

        if ms is None and fail:
            score_ok = reason_ok = "—"
            badge_score = badge_reason = "na"
        else:
            score_ok = "是" if _scores_equal(hs, ms) else "否"
            reason_ok = "是" if reason_match(str(hr), str(mr)) else "否"
            badge_score = "ok" if score_ok == "是" else "ng"
            badge_reason = "ok" if reason_ok == "是" else "ng"

        hr_disp = html.escape(str(hr)) if hr else "—"
        mr_disp = html.escape(str(mr)) if mr else "—"
        rows_html.append(
            "<tr>"
            f"<td class='col-point'>{html.escape(pname)}</td>"
            f"<td class='col-human'><div class='score'>{_fmt_score(hs)}</div>"
            f"<div class='reason'>{hr_disp}</div></td>"
            f"<td class='col-model'><div class='score'>{_fmt_score(ms)}</div>"
            f"<div class='reason'>{mr_disp}</div></td>"
            f"<td><span class='badge {badge_score}'>{score_ok}</span></td>"
            f"<td><span class='badge {badge_reason}'>{reason_ok}</span></td>"
            "</tr>"
        )

    if img_url:
        img_section = (
            f"<a href='{img_esc}' target='_blank' rel='noopener'>"
            f"<img src='{img_esc}' alt='学生作答原图' loading='lazy'/></a>"
            f"<a class='link' href='{img_esc}' target='_blank' rel='noopener'>在新窗口打开原图</a>"
        )
    else:
        img_section = "<div class='reason'>无原图链接</div>"

    fail_banner = ""
    if fail:
        fail_banner = f"<div class='fail-banner'>⚠ {html.escape(fail_reason)}</div>"

    block = (
        "<div class='sample'>"
        f"<div class='sample-head'><span class='idx'>样本 #{rec['row_index'] + 1}</span></div>"
        "<div class='sample-body'>"
        "<div class='img-box'>"
        "<div class='img-label'>学生作答原图</div>"
        f"{img_section}"
        "</div>"
        "<div style='overflow-x:auto'>"
        "<table>"
        "<thead><tr>"
        "<th>采分点</th>"
        "<th class='col-human'>人工 Ground Truth<br><small>得分 / 原因</small></th>"
        f"<th class='col-model'>模型判断 · {html.escape(model_name)}<br><small>得分 / 原因</small></th>"
        "<th>得分一致</th><th>原因一致</th>"
        "</tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody>"
        "</table></div></div>"
        f"{fail_banner}"
        "</div>"
    )
    return block


def build_math_report_html(
    outputs: List[Dict],
    rules: Dict[str, Dict],
    stats: Dict[str, Dict],
    *,
    model_name: str,
    sample_count: int,
    out_path: Path,
) -> None:
    by_topic: Dict[str, List[Dict]] = {}
    for rec in outputs:
        by_topic.setdefault(rec["topic_id"], []).append(rec)

    global_cards = []
    for pname in sorted(stats):
        s = stats[pname]
        extra = f"（{s['score_agree']}/{s['count']} 得分，{s['reason_agree']}/{s['count']} 原因）"
        global_cards.append((
            pname, s["score_agree_rate"], s["reason_agree_rate"],
            s["count"], s.get("count_failed", 0), extra,
        ))

    body_parts = [
        "<!DOCTYPE html>",
        "<html lang='zh-CN'>",
        "<head>",
        "<meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>数学作图题评测报告 · {html.escape(model_name)}</title>",
        f"<style>{REPORT_CSS}</style>",
        "</head>",
        "<body>",
        "<div class='wrap'>",
        "<h1>数学作图题评测报告</h1>",
        "<div class='meta'>",
        f"模型：<b>{html.escape(model_name)}</b><br>",
        "数据源：sample_作图题_AI跑批结果_1464515464.csv<br>",
        f"范围：仅数学题目（{len(by_topic)} 道，{sample_count} 条样本，已去重）<br>",
        f"生成日期：{date.today().isoformat()}",
        "</div>",
        "<h2>一、各采分点一致率（数学汇总）</h2>",
        _render_stat_cards(global_cards),
        "<h2>二、分题明细：学生原图 · 人工 Ground Truth · 模型判断</h2>",
    ]

    for topic_id in sorted(by_topic.keys()):
        topic_rules = rules.get(topic_id)
        if not topic_rules:
            continue
        points = topic_rules["points"]
        records = by_topic[topic_id]
        point_stats = _topic_point_stats(records, points)

        body_parts.append("<div class='topic-block'>")
        body_parts.append(f"<h3>题目 {html.escape(topic_id)}</h3>")
        body_parts.append("<ul class='rules'>")
        for p in points:
            desc = (p.get("description") or "")[:60]
            max_s = p.get("max_score")
            max_tip = f"（满分 {max_s} 分）" if max_s else ""
            body_parts.append(
                f"<li><b>{html.escape(p['name'])}</b>{html.escape(max_tip)}：{html.escape(desc)}…</li>"
            )
        body_parts.append("</ul>")

        topic_cards = [
            (ps["name"], ps["score_rate"], ps["reason_rate"], ps["count"], ps["failed"], "")
            for ps in point_stats
        ]
        body_parts.append(_render_stat_cards(topic_cards))

        for rec in records:
            body_parts.append(_render_sample_block(rec, points, model_name))

        body_parts.append("</div>")

    body_parts.extend(["</div>", "</body>", "</html>"])
    out_path.write_text("\n".join(body_parts), encoding="utf-8")
    print("已生成报告:", out_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="数学作图题 AI 跑批评测报告")
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--report", type=Path, default=OUTPUT_REPORT)
    args = parser.parse_args()

    if not args.csv.exists():
        raise SystemExit(f"找不到 CSV: {args.csv}")

    math_rules = parse_rules_file(MATH_RULES)
    math_topics = set(math_rules.keys())
    df = load_csv(args.csv, math_topics)
    outputs, model_name = build_outputs(df, math_rules)
    stats = compute_stats_by_point(outputs, math_rules)

    OUTPUT_JSON.write_text(json.dumps(outputs, ensure_ascii=False, indent=2), encoding="utf-8")
    OUTPUT_STATS.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    build_math_report_html(
        outputs, math_rules, stats,
        model_name=model_name,
        sample_count=len(df),
        out_path=args.report,
    )

    print(f"模型: {model_name}")
    print(f"数学样本: {len(df)} 条（去重后），题目 {len(set(r['topic_id'] for r in outputs))} 道")
    print(f"报告: {args.report}")
    print("\n=== 数学 · 各采分点 ===")
    for pname in sorted(stats):
        s = stats[pname]
        print(
            f"  {pname}: 得分 {s['score_agree_rate']*100:.1f}% ({s['score_agree']}/{s['count']}), "
            f"原因 {s['reason_agree_rate']*100:.1f}% ({s['reason_agree']}/{s['count']})"
        )


if __name__ == "__main__":
    main()
