# -*- coding: utf-8 -*-
"""从 sample_clean.xlsx 生成完整的 test_cases.csv（500 条）"""
import sys, os, csv
sys.stdout.reconfigure(encoding="utf-8")

import openpyxl

import glob
# 用 glob 查找，绕过 Windows 中文路径编码问题
_found = glob.glob("C:/Users/ylsong10/Desktop/**/sample_clean.xlsx", recursive=True)
if not _found:
    print("找不到 sample_clean.xlsx，请确认文件存在")
    sys.exit(1)
INPUT  = _found[0]
SCRIPT_DIR = os.path.dirname(INPUT)
OUTPUT = os.path.join(SCRIPT_DIR, "test_cases.csv")

wb = openpyxl.load_workbook(INPUT)
ws = wb.active

# 建列名索引
col_map = {str(ws.cell(1, c).value).strip(): c for c in range(1, ws.max_column + 1)}

def get(row, name):
    c = col_map.get(name)
    return ws.cell(row, c).value if c else ""

# CSV 输出字段
fieldnames = [
    "case_id",
    "批改类型",
    "题空号",
    "正确答案",
    "图片URL",
    "教师评分",
    "机器评分",
    "备注",
]

def build_url(row):
    pre  = str(get(row, "切图前缀") or "").strip().rstrip("/")
    path = str(get(row, "切图")     or "").strip().lstrip("/")
    if not pre or not path:
        return ""
    return f"{pre}/{path}"

def build_note(row):
    qtype = str(get(row, "批改类型") or "")
    ans   = str(get(row, "正确答案_clean") or "")
    slot  = str(get(row, "题空号") or "")
    t_score = get(row, "教师评分")
    m_score = get(row, "机器评分")
    parts = []
    if "解" in qtype:
        parts.append("解答题")
    elif "选" in qtype:
        parts.append("选择题")
    else:
        parts.append("填空题")
    try:
        slot_n = int(float(slot))
        if slot_n >= 10:
            parts.append(f"高题空号({slot_n})")
    except (ValueError, TypeError):
        pass
    if "\\" in ans or "{" in ans:
        parts.append("LaTeX答案")
    if ans.startswith(" =") or ans.startswith("="):
        parts.append("等号开头")
    try:
        if float(t_score) != float(m_score):
            parts.append(f"机器与教师不一致(机器{m_score}教师{t_score})")
    except (ValueError, TypeError):
        pass
    return "-".join(parts) if parts else ""


with open(OUTPUT, "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    for row in range(2, ws.max_row + 1):
        writer.writerow({
            "case_id":  f"TC{row-1:03d}",
            "批改类型": get(row, "批改类型") or "",
            "题空号":   get(row, "题空号")   or "",
            "正确答案": str(get(row, "正确答案_clean") or get(row, "正确答案") or "").strip(),
            "图片URL":  build_url(row),
            "教师评分": get(row, "教师评分") or "",
            "机器评分": get(row, "机器评分") or "",
            "备注":     build_note(row),
        })

total = ws.max_row - 1
print(f"已生成 {total} 条测试用例 → {OUTPUT}")
