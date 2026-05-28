"""
clean_answers.py（英语）
读取 3.6英语高优抛出_500样本.xlsx（父目录），清洗「正确答案」后输出 sample_clean.xlsx 到本目录，
供 grade_english.py 使用。
"""

import os, re, sys
sys.stdout.reconfigure(encoding='utf-8')

from urllib.parse import unquote
import openpyxl

SCRIPT_DIR  = os.path.dirname(os.path.abspath(__file__))
# 从父目录读取 500 样本，输出到本目录
INPUT_FILE  = os.path.join(SCRIPT_DIR, "..", "3.6英语高优抛出_500样本.xlsx")
OUTPUT_FILE = os.path.join(SCRIPT_DIR, "sample_clean.xlsx")
SRC_COL     = "正确答案"
DST_COL     = "正确答案_clean"


def clean_correct_answer(raw: str) -> str:
    if not raw:
        return ""
    s = str(raw)
    s = re.sub(r'ifly-latex-begin\s*(.*?)\s*ifly-latex-end', r'\1', s)
    s = s.replace("ifly-latex-begin", "").replace("ifly-latex-end", "")
    s = s.replace(r"\enter", " ")
    def _extract(m):
        dl = re.search(r'data-latex="([^"]*)"', m.group(0))
        return unquote(dl.group(1)) if dl else ""
    s = re.sub(r'<img[^>]+/?\s*>', _extract, s, flags=re.DOTALL)
    s = re.sub(r'<[^>]+>', '', s)
    s = re.sub(r'&[a-zA-Z#0-9]+;', ' ', s)
    s = re.sub(r'\$([^$]*)\$', r'\1', s)
    s = re.sub(r'[ \t]{2,}', ' ', s)
    s = re.sub(r'\n{3,}', '\n\n', s)
    return s.strip()


def main():
    if not os.path.exists(INPUT_FILE):
        print(f"[错误] 未找到 {INPUT_FILE}，请先运行根目录的 sample_500.py")
        return
    wb = openpyxl.load_workbook(INPUT_FILE)
    ws = wb.active
    headers = {str(ws.cell(1, c).value).strip(): c for c in range(1, ws.max_column + 1)}
    if SRC_COL not in headers:
        print(f"[错误] 找不到列「{SRC_COL}」，已有列：{list(headers.keys())}")
        return
    src_col = headers[SRC_COL]
    header_row = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    header_row.append(DST_COL)
    kept_rows, dropped, changed = [], [], 0
    for row in range(2, ws.max_row + 1):
        raw = ws.cell(row, src_col).value
        cleaned = clean_correct_answer(str(raw) if raw is not None else "")
        if not cleaned:
            dropped.append(row)
            continue
        row_data = [ws.cell(row, c).value for c in range(1, ws.max_column + 1)]
        row_data.append(cleaned)
        kept_rows.append(row_data)
        if str(raw) != cleaned:
            changed += 1
    wb_out = openpyxl.Workbook()
    ws_out = wb_out.active
    def safe_write_row(ws, row_data):
        ws.append(row_data)
        last_row = ws.max_row
        for col_idx, val in enumerate(row_data, start=1):
            if isinstance(val, str) and val.startswith(("=", "+")):
                ws.cell(last_row, col_idx).value = " " + val
    safe_write_row(ws_out, header_row)
    for row_data in kept_rows:
        safe_write_row(ws_out, row_data)
    wb_out.save(OUTPUT_FILE)
    print(f"[完成] 原始 {ws.max_row - 1} 行 → 保留 {len(kept_rows)} 行，丢弃 {len(dropped)} 行，{changed} 行有变化")
    print(f"[输出] {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
