"""
clean_answers.py
读取 sample.xlsx，把「正确答案」清洗后写入新列「正确答案_clean」，
方便人工核查和后续大模型批改。
"""

import os, re, sys
sys.stdout.reconfigure(encoding='utf-8')

from urllib.parse import unquote
import openpyxl

SCRIPT_DIR  = os.path.dirname(os.path.abspath(__file__))
INPUT_FILE  = os.path.join(SCRIPT_DIR, "sample.xlsx")
OUTPUT_FILE = os.path.join(SCRIPT_DIR, "sample_clean.xlsx")
SRC_COL     = "正确答案"
DST_COL     = "正确答案_clean"

# ── 清洗函数（与 grade_math.py 保持一致）──────────────────────────
def clean_correct_answer(raw: str) -> str:
    if not raw:
        return ""
    s = str(raw)

    # ifly-latex-begin ... ifly-latex-end
    s = re.sub(r'ifly-latex-begin\s*(.*?)\s*ifly-latex-end', r'$\1$', s)
    s = s.replace("ifly-latex-begin", "").replace("ifly-latex-end", "")
    s = s.replace(r"\enter", " ")

    # HTML <img> → 提取 data-latex 并 URL 解码
    def _extract_latex(m):
        dl = re.search(r'data-latex="([^"]*)"', m.group(0))
        return unquote(dl.group(1)) if dl else ""
    s = re.sub(r'<img[^>]+/?\s*>', _extract_latex, s, flags=re.DOTALL)

    # 去掉残余 HTML 标签 & 实体
    s = re.sub(r'<[^>]+>', '', s)
    s = re.sub(r'&[a-zA-Z#0-9]+;', ' ', s)

    # LaTeX 命令 → Unicode
    _LATEX_UNICODE = [
        (r'\\times',    '×'),
        (r'\\div',      '÷'),
        (r'\\cdots',    '···'),  # 必须在 \cdot 之前匹配
        (r'\\cdot',     '·'),
        (r'\\geqslant|\\geq', '≥'),
        (r'\\leqslant|\\leq', '≤'),
        (r'\\neq|\\ne', '≠'),
        (r'\\approx',   '≈'),
        (r'\\pm',       '±'),
        (r'\\infty',    '∞'),
        (r'\\alpha',    'α'),
        (r'\\beta',     'β'),
        (r'\\gamma',    'γ'),
        (r'\\theta',    'θ'),
        (r'\\pi',       'π'),
        (r'\\angle',    '∠'),
        (r'\\triangle', '△'),
        (r'\\circ',     '°'),
        (r'\\%',        '%'),
        (r'\\,|\\;|\\:',''),
        (r'\\quad|\\qquad', ' '),
        (r'\\left|\\right', ''),
    ]
    for pat, repl in _LATEX_UNICODE:
        s = re.sub(pat, repl, s)

    # 去掉 $...$，保留内容
    s = re.sub(r'\$([^$]*)\$', r'\1', s)

    # 合并多余空白
    s = re.sub(r'[ \t]{2,}', ' ', s)
    s = re.sub(r'\n{3,}', '\n\n', s)

    return s.strip()


# ── 主流程 ─────────────────────────────────────────────────────────
def main():
    wb = openpyxl.load_workbook(INPUT_FILE)
    ws = wb.active

    # 找到 正确答案 列、判断 正确答案_clean 是否已存在
    headers = {str(ws.cell(1, c).value).strip(): c for c in range(1, ws.max_column + 1)}
    if SRC_COL not in headers:
        print(f"[错误] 找不到列「{SRC_COL}」，已有列：{list(headers.keys())}")
        return

    src_col = headers[SRC_COL]
    if DST_COL in headers:
        dst_col = headers[DST_COL]
        print(f"[信息] 列「{DST_COL}」已存在（第{dst_col}列），将覆盖")
    else:
        dst_col = ws.max_column + 1
        ws.cell(1, dst_col).value = DST_COL
        print(f"[信息] 新建列「{DST_COL}」（第{dst_col}列）")

    # 第一遍：收集每行数据，过滤掉清洗后正确答案为空的行
    header_row = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    header_row.append(DST_COL)   # 新增 clean 列标题

    kept_rows   = []
    dropped     = []
    changed     = 0

    for row in range(2, ws.max_row + 1):
        raw     = ws.cell(row, src_col).value
        cleaned = clean_correct_answer(str(raw) if raw is not None else "")
        if not cleaned:
            dropped.append(row)
            continue
        row_data = [ws.cell(row, c).value for c in range(1, ws.max_column + 1)]
        row_data.append(cleaned)
        kept_rows.append(row_data)
        if str(raw) != cleaned:
            changed += 1

    # 写出新文件（只保留有正确答案的行）
    wb_out = openpyxl.Workbook()
    ws_out = wb_out.active

    def safe_write_row(ws, row_data):
        """写一行数据，以 = 开头的字符串前加空格，防止 Excel 误当公式"""
        ws.append(row_data)
        last_row = ws.max_row
        for col_idx, val in enumerate(row_data, start=1):
            if isinstance(val, str) and val.startswith(("=", "+")):
                cell = ws.cell(last_row, col_idx)
                cell.value = " " + val   # 前置空格，Excel 识别为纯文本

    safe_write_row(ws_out, header_row)
    for row_data in kept_rows:
        safe_write_row(ws_out, row_data)

    wb_out.save(OUTPUT_FILE)
    print(f"[完成] 原始 {ws.max_row - 1} 行 → 保留 {len(kept_rows)} 行，"
          f"丢弃 {len(dropped)} 行（正确答案为空），{changed} 行答案格式有变化")
    print(f"[输出] {OUTPUT_FILE}")
    if dropped:
        print(f"[丢弃行号] {dropped[:20]}{'...' if len(dropped) > 20 else ''}")

    # 打印几个典型对比
    print("\n── 对比示例（原始 → 清洗后）──")
    shown = 0
    for row_data in kept_rows:
        orig    = str(row_data[src_col - 1] or "")
        cleaned = str(row_data[-1] or "")
        if orig != cleaned and shown < 10:
            print(f"  原: {orig[:120]}")
            print(f"  清: {cleaned[:120]}")
            print()
            shown += 1


if __name__ == "__main__":
    main()
