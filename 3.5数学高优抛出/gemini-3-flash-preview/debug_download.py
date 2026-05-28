# -*- coding: utf-8 -*-
"""调试图片下载：打印完整 HTTP 响应，定位 OSS 返回 XML 的原因"""
import sys
sys.stdout.reconfigure(encoding="utf-8")

import requests
import openpyxl
import os

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
xlsx = os.path.join(SCRIPT_DIR, "sample_clean.xlsx")

# 读取前 5 条图片 URL
wb = openpyxl.load_workbook(xlsx)
ws = wb.active
headers = {str(ws.cell(1, c).value).strip(): c for c in range(1, ws.max_column + 1)}
pre_col = headers.get("切图前缀", 27)
path_col = headers.get("切图", 28)

urls = []
for row in range(2, min(12, ws.max_row + 1)):
    pre = str(ws.cell(row, pre_col).value or "").strip().rstrip("/")
    pth = str(ws.cell(row, path_col).value or "").strip().lstrip("/")
    if pre and pth:
        urls.append((row, f"{pre}/{pth}"))

print(f"测试 {len(urls)} 个 URL\n")

# 测试多种 header 组合
header_sets = {
    "默认": {"User-Agent": "Mozilla/5.0"},
    "带Referer": {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0",
        "Referer": "https://www.zhixue.com/",
        "Accept": "image/*",
    },
    "浏览器完整": {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Referer": "https://www.zhixue.com/",
        "Accept": "image/webp,image/apng,image/*,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
    },
    "无Referer": {"User-Agent": "Mozilla/5.0", "Accept": "image/*"},
}

# 测试失败行 6,9,11 以及成功行 2,3,4
test_rows = {2, 3, 4, 6, 9, 11}
for row, url in urls:
    if row not in test_rows:
        continue
    print("=" * 60)
    print(f"行{row} URL: {url[:80]}...")
    print()
    for name, headers in header_sets.items():
        try:
            r = requests.get(url, headers=headers, timeout=15)
            ct = r.headers.get("Content-Type", "")
            clen = len(r.content)
            magic = r.content[:20] if len(r.content) >= 20 else r.content
            is_xml = b"<" in r.content[:50] or b"<?xml" in r.content[:30]
            print(f"  [{name}]")
            print(f"    status={r.status_code}  Content-Type={ct}  len={clen}")
            print(f"    magic(hex)={magic.hex()[:40]}...")
            if is_xml:
                preview = r.content[:400].decode("utf-8", errors="replace")
                print(f"    body_preview: {preview[:200]}")
            else:
                # JPEG 以 ff d8 ff 开头
                print(f"    -> 疑似图片" if r.content[:3] == b"\xff\xd8\xff" else f"    -> 非标准图片头")
            print()
        except Exception as e:
            print(f"  [{name}] 异常: {e}\n")

print("调试完成")
