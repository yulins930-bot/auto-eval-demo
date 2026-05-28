"""
从 sample.xlsx 按老师评分同比例抽取 500 条样本（英语）
输出: 3.6英语高优抛出_500样本.xlsx

评分标签说明:
  0.0  -> 错误
  0.5  -> 半对
  1.0  -> 全对
  -1.0 -> 拒批（极端不确定，拒绝批改）
"""

import openpyxl
from openpyxl import Workbook
from collections import defaultdict
import random
import os

# ── 配置 ──────────────────────────────────────────────
SEED        = 42       # 随机种子，保证可复现
SAMPLE_SIZE = 500      # 目标样本总量
MIN_REJECT  = 1        # 拒批(-1.0)最少保留条数

SCRIPT_DIR  = os.path.dirname(os.path.abspath(__file__))
INPUT_FILE  = os.path.join(SCRIPT_DIR, "sample.xlsx")
OUTPUT_FILE = os.path.join(SCRIPT_DIR, "3.6英语高优抛出_500样本.xlsx")

# 老师评分列：优先按列名「教师评分」查找，否则用第26列 (index=25)
TEACHER_SCORE_COL_NAME = "教师评分"
TEACHER_SCORE_COL_FALLBACK = 25
# ─────────────────────────────────────────────────────

def main():
    random.seed(SEED)

    print(f"读取: {INPUT_FILE}")
    wb = openpyxl.load_workbook(INPUT_FILE)
    ws = wb.active
    headers = [cell.value for cell in ws[1]]

    # 确定老师评分列
    teacher_col = TEACHER_SCORE_COL_FALLBACK
    for i, h in enumerate(headers):
        if h and str(h).strip() == TEACHER_SCORE_COL_NAME:
            teacher_col = i
            break
    print(f"老师评分列: 第{teacher_col + 1}列 (index={teacher_col})")

    # 按老师评分分组
    groups = defaultdict(list)
    for row in ws.iter_rows(min_row=2, values_only=True):
        score = str(row[teacher_col])
        groups[score].append(row)

    total = sum(len(v) for v in groups.values())
    print(f"\n原始数据共 {total} 条，分布如下:")
    for k in ["0.0", "1.0", "0.5", "-1.0"]:
        n = len(groups.get(k, []))
        print(f"  {k:>4} 分: {n:>6} 条  ({n/total*100:.2f}%)")

    # 计算各分档采样数
    # -1.0 强制至少 MIN_REJECT 条
    reject_n   = min(MIN_REJECT, len(groups.get("-1.0", [])))
    rest_budget = SAMPLE_SIZE - reject_n
    rest_total  = total - len(groups.get("-1.0", []))

    targets = {"-1.0": reject_n}
    for k in ["0.0", "1.0", "0.5"]:
        targets[k] = round(len(groups.get(k, [])) / rest_total * rest_budget)

    # 微调确保总和精确等于 SAMPLE_SIZE
    diff = SAMPLE_SIZE - sum(targets.values())
    targets["0.0"] += diff  # 差值加到最大组

    print(f"\n采样计划 (总计 {sum(targets.values())} 条):")
    for k in ["0.0", "1.0", "0.5", "-1.0"]:
        print(f"  {k:>4} 分: {targets[k]:>3} 条")

    # 随机采样并打乱顺序
    sampled = []
    for k, n in targets.items():
        if n > 0:
            sampled.extend(random.sample(groups[k], n))
    random.shuffle(sampled)

    # 写入新 xlsx
    new_wb = Workbook()
    new_ws = new_wb.active
    new_ws.title = "500条样本数据"
    new_ws.append(headers)
    for row in sampled:
        new_ws.append(list(row))

    new_wb.save(OUTPUT_FILE)
    print(f"\n已保存: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
