"""
批改结果分析脚本
输入:  sample_graded.xlsx
输出:  控制台报告 + analysis_report.xlsx + analysis_charts.png
"""

import os, sys
sys.stdout.reconfigure(encoding="utf-8")

import pandas as pd
import matplotlib
matplotlib.use("Agg")          # 无 GUI 环境下保存图片
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
from matplotlib import rcParams

# 中文字体
rcParams["font.family"]      = "Microsoft YaHei"
rcParams["axes.unicode_minus"] = False

SCRIPT_DIR    = os.path.dirname(os.path.abspath(__file__))
INPUT_FILE    = os.path.join(SCRIPT_DIR, "sample_graded.xlsx")
OUTPUT_REPORT = os.path.join(SCRIPT_DIR, "analysis_report.xlsx")
OUTPUT_CHART  = os.path.join(SCRIPT_DIR, "analysis_charts.png")

# 列名
COL_AI_SCORE      = "ai_score"
COL_AI_CONFIDENCE = "ai_confidence"
COL_AI_REASON     = "ai_reason"
COL_QUESTION_TYPE = "批改类型"
COL_TEACHER_SCORE = "教师评分"
COL_MACHINE_SCORE = "机器评分"

SCORE_LABELS = {-1.0: "拒批(-1)", 0.0: "错误(0)", 0.5: "半对(0.5)", 1.0: "全对(1)"}
COLORS = {
    "全对(1)": "#4CAF50", "半对(0.5)": "#FFC107",
    "错误(0)": "#F44336",  "拒批(-1)": "#9E9E9E",
}

# ── 工具 ────────────────────────────────────────────────────────────

def agreement_rate(pred: pd.Series, truth: pd.Series):
    mask = pred.notna() & truth.notna()
    p, t = pred[mask].astype(float), truth[mask].astype(float)
    ok = (p.values == t.values).sum()
    n  = len(p)
    return ok, n, (ok / n * 100 if n else 0)


def confusion_matrix_df(pred: pd.Series, truth: pd.Series):
    mask = pred.notna() & truth.notna()
    p, t = pred[mask].astype(float), truth[mask].astype(float)
    labels = sorted(set(p.tolist() + t.tolist()))
    ct = pd.crosstab(p, t, rownames=["AI↓"], colnames=["教师→"])
    for lbl in labels:
        if lbl not in ct.index:   ct.loc[lbl] = 0
        if lbl not in ct.columns: ct[lbl]     = 0
    return ct.sort_index().sort_index(axis=1)


def sep(title=""):
    w = 58
    if title:
        print(f"\n{'═'*3} {title} {'═'*(w - len(title) - 5)}")
    else:
        print("─" * w)


# ── 加载 ────────────────────────────────────────────────────────────

def load_data():
    df = pd.read_excel(INPUT_FILE)

    df["题型"] = df[COL_QUESTION_TYPE].fillna("").apply(
        lambda x: "解答题" if "解" in str(x) else "填空题")

    for col in [COL_TEACHER_SCORE, COL_MACHINE_SCORE, COL_AI_CONFIDENCE]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    df["ai_num"] = pd.to_numeric(df[COL_AI_SCORE], errors="coerce")
    df["is_error"] = df["ai_num"].isna()

    valid  = df[~df["is_error"]].copy()
    errors = df[df["is_error"]].copy()

    sep("数据概览")
    print(f"  总行数       : {len(df)}")
    print(f"  AI有效批改   : {len(valid)}")
    print(f"  ERROR行      : {len(errors)}  ({len(errors)/len(df)*100:.1f}%)")
    print(f"  题型分布     : 解答题 {(df['题型']=='解答题').sum()}  /  填空题 {(df['题型']=='填空题').sum()}")
    return df, valid, errors


# ── 0. 现状基线 ──────────────────────────────────────────────────────

def section_baseline(df, valid):
    sep("现状基线  机器评分 vs 教师评分")
    if COL_MACHINE_SCORE not in df.columns or COL_TEACHER_SCORE not in df.columns:
        print("  缺少机器评分或教师评分列，跳过")
        return None, None, None, None

    # 全量基线（参考）
    ok_all, n_all, rate_all = agreement_rate(df[COL_MACHINE_SCORE], df[COL_TEACHER_SCORE])
    print(f"  全量({n_all}条)一致率 : {ok_all}/{n_all} = {rate_all:.1f}%  ← 含坏图行")

    # 与 AI 同口径：只在 AI 有效的 382 条上算机器基线
    ok, n, rate = agreement_rate(valid[COL_MACHINE_SCORE], valid[COL_TEACHER_SCORE])
    print(f"  同口径({n}条)一致率  : {ok}/{n} = {rate:.1f}%  ← 与 AI 相同样本，可直接对比")

    by_type = {}
    by_type_all = {}
    print()
    for qtype in ["解答题", "填空题"]:
        sub_all = df[df["题型"] == qtype]
        sub     = valid[valid["题型"] == qtype]
        ok_a, n_a, r_a = agreement_rate(sub_all[COL_MACHINE_SCORE], sub_all[COL_TEACHER_SCORE])
        ok_,  n_,  r_  = agreement_rate(sub[COL_MACHINE_SCORE],     sub[COL_TEACHER_SCORE])
        print(f"  {qtype}  全量: {ok_a}/{n_a}={r_a:.1f}%   同口径: {ok_}/{n_}={r_:.1f}%")
        by_type[qtype]     = r_
        by_type_all[qtype] = r_a

    print("\n  混淆矩阵（同口径，行=机器↓  列=教师→）:")
    cm = confusion_matrix_df(valid[COL_MACHINE_SCORE], valid[COL_TEACHER_SCORE])
    print(cm.to_string(na_rep="0"))
    return rate_all, rate, by_type_all, by_type


# ── 1. AI 整体 ───────────────────────────────────────────────────────

def section_ai_overall(valid):
    sep("AI批改整体  AI评分 vs 教师评分")
    ok, n, rate = agreement_rate(valid["ai_num"], valid[COL_TEACHER_SCORE])
    print(f"  整体一致率 : {ok}/{n} = {rate:.1f}%")

    by_type = {}
    for qtype in ["解答题", "填空题"]:
        sub = valid[valid["题型"] == qtype]
        ok_, n_, r_ = agreement_rate(sub["ai_num"], sub[COL_TEACHER_SCORE])
        dist = sub["ai_num"].value_counts().sort_index().to_dict()
        print(f"\n  {qtype} ({len(sub)}条):")
        print(f"    一致率  : {ok_}/{n_} = {r_:.1f}%")
        print(f"    分布    : {dist}")
        by_type[qtype] = r_

    dist_all = valid["ai_num"].value_counts().sort_index().to_dict()
    print(f"\n  AI整体分布 : {dist_all}")
    return rate, by_type


# ── 2. 混淆矩阵 ─────────────────────────────────────────────────────

def section_confusion(valid):
    sep("混淆矩阵  AI（行↓） vs 教师（列→）")
    cm = confusion_matrix_df(valid["ai_num"], valid[COL_TEACHER_SCORE])
    print()
    print(cm.to_string(na_rep="0"))
    print("\n  各档位精准率：")
    for score in sorted(cm.index):
        row_sum  = cm.loc[score].sum()
        correct  = cm.loc[score, score] if score in cm.columns else 0
        prec     = correct / row_sum * 100 if row_sum > 0 else 0
        print(f"    AI={score:<5}: {int(correct):>3}/{int(row_sum):>3} = {prec:.1f}%")
    return cm


# ── 3. 置信度（精细分段）────────────────────────────────────────────

CONF_BREAKS = [
    (96, 100, "极高 96-100"),   # >95
    (90, 96,  "高   90-95"),    # ≤95 高段
    (80, 90,  "高   80-89"),
    (70, 80,  "中高 70-79"),
    (60, 70,  "中   60-69"),
    (0,  60,  "低   0-59"),
]
# 另外单独统计 >95 / <=95 两个大段
CONF_BIG_BREAKS = [
    (96, 100, ">95"),
    (0,  96,  "≤95"),
]

def _conf_mask(conf, lo, hi):
    if hi == 100:
        return conf.notna() & (conf >= lo) & (conf <= hi)
    return conf.notna() & (conf >= lo) & (conf < hi)


def section_confidence(valid):
    sep("置信度精细分析  vs 教师评分一致率")
    if COL_AI_CONFIDENCE not in valid.columns:
        print("  缺少 ai_confidence，跳过")
        return None

    conf = valid[COL_AI_CONFIDENCE]

    # 大段对比（>95 / ≤95）
    print("  ── 大段对比 ──")
    for lo, hi, label in CONF_BIG_BREAKS:
        sub = valid[_conf_mask(conf, lo, hi)]
        if len(sub) == 0:
            continue
        ok, n, r = agreement_rate(sub["ai_num"], sub[COL_TEACHER_SCORE])
        reject_n = (sub["ai_num"] == -1.0).sum()
        print(f"  置信度 {label:>4}: {len(sub):>3}条  一致率 {ok:>3}/{n:>3} = {r:5.1f}%"
              f"  (拒批: {reject_n}条)")

    # 精细分段
    print("\n  ── 精细分段 ──")
    rows = []
    for lo, hi, label in CONF_BREAKS:
        sub = valid[_conf_mask(conf, lo, hi)]
        if len(sub) == 0:
            continue
        ok, n, r = agreement_rate(sub["ai_num"], sub[COL_TEACHER_SCORE])
        reject_n = (sub["ai_num"] == -1.0).sum()
        print(f"  {label}: {len(sub):>3}条  一致率 {ok:>3}/{n:>3} = {r:5.1f}%"
              f"  (拒批: {reject_n}条)")
        rows.append({"置信段": label, "lo": lo, "样本数": len(sub),
                     "一致数": ok, "一致率%": round(r, 1), "拒批数": int(reject_n)})

    print(f"\n  置信度均值: {conf.mean():.1f}  中位数: {conf.median():.1f}")
    return pd.DataFrame(rows)


# ── 4. ERROR 分析 ────────────────────────────────────────────────────

def section_errors(errors, total):
    sep("ERROR分析")
    n = len(errors)
    print(f"  ERROR总数  : {n} / {total} = {n/total*100:.1f}%")
    if n == 0:
        return
    reasons = errors.get(COL_AI_REASON, pd.Series()).fillna("").astype(str)
    cats = [
        ("图片格式不支持", reasons.str.contains("image format|format is not", case=False)),
        ("HTTP 400",       reasons.str.contains("HTTP 400")),
        ("HTTP 429/限流",  reasons.str.contains("429|flow control", case=False)),
        ("连接/超时",      reasons.str.contains("timeout|connect", case=False)),
    ]
    accounted = pd.Series([False] * n, index=errors.index)
    for label, mask in cats:
        cnt = mask.sum()
        if cnt > 0:
            print(f"    {label}: {cnt}条")
            accounted |= mask
    others = (~accounted).sum()
    if others > 0:
        print(f"    其他: {others}条")


# ── 可视化 ────────────────────────────────────────────────────────────

def make_charts(df, valid, errors, baseline_rate, baseline_by_type,
                ai_rate, ai_by_type, cm_ai, df_conf):

    fig = plt.figure(figsize=(18, 22))
    fig.suptitle("AI批改结果分析报告", fontsize=18, fontweight="bold", y=0.98)
    gs = gridspec.GridSpec(4, 3, figure=fig, hspace=0.55, wspace=0.38)

    score_palette = ["#9E9E9E", "#F44336", "#FFC107", "#4CAF50"]   # -1 0 0.5 1

    # ── 图1: 综合对比柱状图（机器 vs AI，整体+题型）────────────────
    ax1 = fig.add_subplot(gs[0, :2])
    categories = ["整体", "解答题", "填空题"]
    machine_rates = [
        baseline_rate or 0,
        (baseline_by_type or {}).get("解答题", 0),
        (baseline_by_type or {}).get("填空题", 0),
    ]
    ai_rates = [
        ai_rate,
        ai_by_type.get("解答题", 0),
        ai_by_type.get("填空题", 0),
    ]
    x = range(len(categories))
    w = 0.35
    bars_m = ax1.bar([i - w/2 for i in x], machine_rates, w,
                     label="现状机器评分", color="#78909C", zorder=3)
    bars_a = ax1.bar([i + w/2 for i in x], ai_rates, w,
                     label="AI批改", color="#1976D2", zorder=3)
    for bar in bars_m + bars_a:
        h = bar.get_height()
        ax1.text(bar.get_x() + bar.get_width()/2, h + 0.5,
                 f"{h:.1f}%", ha="center", va="bottom", fontsize=9)
    ax1.set_ylim(0, 105)
    ax1.set_xticks(list(x))
    ax1.set_xticklabels(categories)
    ax1.set_ylabel("与教师评分一致率 (%)")
    ax1.set_title("综合对比：机器评分 vs AI批改（档对档一致率）")
    ax1.legend()
    ax1.grid(axis="y", alpha=0.3, zorder=0)

    # ── 图2: AI分数分布饼图 ─────────────────────────────────────
    ax2 = fig.add_subplot(gs[0, 2])
    dist = valid["ai_num"].value_counts().sort_index()
    labels_pie = [SCORE_LABELS.get(k, str(k)) for k in dist.index]
    colors_pie = [COLORS.get(l, "#BDBDBD") for l in labels_pie]
    ax2.pie(dist.values, labels=labels_pie, colors=colors_pie,
            autopct="%1.1f%%", startangle=140, textprops={"fontsize": 9})
    ax2.set_title(f"AI分数分布（有效={len(valid)}条）")

    # ── 图3: 混淆矩阵热图 ──────────────────────────────────────
    ax3 = fig.add_subplot(gs[1, :2])
    if cm_ai is not None and len(cm_ai) > 0:
        import numpy as np
        cm_vals = cm_ai.values.astype(float)
        row_sums = cm_vals.sum(axis=1, keepdims=True)
        cm_pct = cm_vals / row_sums * 100
        im = ax3.imshow(cm_pct, cmap="Blues", aspect="auto", vmin=0, vmax=100)
        ax3.set_xticks(range(len(cm_ai.columns)))
        ax3.set_xticklabels([str(c) for c in cm_ai.columns])
        ax3.set_yticks(range(len(cm_ai.index)))
        ax3.set_yticklabels([str(i) for i in cm_ai.index])
        ax3.set_xlabel("教师评分")
        ax3.set_ylabel("AI评分")
        ax3.set_title("混淆矩阵（行百分比%，颜色越深=预测越集中）")
        for r in range(len(cm_ai.index)):
            for c in range(len(cm_ai.columns)):
                n_cell = int(cm_vals[r, c])
                pct    = cm_pct[r, c]
                txt    = f"{pct:.0f}%\n({n_cell})"
                color  = "white" if pct > 55 else "black"
                ax3.text(c, r, txt, ha="center", va="center",
                         fontsize=9, color=color)
        plt.colorbar(im, ax=ax3, fraction=0.03)

    # ── 图4: 置信度 vs 一致率折线图 ─────────────────────────────
    ax4 = fig.add_subplot(gs[1, 2])
    if df_conf is not None and len(df_conf) > 0:
        xpos = range(len(df_conf))
        ax4.bar(xpos, df_conf["一致率%"], color="#42A5F5", zorder=3)
        ax4.plot(xpos, df_conf["一致率%"], "o-", color="#0D47A1", zorder=4)
        for i, row in df_conf.iterrows():
            ax4.text(list(xpos)[list(df_conf.index).index(i)],
                     row["一致率%"] + 1, f"{row['一致率%']:.1f}%",
                     ha="center", fontsize=8)
        ax4.set_xticks(list(xpos))
        ax4.set_xticklabels(df_conf["置信段"].str.split().str[-1], fontsize=8, rotation=30)
        ax4.set_ylim(0, 105)
        ax4.set_ylabel("与教师一致率 (%)")
        ax4.set_title("置信度分段 vs 一致率（红线=95分界）")
        ax4.grid(axis="y", alpha=0.3, zorder=0)
        # 标注 >95 / ≤95 分界线（第0条为 96-100，第1条起为 ≤95）
        if len(df_conf) > 1:
            ax4.axvline(x=0.5, color="red", linestyle="--", linewidth=1.2,
                        label=">95 | ≤95 分界")
            ax4.legend(fontsize=8)
        # 叠加样本量
        ax4b = ax4.twinx()
        ax4b.bar(xpos, df_conf["样本数"], alpha=0.15, color="orange", zorder=2)
        ax4b.set_ylabel("样本数", color="orange", fontsize=9)

    # ── 图5: 解答题/填空题各档分布堆叠柱 ────────────────────────
    ax5 = fig.add_subplot(gs[2, :])
    qtypes = ["解答题", "填空题"]
    score_vals = [-1.0, 0.0, 0.5, 1.0]
    bot = [0, 0]
    for sv in score_vals:
        heights = []
        for qt in qtypes:
            sub = valid[valid["题型"] == qt]
            pct = (sub["ai_num"] == sv).sum() / len(sub) * 100 if len(sub) else 0
            heights.append(pct)
        label = SCORE_LABELS.get(sv, str(sv))
        color = COLORS.get(label, "#BDBDBD")
        ax5.bar(qtypes, heights, bottom=bot, label=label, color=color, zorder=3)
        for i, (h, b) in enumerate(zip(heights, bot)):
            if h > 2:
                ax5.text(i, b + h/2, f"{h:.1f}%", ha="center", va="center",
                         fontsize=9, color="white", fontweight="bold")
        bot = [b + h for b, h in zip(bot, heights)]
    ax5.set_ylim(0, 105)
    ax5.set_ylabel("占比 (%)")
    ax5.set_title("各题型 AI评分档位分布")
    ax5.legend(loc="upper right")
    ax5.grid(axis="y", alpha=0.3, zorder=0)

    # ── 图6: 置信度直方图 ────────────────────────────────────────
    ax6 = fig.add_subplot(gs[3, :2])
    conf_vals = valid[COL_AI_CONFIDENCE].dropna()
    ax6.hist(conf_vals, bins=20, range=(0, 100),
             color="#7E57C2", edgecolor="white", zorder=3)
    ax6.axvline(conf_vals.mean(), color="red", linestyle="--",
                label=f"均值 {conf_vals.mean():.1f}")
    ax6.axvline(conf_vals.median(), color="orange", linestyle="--",
                label=f"中位数 {conf_vals.median():.1f}")
    ax6.set_xlabel("置信度")
    ax6.set_ylabel("频次")
    ax6.set_title("置信度分布直方图")
    ax6.legend()
    ax6.grid(axis="y", alpha=0.3, zorder=0)

    # ── 图7: ERROR & 有效数量比 ──────────────────────────────────
    ax7 = fig.add_subplot(gs[3, 2])
    sizes  = [len(valid), len(errors)]
    clrs   = ["#1976D2", "#EF5350"]
    labels_pie2 = [f"有效 ({len(valid)})", f"ERROR ({len(errors)})"]
    ax7.pie(sizes, labels=labels_pie2, colors=clrs,
            autopct="%1.1f%%", startangle=90, textprops={"fontsize": 10})
    ax7.set_title("有效 / ERROR 比例")

    fig.savefig(OUTPUT_CHART, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"  已保存图表: {OUTPUT_CHART}")


# ── 主流程 ────────────────────────────────────────────────────────────

def main():
    if not os.path.exists(INPUT_FILE):
        print(f"未找到 {INPUT_FILE}，请先运行 grade_math.py")
        return

    df, valid, errors = load_data()

    baseline_rate_all, baseline_rate, baseline_by_type_all, baseline_by_type = section_baseline(df, valid)
    ai_rate, ai_by_type             = section_ai_overall(valid)
    cm_ai                           = section_confusion(valid)
    df_conf                         = section_confidence(valid)
    section_errors(errors, len(df))

    # 综合对比（同口径：均在 AI 有效的行上比较）
    sep("综合对比（同口径，仅含 AI 成功批改的行）")
    if baseline_rate is not None:
        print(f"  机器评分 vs 教师  : {baseline_rate:.1f}%  ({len(valid)}条)")
    print(f"  AI评分   vs 教师  : {ai_rate:.1f}%  ({len(valid)}条)")
    if baseline_rate is not None:
        delta = ai_rate - baseline_rate
        arrow = "↑" if delta >= 0 else "↓"
        print(f"  提升幅度          : {arrow}{abs(delta):.1f} pp")
    if baseline_rate_all is not None:
        print(f"\n  [参考] 机器评分全量({len(df)}条): {baseline_rate_all:.1f}%  含坏图行，仅作参考")

    # 可视化（图1 用同口径基线）
    sep("生成图表")
    make_charts(df, valid, errors, baseline_rate, baseline_by_type,
                ai_rate, ai_by_type, cm_ai, df_conf)

    # 导出 Excel
    sep("导出报告")
    with pd.ExcelWriter(OUTPUT_REPORT, engine="openpyxl") as writer:
        valid.to_excel(writer,  sheet_name="有效数据",          index=False)
        errors.to_excel(writer, sheet_name="ERROR数据",         index=False)
        if df_conf is not None and len(df_conf):
            df_conf.drop(columns=["lo"], errors="ignore").to_excel(
                writer, sheet_name="置信度分析", index=False)
        if cm_ai is not None:
            cm_ai.to_excel(writer, sheet_name="混淆矩阵(AI vs 教师)")
        if COL_MACHINE_SCORE in df.columns and COL_TEACHER_SCORE in df.columns:
            cm_m = confusion_matrix_df(valid[COL_MACHINE_SCORE], valid[COL_TEACHER_SCORE])
            cm_m.to_excel(writer, sheet_name="混淆矩阵(机器 vs 教师)")
    print(f"  已导出: {OUTPUT_REPORT}")


if __name__ == "__main__":
    main()
