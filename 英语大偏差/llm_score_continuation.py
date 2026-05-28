# -*- coding: utf-8 -*-
"""
读后续写大模型评分脚本
根据「2026年高考英语读后续写最新评分标准」用 OpenAI 对 题面+学生作答 进行五档评分。
输入：original_data/作文评分批改数据.csv（题面、题型、学生作答等）
输出：带 模型评分、评分理由 的 CSV。
"""

import csv
import json
import os
import re
import sys
from pathlib import Path

try:
    from openai import OpenAI
except ImportError:
    print("请先安装: pip install openai")
    sys.exit(1)

# 项目根目录
ROOT = Path(__file__).resolve().parent
RUBRIC_PATH = ROOT / "2026年高考英语读后续写最新评分标准（Markdown版）.md"
# sample.xlsx 在项目外一层文件夹（与「英语大偏差」同级的目录）
DEFAULT_DATA_FILE = ROOT.parent / "英语大偏差"/"sample.xlsx"

# 在此填写 OpenAI API Key，填写后无需在终端输入（注意不要提交到公开仓库）
API_KEY = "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"


def load_rubric() -> str:
    """加载 2026 评分标准全文"""
    if not RUBRIC_PATH.exists():
        raise FileNotFoundError(f"未找到评分标准文件: {RUBRIC_PATH}")
    return RUBRIC_PATH.read_text(encoding="utf-8")


def load_data(path: Path):
    """读取 CSV 或 xlsx，返回 (rows, headers)。CSV 自动尝试 utf-8 / gbk / gb18030。"""
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xls"):
        try:
            import pandas as pd
        except ImportError:
            raise ImportError("读 xlsx 需要安装: pip install pandas openpyxl")
        df = pd.read_excel(path, engine="openpyxl")
        df = df.astype(str).replace("nan", "")
        headers = list(df.columns)
        rows = [dict(zip(headers, row)) for row in df.to_numpy().tolist()]
        return rows, headers
    # CSV
    encodings = ("utf-8", "utf-8-sig", "gb18030", "gbk")
    last_error = None
    for enc in encodings:
        try:
            with open(path, "r", encoding=enc) as f:
                reader = csv.DictReader(f)
                headers = list(reader.fieldnames or [])
                rows = [dict(row) for row in reader]
            return rows, headers
        except UnicodeDecodeError as e:
            last_error = e
            continue
    raise last_error or UnicodeDecodeError("utf-8", b"", 0, 1, "unknown")


def count_words_en(text: str) -> int:
    """粗略统计英文词数"""
    if not (text or text.strip()):
        return 0
    return len(re.findall(r"[a-zA-Z]+", text))


def build_messages(rubric: str, 题面: str, 题型: str, 学生作答: str) -> list[dict]:
    """构造发给 OpenAI 的 system + user 消息。评分标准直接照搬 md 全文。"""
    # 照搬《2026年高考英语读后续写最新评分标准》md 全文，仅末尾加输出格式要求
    system = rubric.strip() + """

---
请严格按以上《2026年高考英语读后续写最新评分标准》对续写打分。输出为合法 JSON，仅含两个字段：
- "score": 整数，0~25
- "reason": 字符串，详尽评分理由（中文）。须分维度写清：①内容（情节、与原文契合度、段首句使用、主题升华等）②语言（词汇、语法、句式、错误与扣分点）③篇章结构（衔接、分段、词数等）；并说明定档与给分/扣分依据。可多段、分点，务必详尽。
不要用 markdown 代码块包裹，直接输出 JSON。"""

    user = f"""题型：{题型}

题面（含阅读材料与段首句）：
{题面}

学生作答：
{学生作答}

请按评分标准给出 score 与详尽的 reason（分内容、语言、篇章结构等维度说明）。"""

    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def parse_score_response(text: str):
    """从模型回复中解析 score 和 reason"""
    text = text.strip()
    # 去掉可能的 markdown 代码块
    if "```json" in text:
        text = re.sub(r"^.*?```json\s*", "", text)
    if "```" in text:
        text = re.sub(r"\s*```.*$", "", text)
    try:
        data = json.loads(text)
        score = data.get("score")
        reason = data.get("reason", "")
        if score is not None and isinstance(score, (int, float)):
            score = max(0, min(25, int(score)))
        return score, (reason or "")
    except json.JSONDecodeError:
        return None, text


def score_one(client: OpenAI, rubric: str, row: dict, model: str = "gpt-5.2") -> dict:
    """对一条记录调用 OpenAI 评分，返回该行 + 模型评分、评分理由"""
    题面 = (row.get("题面") or "").strip()
    题型 = (row.get("题型") or "").strip()
    学生作答 = (row.get("学生作答") or "").strip()
    if not 题面 or not 学生作答:
        return {**row, "模型评分": "", "评分理由": "题面或学生作答为空", "词数": ""}

    messages = build_messages(rubric, 题面, 题型, 学生作答)
    try:
        resp = client.chat.completions.create(model=model, messages=messages, temperature=0.2)
        content = (resp.choices[0].message.content or "").strip()
    except Exception as e:
        return {**row, "模型评分": "", "评分理由": f"API 错误: {e}", "词数": count_words_en(学生作答)}

    score, reason = parse_score_response(content)
    word_count = count_words_en(学生作答)
    return {
        **row,
        "模型评分": str(score) if score is not None else "",
        "评分理由": reason,
        "词数": str(word_count),
    }


def main():
    import argparse
    p = argparse.ArgumentParser(description="读后续写 OpenAI 大模型评分")
    p.add_argument("--input", "-i", default=None, help="输入文件路径，默认上一级目录的 sample.xlsx（支持 .xlsx / .csv）")
    p.add_argument("--output", "-o", default=None, help="输出 CSV 路径，默认在输入同目录下加 _模型评分结果")
    p.add_argument("--max-rows", "-n", type=int, default=0, help="最多处理条数，0 表示全部")
    p.add_argument("--model", "-m", default="gpt-5.2", help="OpenAI 模型，如 gpt-5.2 / gpt-4o")
    p.add_argument("--api-key", "-k", default=None, help="OpenAI API Key（也可用环境变量 OPENAI_API_KEY 或下方提示输入）")
    args = p.parse_args()

    api_key = (API_KEY or args.api_key or os.environ.get("OPENAI_API_KEY") or "").strip()
    if not api_key:
        try:
            import getpass
            api_key = getpass.getpass("请输入 OpenAI API Key: ").strip()
        except Exception:
            api_key = input("请输入 OpenAI API Key: ").strip()
        if not api_key:
            print("未提供 API Key，已退出")
            sys.exit(1)

    data_file = Path(args.input) if args.input else DEFAULT_DATA_FILE
    if not data_file.is_absolute():
        data_file = ROOT / data_file
    if not data_file.exists():
        print(f"输入文件不存在: {data_file}")
        sys.exit(1)

    if args.output:
        output_file = Path(args.output)
        if not output_file.is_absolute():
            output_file = ROOT / output_file
    else:
        output_file = data_file.parent / (data_file.stem + "_模型评分结果" + data_file.suffix)

    rubric = load_rubric()
    rows, headers = load_data(data_file)
    if not rows:
        print("未读取到任何数据行")
        sys.exit(1)

    out_headers = list(headers) + ["模型评分", "评分理由", "词数"]
    client = OpenAI(api_key=api_key)

    max_rows = args.max_rows or len(rows)
    to_process = rows[:max_rows]
    if max_rows < len(rows):
        print(f"仅处理前 {max_rows} 条（使用 -n 0 可处理全部）")

    results = []
    for i, row in enumerate(to_process):
        print(f"评分进度: {i+1}/{len(to_process)} ...")
        results.append(score_one(client, rubric, row, model=args.model))

    output_file.parent.mkdir(parents=True, exist_ok=True)
    if output_file.suffix.lower() in (".xlsx", ".xls"):
        try:
            import pandas as pd
            out_df = pd.DataFrame([{h: r.get(h, "") for h in out_headers} for r in results])
            out_df.to_excel(output_file, index=False, engine="openpyxl")
        except ImportError:
            raise ImportError("写 xlsx 需要安装: pip install pandas openpyxl")
    else:
        with open(output_file, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=out_headers, extrasaction="ignore")
            w.writeheader()
            w.writerows(results)

    print(f"已写入: {output_file}")


if __name__ == "__main__":
    main()
