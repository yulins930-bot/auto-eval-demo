#!/usr/bin/env python3
"""多模型错别字评测：单模指标 + 交集投票 + 可达上限。"""
from __future__ import annotations

import csv
import html
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from analyze_graded import (
    align_chars,
    gt_from_row,
    parse_pred_cell,
    prf,
)

ROOT = Path(__file__).resolve().parent
CSV_PATH = ROOT / "sample_错别字多模.csv"


def discover_models(columns: List[str]) -> List[str]:
    return [c[: -len("_预测")] for c in columns if c.endswith("_预测")]


def model_pred(row: Dict[str, str], model: str, cols: List[str]) -> Optional[str]:
    fail = (row.get(f"{model}_失败原因") or "").strip()
    if fail:
        return None
    for key in (f"{model}_预测", f"{model}_响应"):
        v = parse_pred_cell(row.get(key) or "")
        if v:
            return v
    return None


def eval_pred(gt: str, pred: str) -> Dict[str, Any]:
    stats = {k: {"tp": 0, "fp": 0, "fn": 0} for k in "abc"}
    char_ok = char_n = 0
    strict = gt == pred
    for g, p in align_chars(gt, pred):
        char_n += 1
        if g == p:
            char_ok += 1
        for lb in "abc":
            gold = g == lb
            got = p == lb
            if gold and got:
                stats[lb]["tp"] += 1
            elif gold and not got:
                stats[lb]["fn"] += 1
            elif not gold and got:
                stats[lb]["fp"] += 1
    per_class = {}
    for lb in "abc":
        m = prf(stats[lb]["tp"], stats[lb]["fp"], stats[lb]["fn"])
        m["support"] = stats[lb]["tp"] + stats[lb]["fn"]
        per_class[lb] = m
    return {
        "char_ok": char_ok,
        "char_n": char_n,
        "strict_ok": 1 if strict else 0,
        "rows": 1,
        "per_class": per_class,
    }


def merge_eval(acc: Dict[str, Any], one: Dict[str, Any]) -> None:
    acc["char_ok"] += one["char_ok"]
    acc["char_n"] += one["char_n"]
    acc["strict_ok"] += one["strict_ok"]
    acc["rows"] += 1
    for lb in "abc":
        for k in ("tp", "fp", "fn"):
            acc["per_class"][lb][k] += one["per_class"][lb][k]


def finalize_eval(acc: Dict[str, Any]) -> Dict[str, Any]:
    for lb in "abc":
        s = acc["per_class"][lb]
        m = prf(s["tp"], s["fp"], s["fn"])
        acc["per_class"][lb] = {**s, **m, "support": s["tp"] + s["fn"]}
    n = acc["rows"]
    cn = acc["char_n"]
    return {
        **acc,
        "char_acc_pct": round(acc["char_ok"] / cn * 100, 2) if cn else None,
        "char_units": f"{acc['char_ok']}/{cn}",
        "strict_pct": round(acc["strict_ok"] / n * 100, 2) if n else None,
        "strict": f"{acc['strict_ok']}/{n}",
    }


def majority_judge(preds: List[str], gt_len: int) -> str:
    out: List[str] = []
    for i in range(gt_len):
        votes = Counter(
            (p[i] if i < len(p) else "?") for p in preds if p and i < len(p)
        )
        if not votes:
            out.append("?")
            continue
        # 去掉 ? 再投票
        votes.pop("?", None)
        if not votes:
            out.append("?")
        else:
            out.append(votes.most_common(1)[0][0])
    return "".join(out)


def oracle_judge(preds: List[str], gt: str) -> str:
    """可达上限：每位若任一模型判对则视为 a（按金标类别）。"""
    out: List[str] = []
    for i, g in enumerate(gt):
        ok = False
        for p in preds:
            if i < len(p) and p[i] == g:
                ok = True
                break
        out.append(g if ok else "?")  # 用于 strict 比对应直接比 char
    return "".join(out)


def run() -> Dict[str, Any]:
    with CSV_PATH.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        cols = list(reader.fieldnames or [])
        rows = list(reader)

    models = discover_models(cols)
    names = {"a": "正确字", "b": "别字", "c": "错字"}

    per_model: Dict[str, Dict[str, Any]] = {
        m: {"char_ok": 0, "char_n": 0, "strict_ok": 0, "rows": 0,
            "per_class": {lb: {"tp": 0, "fp": 0, "fn": 0} for lb in "abc"},
            "fail_rows": 0}
        for m in models
    }

    vote_acc = {
        "char_ok": 0, "char_n": 0, "strict_ok": 0, "rows": 0,
        "per_class": {lb: {"tp": 0, "fp": 0, "fn": 0} for lb in "abc"},
    }
    oracle_char_ok = oracle_char_n = 0
    oracle_strict_ok = oracle_rows = 0
    intersect_rows = 0
    any2_vote_rows = 0
    any2_acc = {
        "char_ok": 0, "char_n": 0, "strict_ok": 0, "rows": 0,
        "per_class": {lb: {"tp": 0, "fp": 0, "fn": 0} for lb in "abc"},
    }

    for row in rows:
        gt = gt_from_row(row)
        if not gt:
            continue

        preds_map: Dict[str, str] = {}
        for m in models:
            p = model_pred(row, m, cols)
            if p:
                preds_map[m] = p
                ev = eval_pred(gt, p)
                merge_eval(per_model[m], ev)
            else:
                per_model[m]["fail_rows"] += 1

        # 交集：三模均成功
        if len(preds_map) == len(models):
            intersect_rows += 1
            voted = majority_judge(list(preds_map.values()), len(gt))
            merge_eval(vote_acc, eval_pred(gt, voted))

        # ≥2 模成功时的投票（参考）
        if len(preds_map) >= 2:
            any2_vote_rows += 1
            voted2 = majority_judge(list(preds_map.values()), len(gt))
            merge_eval(any2_acc, eval_pred(gt, voted2))

        # Oracle：有位任一模型判对即算对
        if preds_map:
            oracle_rows += 1
            char_n = len(gt)
            oracle_char_n += char_n
            ok_chars = 0
            strict = True
            for i, g in enumerate(gt):
                any_match = any(
                    i < len(p) and p[i] == g for p in preds_map.values()
                )
                if any_match:
                    ok_chars += 1
                else:
                    strict = False
            oracle_char_ok += ok_chars
            if strict:
                oracle_strict_ok += 1

    model_results = []
    for m in models:
        fin = finalize_eval(per_model[m])
        fin["model"] = m
        fin["success_rows"] = fin["rows"]
        fin["fail_rows"] = per_model[m]["fail_rows"]
        model_results.append(fin)

    model_results.sort(
        key=lambda x: (x.get("char_acc_pct") or 0), reverse=True
    )

    vote_fin = finalize_eval(vote_acc)
    any2_fin = finalize_eval(any2_acc)

    return {
        "source": CSV_PATH.name,
        "models": models,
        "rows_total": len(rows),
        "intersect_rows": intersect_rows,
        "any2_rows": any2_vote_rows,
        "model_results": model_results,
        "vote_intersect": vote_fin,
        "vote_any2": any2_fin,
        "oracle": {
            "rows": oracle_rows,
            "char_acc_pct": round(oracle_char_ok / oracle_char_n * 100, 2)
            if oracle_char_n
            else None,
            "char_units": f"{oracle_char_ok}/{oracle_char_n}",
            "strict_pct": round(oracle_strict_ok / oracle_rows * 100, 2)
            if oracle_rows
            else None,
            "strict": f"{oracle_strict_ok}/{oracle_rows}",
        },
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "names": names,
    }


def render_html(rep: Dict[str, Any]) -> str:
    def row_model(m: Dict[str, Any]) -> str:
        pc = m["per_class"]
        return f"""<tr>
          <td><strong>{html.escape(m['model'])}</strong></td>
          <td>{m['success_rows']}</td>
          <td>{m.get('fail_rows',0)}</td>
          <td>{m.get('char_acc_pct')}%</td>
          <td>{m.get('char_units','')}</td>
          <td>{m.get('strict_pct')}%</td>
          <td>{pc['a'].get('recall')}</td>
          <td>{pc['b'].get('recall')}</td>
          <td>{pc['c'].get('recall')}</td>
        </tr>"""

    mr = "".join(row_model(m) for m in rep["model_results"])
    v = rep["vote_intersect"]
    o = rep["oracle"]
    best = rep["model_results"][0] if rep["model_results"] else {}

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head>
<meta charset="utf-8"/><title>多模型错别字评测</title>
<style>
body{{font-family:"PingFang SC","Microsoft YaHei",sans-serif;background:#f1f5f9;margin:0;padding:24px;color:#0f172a}}
.wrap{{max-width:1080px;margin:0 auto}}
h1{{margin:0 0 8px;font-size:1.45rem}}
.meta{{color:#64748b;font-size:.9rem;margin-bottom:20px}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-bottom:20px}}
.card{{background:#fff;border-radius:10px;padding:16px;border:1px solid #e2e8f0}}
.card b{{display:block;font-size:1.5rem;margin:6px 0}}
.card span{{font-size:.85rem;color:#64748b}}
section{{background:#fff;border-radius:10px;padding:18px;margin-bottom:16px;border:1px solid #e2e8f0}}
h2{{margin:0 0 12px;font-size:1.05rem;border-bottom:1px solid #e2e8f0;padding-bottom:8px}}
table{{width:100%;border-collapse:collapse;font-size:.88rem}}
th,td{{padding:8px 10px;border-bottom:1px solid #f1f5f9;text-align:left}}
th{{color:#64748b;font-weight:600}}
.hl{{background:#eff6ff;border-left:4px solid #2563eb;padding:12px;border-radius:0 8px 8px 0}}
.best{{color:#16a34a;font-weight:700}}
</style></head><body><div class="wrap">
<h1>多模型错别字评测对比</h1>
<p class="meta">{html.escape(rep['source'])} · {rep['generated_at']} ·
共集投票=三模型均成功行（{rep['intersect_rows']} 行）</p>

<div class="cards">
  <div class="card">最佳单模<span>{html.escape(best.get('model','—'))}</span>
    <b>{best.get('char_acc_pct','—')}%</b><span>逐字 {best.get('char_units','')}</span></div>
  <div class="card">交集多数投票<span>共 {rep['intersect_rows']} 行</span>
    <b>{v.get('char_acc_pct','—')}%</b><span>逐字 {v.get('char_units','')} · 整串 {v.get('strict_pct')}%</span></div>
  <div class="card">可达上限 Oracle<span>有位任一模判对即算对</span>
    <b>{o.get('char_acc_pct','—')}%</b><span>逐字 {o.get('char_units','')} · 整串 {o.get('strict_pct')}%</span></div>
  <div class="card">≥2模投票<span>{rep['any2_rows']} 行</span>
    <b>{rep['vote_any2'].get('char_acc_pct','—')}%</b><span>参考：非严格共集</span></div>
</div>

<section><h2>各模型（仅统计该模成功行，失败不计）</h2>
<table><thead><tr>
<th>模型</th><th>成功行</th><th>失败行</th><th>逐字准确率</th><th>字次</th><th>整串全对</th>
<th>正确字Recall</th><th>别字Recall</th><th>错字Recall</th>
</tr></thead><tbody>{mr}</tbody></table></section>

<section><h2>交集多数投票（共集）</h2>
<div class="hl">
<p>仅在 <strong>{rep['intersect_rows']}</strong> 行上，{', '.join(html.escape(m) for m in rep['models'])} 均跑通时，
按字位多数票（a/b/c）合成 judge 再与 judge_gt 比。</p>
<ul>
<li>逐字准确率：<strong>{v.get('char_acc_pct')}%</strong>（{v.get('char_units')}）</li>
<li>整串全对率：<strong>{v.get('strict_pct')}%</strong>（{v.get('strict')}）</li>
<li>别字 Recall {v['per_class']['b'].get('recall')} · 错字 Recall {v['per_class']['c'].get('recall')} · 正确字 Recall {v['per_class']['a'].get('recall')}</li>
</ul></div></section>

<section><h2>可达最好（Oracle 上界）</h2>
<p>每位：只要<strong>任一</strong>成功模型在该字位与金标一致，即计为对。行数 {o.get('rows')}（至少一模成功）。</p>
<ul>
<li>逐字：<strong class="best">{o.get('char_acc_pct')}%</strong>（{o.get('char_units')}）</li>
<li>整串全对：<strong>{o.get('strict_pct')}%</strong>（{o.get('strict')}）</li>
</ul></section>
</div></body></html>"""


def main() -> None:
    rep = run()
    txt = ROOT / "sample_错别字多模_评测报告.txt"
    lines = [f"数据: {rep['source']}", f"交集行: {rep['intersect_rows']}", ""]
    for m in rep["model_results"]:
        lines.append(
            f"{m['model']}: 成功{m['success_rows']} 失败{m['fail_rows']} "
            f"逐字{m['char_acc_pct']}% 整串{m['strict_pct']}% "
            f"b召回{m['per_class']['b']['recall']} c召回{m['per_class']['c']['recall']}"
        )
    v = rep["vote_intersect"]
    lines += [
        "",
        f"共集投票: 逐字{v['char_acc_pct']}% 整串{v['strict_pct']}%",
        f"Oracle: 逐字{rep['oracle']['char_acc_pct']}% 整串{rep['oracle']['strict_pct']}%",
    ]
    txt.write_text("\n".join(lines), encoding="utf-8")
    html_path = ROOT / "sample_错别字多模_评测报告.html"
    html_path.write_text(render_html(rep), encoding="utf-8")
    print("\n".join(lines))
    print(f"\n→ {html_path}")


if __name__ == "__main__":
    main()
