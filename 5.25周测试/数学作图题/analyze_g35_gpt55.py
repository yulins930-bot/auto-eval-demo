# -*- coding: utf-8 -*-
"""Gemini 3.5 Flash / GPT 5.5 双模型：按采分点与人工标注的一致率（科学指标）。"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

ROOT = Path(__file__).resolve().parent
PARENT = ROOT.parent.parent / "数学作图题"
sys.path.insert(0, str(PARENT))

from rules_parser import parse_rules_file  # noqa: E402
from run_eval import _scores_equal, reason_match  # noqa: E402

CSV_PATH = ROOT / "sample_作图题_g3.5flash+GPT5.5.csv"
MATH_RULES = PARENT / "数学评分规则.txt"
OUT_JSON = ROOT / "stats_g35_gpt55.json"

MODELS = [
    {
        "key": "Gemini_3_5_Flash",
        "label": "Gemini 3.5 Flash",
        "pred": "Gemini_3_5_Flash_预测",
        "resp": "Gemini_3_5_Flash_响应",
        "fail": "Gemini_3_5_Flash_失败原因",
    },
    {
        "key": "GPT_5_5",
        "label": "GPT 5.5",
        "pred": "GPT_5_5_预测",
        "resp": "GPT_5_5_响应",
        "fail": "GPT_5_5_失败原因",
    },
]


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


def cohen_kappa(y_true: List[float], y_pred: List[float]) -> Optional[float]:
    """加权无关的 Cohen κ（名义一致，按得分档位）。"""
    if not y_true or len(y_true) != len(y_pred):
        return None
    labels = sorted(set(y_true) | set(y_pred))
    n = len(y_true)
    # 观察一致率
    po = sum(1 for a, b in zip(y_true, y_pred) if a == b) / n
    # 期望一致率（边际乘积）
    pe = 0.0
    for lab in labels:
        p_h = sum(1 for x in y_true if x == lab) / n
        p_m = sum(1 for x in y_pred if x == lab) / n
        pe += p_h * p_m
    if abs(1 - pe) < 1e-9:
        return 1.0 if po == 1.0 else None
    return (po - pe) / (1 - pe)


def macro_f1(y_true: List[float], y_pred: List[float]) -> Optional[float]:
    labels = sorted(set(y_true) | set(y_pred))
    f1s = []
    for lab in labels:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == lab and p == lab)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != lab and p == lab)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == lab and p != lab)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
        f1s.append(f1)
    return sum(f1s) / len(f1s) if f1s else None


def extract_model_scores(
    row: pd.Series,
    topic_rules: Dict,
    pred_col: str,
    resp_col: str,
    fail_col: str,
) -> Tuple[Dict[str, Optional[float]], bool]:
    fail_reason = _clean_str(row.get(fail_col))
    pred_text = row.get(pred_col)
    parsed_json = parse_response_json(str(row.get(resp_col, "") or ""))
    pred_scores = parse_prediction_text(str(pred_text) if pd.notna(pred_text) else "")
    if not pred_scores and parsed_json:
        for p in topic_rules["points"]:
            name = p["name"]
            num = name.replace("采分点", "")
            if name in parsed_json:
                pred_scores[name] = _to_num(parsed_json[name])
            elif f"采分点{num}" in parsed_json:
                val = parsed_json[f"采分点{num}"]
                if isinstance(val, dict):
                    pred_scores[name] = _to_num(val.get("score"))
                else:
                    pred_scores[name] = _to_num(val)
    parse_failed = bool(fail_reason) or not pred_scores
    return pred_scores, parse_failed


def load_df(path: Path, math_topics: set) -> pd.DataFrame:
    df = pd.read_csv(path, encoding="utf-8-sig")
    df = df[df["topic_id"].isin(math_topics)].copy()
    dedup_key = df["topic_id"].astype(str) + "|" + df["学生作答原图"].astype(str)
    df = df.loc[~dedup_key.duplicated(keep="first")].copy()
    df.reset_index(drop=True, inplace=True)
    return df


def eval_model(
    df: pd.DataFrame,
    rules: Dict[str, Dict],
    model_cfg: Dict[str, str],
) -> Dict[str, Any]:
    pred_col, resp_col, fail_col = model_cfg["pred"], model_cfg["resp"], model_cfg["fail"]

    # 按采分点聚合 (human, model)
    by_point: Dict[str, List[Tuple[float, float, str, str]]] = defaultdict(list)
    by_topic_point: Dict[str, Dict[str, List[Tuple[float, float]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    sample_all_match = 0
    sample_valid = 0
    parse_fail_rows = 0

    for _, row in df.iterrows():
        topic_id = row["topic_id"]
        topic_rules = rules.get(topic_id)
        if not topic_rules:
            continue

        pred_scores, parse_failed = extract_model_scores(
            row, topic_rules, pred_col, resp_col, fail_col
        )
        if parse_failed:
            parse_fail_rows += 1

        point_results = []
        for p in topic_rules["points"]:
            name = p["name"]
            num = name.replace("采分点", "")
            human_s = _to_num(row.get(name))
            if human_s is None:
                continue
            human_r = _clean_str(row.get(f"原因{num}")) or ""
            model_s = pred_scores.get(name)
            model_r = ""
            parsed_json = parse_response_json(str(row.get(resp_col, "") or ""))
            if parsed_json:
                if f"原因{num}" in parsed_json:
                    model_r = _clean_str(parsed_json.get(f"原因{num}")) or ""
                elif isinstance(parsed_json.get(name), dict):
                    model_r = _clean_str(parsed_json[name].get("reason")) or ""
                elif isinstance(parsed_json.get(f"采分点{num}"), dict):
                    model_r = _clean_str(parsed_json[f"采分点{num}"].get("reason")) or ""

            if model_s is None:
                continue
            by_point[name].append((human_s, model_s, human_r, model_r))
            by_topic_point[topic_id][name].append((human_s, model_s))
            score_ok = _scores_equal(human_s, model_s)
            reason_ok = reason_match(human_r, model_r)
            point_results.append((score_ok, reason_ok))

        if point_results:
            sample_valid += 1
            if all(x[0] for x in point_results):
                sample_all_match += 1

    point_stats = {}
    for pname, pairs in sorted(by_point.items()):
        y_true = [h for h, m, _, _ in pairs]
        y_pred = [m for h, m, _, _ in pairs]
        n = len(pairs)
        score_agree = sum(1 for h, m, _, _ in pairs if _scores_equal(h, m))
        reason_agree = sum(1 for _, _, hr, mr in pairs if reason_match(hr, mr))
        abs_err = [abs(h - m) for h, m in zip(y_true, y_pred)]
        point_stats[pname] = {
            "n": n,
            "accuracy": round(score_agree / n, 4) if n else 0,
            "cohen_kappa": round(cohen_kappa(y_true, y_pred), 4)
            if cohen_kappa(y_true, y_pred) is not None
            else None,
            "macro_f1": round(macro_f1(y_true, y_pred), 4)
            if macro_f1(y_true, y_pred) is not None
            else None,
            "mae": round(sum(abs_err) / len(abs_err), 4) if abs_err else 0,
            "score_agree": score_agree,
            "reason_agree_rate": round(reason_agree / n, 4) if n else 0,
            "reason_agree": reason_agree,
        }

    topic_stats = {}
    for tid, pmap in sorted(by_topic_point.items()):
        topic_stats[tid] = {}
        for pname, pairs in sorted(pmap.items()):
            y_true = [h for h, m in pairs]
            y_pred = [m for h, m in pairs]
            n = len(pairs)
            sa = sum(1 for h, m in pairs if _scores_equal(h, m))
            topic_stats[tid][pname] = {
                "n": n,
                "accuracy": round(sa / n, 4) if n else 0,
                "cohen_kappa": round(cohen_kappa(y_true, y_pred), 4)
                if cohen_kappa(y_true, y_pred) is not None
                else None,
            }

    # 全局 micro：所有采分点实例合并
    all_pairs = [(h, m) for pairs in by_point.values() for h, m, _, _ in pairs]
    micro_n = len(all_pairs)
    micro_acc = (
        sum(1 for h, m in all_pairs if _scores_equal(h, m)) / micro_n if micro_n else 0
    )
    y_all_t = [h for h, m in all_pairs]
    y_all_p = [m for h, m in all_pairs]

    return {
        "model": model_cfg["label"],
        "samples_dedup": len(df),
        "topics": len(set(df["topic_id"])),
        "parse_fail_rows": parse_fail_rows,
        "scored_instances": micro_n,
        "micro_accuracy": round(micro_acc, 4),
        "micro_cohen_kappa": round(cohen_kappa(y_all_t, y_all_p), 4)
        if cohen_kappa(y_all_t, y_all_p) is not None
        else None,
        "micro_macro_f1": round(macro_f1(y_all_t, y_all_p), 4)
        if macro_f1(y_all_t, y_all_p) is not None
        else None,
        "exact_sample_match_rate": round(sample_all_match / sample_valid, 4)
        if sample_valid
        else 0,
        "exact_sample_match": sample_all_match,
        "exact_sample_valid": sample_valid,
        "by_point": point_stats,
        "by_topic": topic_stats,
    }


def print_report(result: Dict[str, Any]) -> None:
    print(f"\n{'=' * 60}")
    print(f"模型: {result['model']}")
    print(f"样本(去重): {result['samples_dedup']} 条 | 题目: {result['topics']} 道")
    print(f"解析失败行: {result['parse_fail_rows']} | 有效采分点实例: {result['scored_instances']}")
    print("--- 全局 (micro, 所有采分点合并) ---")
    print(f"  Accuracy (得分一致率): {result['micro_accuracy'] * 100:.2f}%")
    k = result["micro_cohen_kappa"]
    print(f"  Cohen's κ (偶然校正一致): {k * 100:.2f}%" if k is not None else "  Cohen's κ: N/A")
    f1 = result["micro_macro_f1"]
    print(f"  Macro-F1 (多档得分): {f1 * 100:.2f}%" if f1 is not None else "  Macro-F1: N/A")
    es = result["exact_sample_match_rate"]
    print(
        f"  样本级完全匹配率: {es * 100:.2f}% "
        f"({result['exact_sample_match']}/{result['exact_sample_valid']})"
    )
    print("--- 按采分点 ---")
    for pname, s in sorted(result["by_point"].items()):
        kappa = s["cohen_kappa"]
        k_str = f"{kappa * 100:.1f}%" if kappa is not None else "N/A"
        print(
            f"  {pname}: n={s['n']} | Acc={s['accuracy'] * 100:.1f}% | "
            f"κ={k_str} | Macro-F1={s['macro_f1'] * 100:.1f}% | MAE={s['mae']} | "
            f"原因一致={s['reason_agree_rate'] * 100:.1f}% ({s['reason_agree']}/{s['n']})"
        )
    print("--- 分题 (仅 Accuracy) ---")
    for tid, pmap in result["by_topic"].items():
        parts = [f"{pn}={ps['accuracy'] * 100:.0f}%(n={ps['n']})" for pn, ps in sorted(pmap.items())]
        short_tid = tid[:20] + "…" if len(tid) > 20 else tid
        print(f"  {short_tid}: " + ", ".join(parts))


def main() -> None:
    if not CSV_PATH.exists():
        raise SystemExit(f"找不到: {CSV_PATH}")
    rules = parse_rules_file(MATH_RULES)
    math_topics = set(rules.keys())
    df = load_df(CSV_PATH, math_topics)

    all_results = {}
    for cfg in MODELS:
        res = eval_model(df, rules, cfg)
        all_results[cfg["key"]] = res
        print_report(res)

    OUT_JSON.write_text(json.dumps(all_results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n已写入: {OUT_JSON}")
    print("GPT5.5 HTML: python report_gpt55.py  → 评测报告_GPT5.5.html")


if __name__ == "__main__":
    main()
