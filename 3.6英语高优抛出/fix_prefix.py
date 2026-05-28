"""
完善原数据集：为缺少「切图前缀」的行补全默认前缀
输入:  sample.xlsx
输出:  sample.xlsx（原地覆盖）或 OUTPUT_FILE（若指定）

当「切图前缀」列为空时，填入 DEFAULT_PREFIX
"""

import os
import openpyxl

# ── 配置：请根据实际 OSS 地址修改 ──────────────────────
SCRIPT_DIR   = os.path.dirname(os.path.abspath(__file__))
INPUT_FILE   = os.path.join(SCRIPT_DIR, "sample.xlsx")
OUTPUT_FILE  = None   # None=原地覆盖；或指定路径如 "sample_已补前缀.xlsx"

# 默认前缀（链接缺少前缀时使用，末尾不要带 /）
DEFAULT_PREFIX = "https://your-bucket.oss-cn-beijing.aliyuncs.com/your-path"

COL_PREFIX = "切图前缀"
COL_PATH   = "切图"
# ─────────────────────────────────────────────────────

def main():
    if not os.path.exists(INPUT_FILE):
        print(f"[错误] 未找到 {INPUT_FILE}，请将原数据集放入此目录")
        return

    print(f"读取: {INPUT_FILE}")
    wb = openpyxl.load_workbook(INPUT_FILE)
    ws = wb.active

    # 按列名找索引
    headers = {}
    for c in range(1, ws.max_column + 1):
        name = ws.cell(1, c).value
        if name:
            headers[str(name).strip()] = c

    if COL_PREFIX not in headers:
        print(f"[错误] 找不到列「{COL_PREFIX}」，已有列: {list(headers.keys())}")
        return
    if COL_PATH not in headers:
        print(f"[错误] 找不到列「{COL_PATH}」")
        return

    pre_col = headers[COL_PREFIX]
    path_col = headers[COL_PATH]
    fixed = 0

    for row in range(2, ws.max_row + 1):
        prefix_val = ws.cell(row, pre_col).value
        path_val   = ws.cell(row, path_col).value
        prefix_str = str(prefix_val or "").strip()
        path_str   = str(path_val or "").strip()

        if not path_str:
            continue
        if prefix_str:
            continue  # 已有前缀，跳过

        ws.cell(row, pre_col).value = DEFAULT_PREFIX
        fixed += 1

    out = os.path.join(SCRIPT_DIR, OUTPUT_FILE) if OUTPUT_FILE else INPUT_FILE
    wb.save(out)
    print(f"[完成] 已为 {fixed} 行补全「{COL_PREFIX}」")
    print(f"  默认前缀: {DEFAULT_PREFIX}")
    print(f"  已保存: {out}")


if __name__ == "__main__":
    main()
