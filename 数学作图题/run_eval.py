# -*- coding: utf-8 -*-
"""
评测流程：
1. 读取 sample.xlsx、评分规则；按 topic 取标答图（Excel 内嵌 image1..6，按题目顺序对应）。
2. 对每一行：标答图 + 学生作答图 + 该题规则文本 → 调用 Gemini，得到每个采分点的得分与原因。
3. 统计：按采分点（采分点1、采分点2…）分别算 得分一致率、原因一致率（原因模糊匹配）。
"""

import html
import json
import re
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple

import pandas as pd

from rules_parser import load_all_rules, get_topic_order_from_sheet


BASE = Path(__file__).resolve().parent
MATH_RULES = BASE / "数学评分规则.txt"
PHYSICS_RULES = BASE / "物理评分规则.txt"
SAMPLE_XLSX = BASE / "sample.xlsx"
STD_IMAGES_DIR = BASE / "std_images"
OUTPUT_JSON = BASE / "model_outputs.json"   # 模型逐条输出
OUTPUT_STATS = BASE / "stats_by_point.json" # 按采分点统计
OUTPUT_EXCEL = BASE / "评测结果_更新版.xlsx"  # 基于原数据的更新表
OUTPUT_REPORT_HTML = BASE / "评测报告.html"   # 可视化报告


def build_topic_to_std_image(df: pd.DataFrame) -> Dict[str, Path]:
    """按表格中题目首次出现顺序，image1..image6 对应 6 个 topic_id。"""
    order = get_topic_order_from_sheet(df)
    mapping = {}
    for idx, topic_id in enumerate(order):
        n = idx + 1
        path = STD_IMAGES_DIR / f"image{n}.png"
        if path.exists():
            mapping[topic_id] = path
    return mapping


def rules_to_prompt_text(topic_rules: Dict[str, Any]) -> str:
    """把某题的规则转成给模型的说明文本。"""
    parts = []
    for p in topic_rules.get("points", []):
        parts.append(f"【{p['name']}】\n{p['description']}")
        if p.get("reasons"):
            parts.append("扣分/不给分条款：\n" + "\n".join(p["reasons"]))
    return "\n\n".join(parts)


def normalize_reason(s: str) -> str:
    """原因做模糊匹配前的规范化：去空白、标点。"""
    if not s or (isinstance(s, float) and pd.isna(s)):
        return ""
    s = re.sub(r"\s+", "", str(s).strip())
    s = re.sub(r"[，。、；：]", "", s)
    return s


def reason_match(human: str, model: str) -> bool:
    """原因是否一致（模糊）：规范后包含或相同。满分无原因时两边都空算一致。"""
    h = normalize_reason(human)
    m = normalize_reason(model)
    if not h and not m:
        return True
    if not h or not m:
        return False
    return h in m or m in h


def load_or_run_model_outputs(
    df: pd.DataFrame,
    topic_to_std: Dict[str, Path],
    rules: Dict[str, Dict],
    *,
    run_gemini: bool = False,
    limit_rows: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """
    若 run_gemini=True 则调用 Gemini 写 model_outputs.json；
    否则从 model_outputs.json 读取（用于只跑统计）。
    每条：{ row_index, topic_id, 采分点1: { score, reason }, ... }
    """
    if OUTPUT_JSON.exists() and not run_gemini and limit_rows is None:
        return json.loads(OUTPUT_JSON.read_text(encoding="utf-8"))

    rows = df.head(limit_rows) if limit_rows else df
    results = []
    for idx, row in rows.iterrows():
        topic_id = row["topic_id"]
        topic_rules = rules.get(topic_id)
        if not topic_rules:
            continue
        std_path = topic_to_std.get(topic_id)
        student_url = row.get("学生作答原图")
        if not student_url or (run_gemini and not std_path):
            continue

        # 占位：实际调用 Gemini 时在这里发请求，这里只生成“期望结构”
        entry = {
            "row_index": int(idx),
            "topic_id": topic_id,
            "student_image_url": str(student_url),
        }
        for p in topic_rules["points"]:
            name = p["name"]
            # 从表格取人工标注（列名：采分点1/原因1…）
            col_score = name
            num = name.replace("采分点", "")
            col_reason = "原因" + num
            human_s = _to_num(row.get(col_score))
            human_r = row.get(col_reason)
            entry[name] = {
                "human_score": human_s,
                "human_reason": human_r if pd.notna(human_r) and str(human_r).strip() else None,
                "model_score": None,
                "model_reason": None,
            }
        results.append(entry)
    return results


def _to_num(v) -> Optional[float]:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def compute_stats_by_point(
    outputs: List[Dict],
    rules: Dict[str, Dict],
) -> Dict[str, Dict[str, Any]]:
    """
    按采分点统计：采分点1、采分点2… 各自：
    - 有效条数（该题规则存在该点且表格有标注）
    - 得分一致数/率
    - 原因一致数/率（仅统计该点扣分且有原因的情况，模糊匹配；满分无原因算一致）
    """
    by_point: Dict[str, Dict[str, List[Tuple[Any, Any, Any, Any]]]] = {}
    for out in outputs:
        topic_id = out["topic_id"]
        topic_rules = rules.get(topic_id)
        if not topic_rules:
            continue
        for p in topic_rules["points"]:
            name = p["name"]
            if name not in by_point:
                by_point[name] = []
            rec = out.get(name)
            if not rec:
                continue
            human_score = rec.get("human_score")
            human_reason = rec.get("human_reason")
            model_score = rec.get("model_score")
            model_reason = rec.get("model_reason")
            if human_score is None and human_reason is None and model_score is None:
                continue
            by_point[name].append((human_score, human_reason, model_score, model_reason))

    stats = {}
    for point_name, list_of_tuples in by_point.items():
        n_total = len(list_of_tuples)
        # 只统计模型实际返回了结果的行（排除 API 失败行）
        scored = [(h_s, h_r, m_s, m_r) for h_s, h_r, m_s, m_r in list_of_tuples if m_s is not None]
        n_scored = len(scored)
        n_failed = n_total - n_scored
        score_agree = sum(
            1 for h_s, _, m_s, _ in scored
            if h_s is not None and _scores_equal(h_s, m_s)
        )
        # 原因一致率：满分时两边都无原因算一致；扣分时原因模糊匹配算一致
        reason_agree = sum(
            1 for h_s, h_r, m_s, m_r in scored
            if reason_match(str(h_r or ""), str(m_r or ""))
        )
        stats[point_name] = {
            "count": n_scored,
            "count_failed": n_failed,
            "score_agree": score_agree,
            "score_agree_rate": round(score_agree / n_scored, 4) if n_scored else 0,
            "reason_agree": reason_agree,
            "reason_total": n_scored,
            "reason_agree_rate": round(reason_agree / n_scored, 4) if n_scored else 0,
        }
    return stats


def apply_binary_correction(outputs: List[Dict], rules: Dict[str, Dict]) -> None:
    """对已有 model_outputs 做二元修正：二元采分点若 model_score 为 1 等中间值，强制为 0 或 满分。"""
    for rec in outputs:
        topic_rules = rules.get(rec.get("topic_id"))
        if not topic_rules:
            continue
        for p in topic_rules["points"]:
            if not p.get("is_binary") or p.get("max_score") is None:
                continue
            name = p["name"]
            if name not in rec or not isinstance(rec[name], dict):
                continue
            ms = rec[name].get("model_score")
            if ms is None:
                continue
            try:
                s = float(ms)
                max_s = float(p["max_score"])
                if s != 0 and s != max_s:
                    new_score = max_s if s >= max_s / 2 else 0
                    rec[name]["model_score"] = new_score
                    if new_score == max_s:
                        rec[name]["model_reason"] = None
            except (TypeError, ValueError):
                pass


def _scores_equal(a, b) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    return abs(float(a) - float(b)) < 0.01


def export_updated_excel(
    df_original: pd.DataFrame,
    outputs: List[Dict],
    rules: Dict[str, Dict],
    out_path: Path = OUTPUT_EXCEL,
) -> None:
    """基于原表 + model_outputs 生成更新版 Excel：保留原列，追加 模型_采分点/模型_原因、一致标识。"""
    out_path = Path(out_path)
    df = df_original.copy()
    row_data = {}
    for rec in outputs:
        topic_rules = rules.get(rec["topic_id"])
        points = [p["name"] for p in topic_rules["points"]] if topic_rules else []
        row_data[rec["row_index"]] = {"points": points, "rec": rec}
    max_point = 5
    new_cols = []
    for i in range(1, max_point + 1):
        new_cols.extend([f"模型_采分点{i}", f"模型_原因{i}", f"得分一致_采分点{i}", f"原因一致_采分点{i}"])
    new_cols.append("模型_总分")
    for c in new_cols:
        df[c] = None
    for idx, rec_item in row_data.items():
        if idx not in df.index:
            continue
        rec = rec_item["rec"]
        points = rec_item["points"]
        total = 0
        for name in points:
            num = name.replace("采分点", "")
            i = int(num)
            if i > max_point:
                continue
            val = rec.get(name, {})
            ms, mr = val.get("model_score"), val.get("model_reason")
            hs, hr = val.get("human_score"), val.get("human_reason")
            df.at[idx, f"模型_采分点{i}"] = ms
            df.at[idx, f"模型_原因{i}"] = mr if mr else ""
            if ms is not None:
                total += float(ms)
            df.at[idx, f"得分一致_采分点{i}"] = "是" if _scores_equal(hs, ms) else "否"
            df.at[idx, f"原因一致_采分点{i}"] = "是" if reason_match(str(hr or ""), str(mr or "")) else "否"
        df.at[idx, "模型_总分"] = total if total else None
    df.to_excel(out_path, index=False)
    print("已导出:", out_path)


def build_report_html(
    outputs: List[Dict],
    rules: Dict[str, Dict],
    stats: Dict[str, Dict],
    out_path: Path = OUTPUT_REPORT_HTML,
) -> None:
    """生成可视化报告 HTML：每题、每采分点 + 理由明晰，以及汇总一致率。"""
    out_path = Path(out_path)
    lines = [
        "<!DOCTYPE html><html><head><meta charset='utf-8'><title>评测报告</title>",
        "<style>",
        "body{ font-family: 'Microsoft YaHei', sans-serif; margin: 20px; background: #f5f5f5; }",
        "h1{ color: #333; }",
        "h2{ color: #555; margin-top: 24px; border-bottom: 1px solid #ddd; padding-bottom: 6px; }",
        "table{ border-collapse: collapse; width: 100%; margin: 12px 0; background: #fff; box-shadow: 0 1px 3px rgba(0,0,0,.1); }",
        "th,td{ border: 1px solid #ddd; padding: 8px 10px; text-align: left; }",
        "th{ background: #2c3e50; color: #fff; }",
        "tr:nth-child(even){ background: #f9f9f9; }",
        ".ok{ color: green; } .ng{ color: #c0392b; }",
        ".reason{ max-width: 320px; word-break: break-all; font-size: 0.9em; }",
        ".summary-cards{ display: flex; flex-wrap: wrap; gap: 12px; margin: 16px 0; }",
        ".card{ background: #fff; padding: 16px 20px; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,.1); min-width: 140px; }",
        ".card strong{ display: block; font-size: 1.4em; color: #2980b9; }",
        "</style></head><body>",
        "<h1>作图题评测报告</h1>",
    ]
    # 汇总：按采分点一致率
    lines.append("<h2>一、按采分点汇总（得分一致率 / 原因一致率）</h2>")
    lines.append("<div style='display:flex;flex-wrap:wrap;gap:8px;margin:12px 0;'>")
    for point_name, s in sorted(stats.items(), key=lambda x: x[0]):
        lines.append(
            f"<div style='flex:1;min-width:120px;background:#fff;padding:10px 14px;border-radius:6px;box-shadow:0 1px 2px rgba(0,0,0,.08);'>"
            f"<div style='font-weight:bold;margin-bottom:6px;'>{point_name}</div>"
            f"<div style='font-size:12px;color:#666;'>得分一致 <span style='color:#2980b9;font-weight:bold;'>{s['score_agree_rate']*100:.0f}%</span></div>"
            f"<div style='height:6px;background:#eee;border-radius:3px;overflow:hidden;margin:4px 0;'><div style='height:100%;width:{s['score_agree_rate']*100}%;background:#3498db;'></div></div>"
            f"<div style='font-size:12px;color:#666;'>原因一致 <span style='color:#27ae60;font-weight:bold;'>{s['reason_agree_rate']*100:.0f}%</span></div>"
            f"<div style='height:6px;background:#eee;border-radius:3px;overflow:hidden;'><div style='height:100%;width:{s['reason_agree_rate']*100}%;background:#2ecc71;'></div></div>"
            f"<small style='color:#999;'>(有效n={s['count']}"
            + (f"，失败{s['count_failed']}行" if s.get('count_failed') else "")
            + ")</small></div>"
        )
    lines.append("</div>")
    # 按题目：每题下每条作答的采分点+理由明细
    lines.append("<h2>二、按题目与作答明细（每题每采分点 + 理由）</h2>")
    by_topic = {}
    for rec in outputs:
        tid = rec["topic_id"]
        if tid not in by_topic:
            by_topic[tid] = []
        by_topic[tid].append(rec)
    topic_rules = {tid: rules.get(tid) for tid in by_topic}
    for topic_id in sorted(by_topic.keys()):
        topic_r = topic_rules.get(topic_id)
        points = [p for p in topic_r["points"]] if topic_r else []
        lines.append(f"<h3>题目 {topic_id}</h3>")
        if topic_r:
            lines.append("<p><b>评分规则摘要</b></p><ul>")
            for p in points:
                desc = (p.get("description") or "")[:80]
                reasons = p.get("reasons") or []
                r_str = " | ".join(reasons[:2]) if reasons else "无"
                lines.append(f"<li><b>{html.escape(p['name'])}</b>：{html.escape(desc)}…；扣分条款：{html.escape(r_str)}…</li>")
            lines.append("</ul>")
        # 该题各采分点汇总卡
        if points:
            topic_recs = by_topic[topic_id]
            lines.append("<div style='display:flex;flex-wrap:wrap;gap:8px;margin:10px 0 14px;'>")
            for p in points:
                pname = p["name"]
                scored = [
                    (r.get(pname, {}).get("human_score"), r.get(pname, {}).get("human_reason"),
                     r.get(pname, {}).get("model_score"), r.get(pname, {}).get("model_reason"))
                    for r in topic_recs
                    if r.get(pname, {}).get("model_score") is not None
                ]
                n = len(scored)
                failed = len(topic_recs) - n
                sa = sum(1 for h_s, _, m_s, _ in scored if h_s is not None and _scores_equal(h_s, m_s))
                ra = sum(1 for h_s, h_r, m_s, m_r in scored if reason_match(str(h_r or ""), str(m_r or "")))
                sar = sa / n if n else 0
                rar = ra / n if n else 0
                fail_tip = f"，失败{failed}行" if failed else ""
                lines.append(
                    f"<div style='background:#fff;padding:10px 14px;border-radius:6px;box-shadow:0 1px 2px rgba(0,0,0,.08);min-width:120px;'>"
                    f"<div style='font-weight:bold;margin-bottom:6px;'>{html.escape(pname)}</div>"
                    f"<div style='font-size:12px;color:#666;'>得分一致 <span style='color:#2980b9;font-weight:bold;'>{sar*100:.0f}%</span></div>"
                    f"<div style='height:6px;background:#eee;border-radius:3px;overflow:hidden;margin:4px 0;'><div style='height:100%;width:{sar*100}%;background:#3498db;'></div></div>"
                    f"<div style='font-size:12px;color:#666;'>原因一致 <span style='color:#27ae60;font-weight:bold;'>{rar*100:.0f}%</span></div>"
                    f"<div style='height:6px;background:#eee;border-radius:3px;overflow:hidden;'><div style='height:100%;width:{rar*100}%;background:#2ecc71;'></div></div>"
                    f"<small style='color:#999;'>(有效n={n}{html.escape(fail_tip)})</small></div>"
                )
            lines.append("</div>")
        lines.append("<table><thead><tr><th>行号</th>")
        for p in points:
            lines.append(f"<th>{p['name']}得分</th><th>{p['name']}原因</th><th>得分一致</th><th>原因一致</th>")
        lines.append("</tr></thead><tbody>")
        for rec in by_topic[topic_id][:30]:  # 每题最多展示 30 条
            lines.append(f"<tr><td>{rec['row_index']}</td>")
            for p in points:
                name = p["name"]
                v = rec.get(name, {})
                hs, hr = v.get("human_score"), v.get("human_reason") or ""
                ms, mr = v.get("model_score"), v.get("model_reason") or ""
                score_ok = "是" if _scores_equal(hs, ms) else "否"
                reason_ok = "是" if reason_match(str(hr), str(mr)) else "否"
                lines.append(f"<td>{ms if ms is not None else '-'}</td>")
                mr_esc = html.escape(str(mr)) if mr else ""
                reason_td = (f"<td class='reason' title='{mr_esc}'>{html.escape((mr[:40] + '…') if len(mr) > 40 else mr)}</td>" if mr else "<td class='reason'></td>")
                lines.append(reason_td)
                lines.append(f"<td class='{'ok' if score_ok == '是' else 'ng'}'>{score_ok}</td>")
                lines.append(f"<td class='{'ok' if reason_ok == '是' else 'ng'}'>{reason_ok}</td>")
            lines.append("</tr>")
        lines.append("</tbody></table>")
    lines.append("</body></html>")
    out_path.write_text("\n".join(lines), encoding="utf-8")
    print("已生成报告:", out_path)


def main():
    import argparse
    p = argparse.ArgumentParser(description="生成评测骨架或仅统计")
    p.add_argument("--limit", type=int, default=None, help="只处理前 N 行（默认全部）")
    p.add_argument("--stats-only", action="store_true", help="只从已有 model_outputs.json 计算统计，不重新生成")
    args = p.parse_args()

    df = pd.read_excel(SAMPLE_XLSX)
    rules = load_all_rules(MATH_RULES, PHYSICS_RULES)
    topic_to_std = build_topic_to_std_image(df)
    print("topic_id -> 标答图:", {k: str(v) for k, v in topic_to_std.items()})

    if args.stats_only:
        if not OUTPUT_JSON.exists():
            print("请先运行 python run_eval.py 生成 model_outputs.json")
            return
        outputs = json.loads(OUTPUT_JSON.read_text(encoding="utf-8"))
    else:
        outputs = load_or_run_model_outputs(df, topic_to_std, rules, run_gemini=False, limit_rows=args.limit)
        OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT_JSON.write_text(json.dumps(outputs, ensure_ascii=False, indent=2), encoding="utf-8")
        print("Wrote", OUTPUT_JSON, "(%d rows)" % len(outputs))

    apply_binary_correction(outputs, rules)
    if args.stats_only:
        OUTPUT_JSON.write_text(json.dumps(outputs, ensure_ascii=False, indent=2), encoding="utf-8")
        print("已对 model_outputs 应用二元修正并写回")

    stats = compute_stats_by_point(outputs, rules)
    OUTPUT_STATS.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Stats by 采分点:", json.dumps(stats, ensure_ascii=False, indent=2))

    export_updated_excel(df, outputs, rules)
    build_report_html(outputs, rules, stats)


if __name__ == "__main__":
    main()
