#!/usr/bin/env python3
"""从 sample_graded.csv 计算错别字逐字分类指标，输出 TXT + HTML。"""
from __future__ import annotations

import csv
import html
import json
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent
CSV_PATH = ROOT / "sample_graded.csv"

_POS_RE = re.compile(r"^(biezi|cuozi)_(\d+)$", re.I)
_ABC_RE = re.compile(r"^[abc?]+$", re.I)


def norm_abc(s: Any) -> Optional[str]:
    if s is None:
        return None
    t = re.sub(r"\s+", "", str(s).strip().lower())
    if not t or not _ABC_RE.match(t):
        return None
    return t


def gt_from_row(row: Dict[str, str]) -> Optional[str]:
    jg = norm_abc(row.get("judge_gt"))
    if jg:
        return jg
    gt_text = (row.get("正确答案") or "").replace(" ", "")
    n = len(gt_text)
    if not n:
        return None
    parts: List[str] = []
    for i in range(1, n + 1):
        b = (row.get(f"biezi_{i}") or "").strip()
        c = (row.get(f"cuozi_{i}") or "").strip()
        if b == "1" and c != "1":
            parts.append("b")
        elif c == "1" and b != "1":
            parts.append("c")
        elif b == "0" and c == "0":
            parts.append("a")
        else:
            return None
    return "".join(parts) if len(parts) == n else None


def parse_pred_cell(cell: str) -> Optional[str]:
    if not cell:
        return None
    s = str(cell).strip()
    m = re.search(r"judge(?:_gt)?\s*=\s*([abc]+)", s, re.I)
    if m:
        return norm_abc(m.group(1))
    j = norm_abc(s)
    if j:
        return j
    if "{" in s:
        try:
            blob = json.loads(s[s.find("{") : s.rfind("}") + 1])
            if isinstance(blob, dict) and blob.get("judge"):
                return norm_abc(blob["judge"])
        except json.JSONDecodeError:
            pass
        m2 = re.search(r'"judge"\s*:\s*"([abc]+)"', s, re.I)
        if m2:
            return norm_abc(m2.group(1))
    return None


def find_pred(row: Dict[str, str], cols: List[str]) -> Optional[str]:
    for key in ("judge",):
        v = parse_pred_cell(row.get(key) or "")
        if v:
            return v
    for c in cols:
        if "预测" in c or c.endswith("_预测"):
            v = parse_pred_cell(row.get(c) or "")
            if v:
                return v
    for c in cols:
        if "响应" in c and row.get(c):
            v = parse_pred_cell(row.get(c) or "")
            if v:
                return v
    return None


def align_chars(gt: str, pred: str) -> List[Tuple[str, str]]:
    p = (pred or "")[: len(gt)]
    p = p + "?" * max(0, len(gt) - len(p))
    return list(zip(gt, p))


def prf(tp: int, fp: int, fn: int) -> Dict[str, Any]:
    prec = tp / (tp + fp) if (tp + fp) else None
    rec = tp / (tp + fn) if (tp + fn) else None
    f1 = (
        2 * prec * rec / (prec + rec)
        if prec is not None and rec is not None and (prec + rec)
        else None
    )
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(prec, 4) if prec is not None else None,
        "recall": round(rec, 4) if rec is not None else None,
        "f1": round(f1, 4) if f1 is not None else None,
    }


def run_analysis() -> Tuple[Dict[str, Any], Dict[str, int], Optional[str]]:
    with CSV_PATH.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        cols = list(reader.fieldnames or [])
        rows = list(reader)

    pred_col = next((c for c in cols if "预测" in c), None)
    model = pred_col.replace("_预测", "") if pred_col else "模型"

    stats = {k: {"tp": 0, "fp": 0, "fn": 0} for k in "abc"}
    char_correct = char_total = 0
    row_strict_ok = row_strict_n = 0
    rows_eval = rows_skip = 0
    err_detect_tp = err_detect_fn = 0
    false_alarm = false_alarm_denom = 0
    type_confusion: Dict[str, int] = defaultdict(int)
    matrix: Dict[str, Dict[str, int]] = {g: {p: 0 for p in "abc"} for g in "abc"}

    for row in rows:
        gt = gt_from_row(row)
        pred = find_pred(row, cols)
        if not gt:
            rows_skip += 1
            continue
        if not pred:
            rows_skip += 1
            continue
        rows_eval += 1
        if gt == pred:
            row_strict_ok += 1
        row_strict_n += 1

        for g, p in align_chars(gt, pred):
            if g == p:
                char_correct += 1
            char_total += 1
            if g == "a":
                false_alarm_denom += 1
                if p != "a":
                    false_alarm += 1
            if g != "a":
                if p != "a":
                    err_detect_tp += 1
                else:
                    err_detect_fn += 1
            if g in "abc" and p in "abc":
                type_confusion[f"gt_{g}_pred_{p}"] += 1
                matrix[g][p] += 1
            for label in "abc":
                gold_pos = g == label
                pred_pos = p == label
                if gold_pos and pred_pos:
                    stats[label]["tp"] += 1
                elif gold_pos and not pred_pos:
                    stats[label]["fn"] += 1
                elif not gold_pos and pred_pos:
                    stats[label]["fp"] += 1

    names = {"a": "正确字", "b": "别字", "c": "错字"}
    report: Dict[str, Any] = {
        "source": CSV_PATH.name,
        "model": model,
        "pred_col": pred_col,
        "rows_total": len(rows),
        "rows_evaluated": rows_eval,
        "rows_skipped": rows_skip,
        "char_accuracy_pct": round(char_correct / char_total * 100, 2) if char_total else None,
        "char_units": f"{char_correct}/{char_total}",
        "row_strict_pct": round(row_strict_ok / row_strict_n * 100, 2) if row_strict_n else None,
        "row_strict": f"{row_strict_ok}/{row_strict_n}",
        "error_detection_recall_pct": round(
            err_detect_tp / (err_detect_tp + err_detect_fn) * 100, 2
        )
        if (err_detect_tp + err_detect_fn)
        else None,
        "error_detection": f"{err_detect_tp}/{err_detect_tp + err_detect_fn}",
        "false_alarm_pct": round(false_alarm / false_alarm_denom * 100, 2)
        if false_alarm_denom
        else None,
        "false_alarm": f"{false_alarm}/{false_alarm_denom}",
        "per_class": {},
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    for label in "abc":
        m = prf(stats[label]["tp"], stats[label]["fp"], stats[label]["fn"])
        m["support"] = stats[label]["tp"] + stats[label]["fn"]
        m["name"] = names[label]
        m["label"] = label
        report["per_class"][label] = m

    report["confusion_matrix"] = matrix
    report["confusion_mis"] = []
    for k, v in sorted(type_confusion.items(), key=lambda x: -x[1]):
        if not k.startswith("gt_") or "_pred_" not in k:
            continue
        g, p = k.replace("gt_", "").split("_pred_", 1)
        if g != p:
            report["confusion_mis"].append(
                {"gold": g, "pred": p, "count": v, "gold_name": names.get(g, g), "pred_name": names.get(p, p)}
            )

    return report, dict(type_confusion), pred_col


def _pct_bar(value: Optional[float], color: str) -> str:
    if value is None:
        return '<span class="na">—</span>'
    w = max(0, min(100, value * 100 if value <= 1 else value))
    return (
        f'<div class="bar-wrap"><div class="bar" style="width:{w:.1f}%;background:{color}"></div>'
        f'<span class="bar-val">{w:.1f}%</span></div>'
    )


def render_html(report: Dict[str, Any]) -> str:
    pc = report["per_class"]
    matrix = report.get("confusion_matrix") or {}
    labels = "abc"
    label_names = {"a": "正确(a)", "b": "别字(b)", "c": "错字(c)"}

    overview_cards = [
        ("逐字准确率", f"{report['char_accuracy_pct']}%", report["char_units"], "#2563eb"),
        ("整串全对率", f"{report['row_strict_pct']}%", report["row_strict"], "#7c3aed"),
        ("错误检出率", f"{report.get('error_detection_recall_pct')}%", report["error_detection"], "#d97706"),
        ("正确字误报率", f"{report.get('false_alarm_pct')}%", report["false_alarm"], "#dc2626"),
    ]
    cards_html = "".join(
        f'<div class="card"><div class="card-label">{html.escape(t)}</div>'
        f'<div class="card-value" style="color:{c}">{html.escape(v)}</div>'
        f'<div class="card-sub">{html.escape(s)}</div></div>'
        for t, v, s, c in overview_cards
    )

    class_rows = ""
    colors = {"a": "#16a34a", "b": "#ca8a04", "c": "#dc2626"}
    for lb in "abc":
        m = pc[lb]
        rec = m.get("recall")
        prec = m.get("precision")
        f1 = m.get("f1")
        class_rows += f"""<tr>
          <td><span class="tag tag-{lb}">{html.escape(m['name'])} ({lb})</span></td>
          <td>{m['support']}</td>
          <td>{_pct_bar(rec, colors[lb])}</td>
          <td>{_pct_bar(prec, colors[lb])}</td>
          <td>{_pct_bar(f1, colors[lb])}</td>
          <td>{m['tp']}</td>
          <td>{m['fp']}</td>
          <td>{m['fn']}</td>
        </tr>"""

    cm_rows = ""
    for g in labels:
        cells = "".join(
            f'<td class="cm-cell {"diag" if g == p else "off" if matrix[g][p] == 0 else "mis"}" '
            f'title="金标{label_names[g]}→预测{label_names[p]}">{matrix[g][p]}</td>'
            for p in labels
        )
        cm_rows += f"<tr><th>{label_names[g]}</th>{cells}</tr>"

    mis_rows = ""
    for item in report.get("confusion_mis", [])[:10]:
        mis_rows += (
            f"<tr><td>{html.escape(item['gold_name'])}</td>"
            f"<td>→</td><td>{html.escape(item['pred_name'])}</td>"
            f"<td><strong>{item['count']}</strong> 字次</td></tr>"
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>语文错别字评测报告 · {html.escape(report['model'])}</title>
  <style>
    :root {{
      --bg: #f8fafc; --card: #fff; --text: #0f172a; --muted: #64748b;
      --border: #e2e8f0; --accent: #2563eb;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
      background: var(--bg); color: var(--text); line-height: 1.5; }}
    .wrap {{ max-width: 1100px; margin: 0 auto; padding: 28px 20px 48px; }}
    h1 {{ font-size: 1.5rem; margin: 0 0 6px; }}
    .meta {{ color: var(--muted); font-size: 0.9rem; margin-bottom: 24px; }}
    .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 14px; margin-bottom: 28px; }}
    .card {{ background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 16px; }}
    .card-label {{ font-size: 0.8rem; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }}
    .card-value {{ font-size: 1.75rem; font-weight: 700; margin: 6px 0 2px; }}
    .card-sub {{ font-size: 0.85rem; color: var(--muted); }}
    section {{ background: var(--card); border: 1px solid var(--border); border-radius: 10px;
      padding: 20px; margin-bottom: 20px; }}
    h2 {{ font-size: 1.1rem; margin: 0 0 14px; padding-bottom: 8px; border-bottom: 1px solid var(--border); }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.9rem; }}
    th, td {{ padding: 10px 12px; text-align: left; border-bottom: 1px solid var(--border); }}
    th {{ color: var(--muted); font-weight: 600; font-size: 0.8rem; }}
    .tag {{ display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 0.85rem; font-weight: 600; }}
    .tag-a {{ background: #dcfce7; color: #166534; }}
    .tag-b {{ background: #fef9c3; color: #854d0e; }}
    .tag-c {{ background: #fee2e2; color: #991b1b; }}
    .bar-wrap {{ display: flex; align-items: center; gap: 8px; min-width: 140px; }}
    .bar {{ height: 8px; border-radius: 4px; min-width: 2px; flex: 1; max-width: 100px; }}
    .bar-val {{ font-size: 0.85rem; font-weight: 600; min-width: 44px; }}
    .na {{ color: var(--muted); }}
    .cm {{ table-layout: fixed; max-width: 360px; }}
    .cm th, .cm td {{ text-align: center; }}
    .cm-cell {{ font-weight: 600; }}
    .cm-cell.diag {{ background: #f0fdf4; }}
    .cm-cell.mis {{ background: #fef2f2; color: #b91c1c; }}
    .cm-cell.off {{ color: #cbd5e1; }}
    .insight {{ background: #eff6ff; border-left: 4px solid var(--accent); padding: 12px 14px;
      border-radius: 0 8px 8px 0; font-size: 0.92rem; margin-top: 12px; }}
    .insight ul {{ margin: 8px 0 0; padding-left: 1.2rem; }}
    .grid2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }}
    @media (max-width: 700px) {{ .grid2 {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>
  <div class="wrap">
    <h1>语文错别字 · 跑批评测报告</h1>
    <p class="meta">
      模型：{html.escape(report['model'])} · 数据：{html.escape(report['source'])} ·
      可评估 {report['rows_evaluated']}/{report['rows_total']} 行（跳过 {report['rows_skipped']}）·
      生成于 {html.escape(report['generated_at'])}
    </p>

    <div class="cards">{cards_html}</div>

    <section>
      <h2>分类指标（逐字 one-vs-rest）</h2>
      <table>
        <thead>
          <tr>
            <th>类型</th><th>金标字数</th><th>Recall</th><th>Precision</th><th>F1</th>
            <th>TP</th><th>FP</th><th>FN</th>
          </tr>
        </thead>
        <tbody>{class_rows}</tbody>
      </table>
      <div class="insight">
        <strong>解读</strong>
        <ul>
          <li><b>正确字 Recall</b>：该写的字有多少被标成 a（越高越好）。</li>
          <li><b>别字 / 错字 Recall</b>：人工标成 b/c 的字位，模型是否也标成 b/c。</li>
          <li>当前瓶颈：<b>错字 Recall 偏低</b>，多数错字被标成 a（见混淆表）。</li>
        </ul>
      </div>
    </section>

    <div class="grid2">
      <section>
        <h2>混淆矩阵（字次）</h2>
        <table class="cm">
          <thead><tr><th>金标 \\ 预测</th>
            <th>{label_names['a']}</th><th>{label_names['b']}</th><th>{label_names['c']}</th>
          </tr></thead>
          <tbody>{cm_rows}</tbody>
        </table>
      </section>
      <section>
        <h2>主要误判（金标≠预测）</h2>
        <table>
          <thead><tr><th>金标</th><th></th><th>预测</th><th>字次</th></tr></thead>
          <tbody>{mis_rows or '<tr><td colspan="4">无</td></tr>'}</tbody>
        </table>
      </section>
    </div>

    <section>
      <h2>指标说明</h2>
      <table>
        <tr><td>逐字准确率</td><td>所有字位预测与金标完全一致的比例</td></tr>
        <tr><td>整串全对率</td><td>整行 judge 与 judge_gt 完全相同的比例（自动化门槛）</td></tr>
        <tr><td>错误检出率</td><td>金标为 b 或 c 的字位中，预测也非 a 的比例</td></tr>
        <tr><td>正确字误报率</td><td>金标为 a 的字位中，被标成 b 或 c 的比例</td></tr>
      </table>
    </section>
  </div>
</body>
</html>"""


def write_txt(report: Dict[str, Any], type_confusion: Dict[str, int], pred_col: Optional[str]) -> None:
    lines = [
        f"数据源: {report['source']}",
        f"模型列: {pred_col or 'judge'}",
        f"可评估行: {report['rows_evaluated']} / {report['rows_total']}（跳过 {report['rows_skipped']}）",
        "",
        "=== 总览 ===",
        f"逐字准确率: {report['char_accuracy_pct']}% ({report['char_units']})",
        f"整串全对率: {report['row_strict_pct']}% ({report['row_strict']})",
        f"错误检出率: {report.get('error_detection_recall_pct')}% ({report['error_detection']})",
        f"正确字误报率: {report.get('false_alarm_pct')}% ({report['false_alarm']})",
        "",
        "=== 分类指标 ===",
    ]
    for label in "abc":
        m = report["per_class"][label]
        lines.append(
            f"{m['name']}({label}) support={m['support']} "
            f"Recall={m['recall']} Precision={m['precision']} F1={m['f1']}"
        )
    lines.append("")
    lines.append("=== 类型混淆 ===")
    for item in report.get("confusion_mis", [])[:12]:
        lines.append(f"  金标{item['gold']}→预测{item['pred']}: {item['count']} 字次")
    (ROOT / "sample_graded_评测报告.txt").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    report, _, pred_col = run_analysis()
    write_txt(report, {}, pred_col)
    html_path = ROOT / "sample_graded_评测报告.html"
    html_path.write_text(render_html(report), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "confusion_matrix"}, ensure_ascii=False, indent=2))
    print(f"\nwritten: {html_path}")
    print(f"written: {ROOT / 'sample_graded_评测报告.txt'}")


if __name__ == "__main__":
    main()
