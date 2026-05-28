# -*- coding: utf-8 -*-
"""解析 数学评分规则.txt / 物理评分规则.txt，得到每个 topic_id 的采分点及原因选项。"""

import re
from pathlib import Path
from typing import Dict, List, Any


def _split_desc_and_reasons(lines: List[str]) -> tuple:
    """把若干行拆成 描述行 和 原因行。原因行：① ② ③ 或 数字、扣/不给/不得。"""
    desc_lines = []
    reason_lines = []
    for line in lines:
        stripped = line.strip()
        if re.match(r"^[①②③④⑤⑥⑦⑧⑨]|^[0-9]+[、.]", stripped) or "扣" in stripped or "不给分" in stripped or "不得分" in stripped:
            reason_lines.append(stripped)
        else:
            desc_lines.append(stripped)
    return "\n".join(desc_lines), reason_lines


def _normalize_block_lines(block: str) -> List[str]:
    """把块按行拆开，其中 以 " 开头的多行 合并成一行（去掉首尾引号）。"""
    raw_lines = block.strip().splitlines()
    lines = []
    i = 0
    while i < len(raw_lines):
        line = raw_lines[i]
        s = line.strip()
        if s.startswith('"'):
            chunk = [s.lstrip('"')]
            i += 1
            while i < len(raw_lines) and not raw_lines[i].strip().endswith('"'):
                chunk.append(raw_lines[i].strip())
                i += 1
            if i < len(raw_lines):
                chunk.append(raw_lines[i].strip().rstrip('"'))
                i += 1
            lines.append("\n".join(chunk))
            continue
        if s and not s.startswith("--"):
            lines.append(s)
        i += 1
    return lines


def _parse_one_topic_block(block: str) -> Dict[str, Any]:
    """解析一个题目的整块文本，返回 { topic_id, points: [ { name, desc, reasons: [] } ] }"""
    lines = _normalize_block_lines(block)
    if not lines:
        return {}
    topic_id = lines[0]
    points = []
    i = 1
    while i < len(lines):
        line = lines[i]
        m = re.match(r"采分点(\d+)(?:（[^）]+）)?", line.strip("'\""))
        if m:
            point_name = f"采分点{m.group(1)}"
            # 从标题行解析满分，如 采分点1（2分）、采分点1（4分，1处1分）
            score_in_bracket = re.search(r"（[^）]*?(\d+)分", line)
            max_score = int(score_in_bracket.group(1)) if score_in_bracket else None
            i += 1
            content_lines = []
            while i < len(lines):
                next_line = lines[i]
                if re.match(r"采分点\d+", next_line.strip("'\"")):
                    break
                if next_line.startswith("--"):
                    break
                content_lines.append(next_line)
                i += 1
            flat = []
            for x in content_lines:
                flat.extend(x.splitlines())
            desc, reason_lines = _split_desc_and_reasons(flat)
            # 无「扣X分」「1处X分」「就得X分」等小分扣分 → 二元给分（只能 0 或 满分）
            full_text = desc + " " + " ".join(reason_lines)
            is_binary = not bool(re.search(r"扣\d+分|1处\d+分|就得\d+分", full_text))
            points.append({
                "name": point_name, "description": desc, "reasons": reason_lines,
                "max_score": max_score, "is_binary": is_binary,
            })
            continue
        # 第一段无「采分点N」标题：整段当采分点1（如 28548）
        if i == 1:
            content_lines = []
            while i < len(lines):
                if re.match(r"采分点\d+", lines[i].strip("'\"")):
                    break
                content_lines.append(lines[i])
                i += 1
            if content_lines:
                flat = []
                for x in content_lines:
                    flat.extend(x.splitlines())
                desc, reason_lines = _split_desc_and_reasons(flat)
                full_text = desc + " " + " ".join(reason_lines)
                is_binary = not bool(re.search(r"扣\d+分|1处\d+分|就得\d+分", full_text))
                points.append({
                    "name": "采分点1", "description": desc, "reasons": reason_lines,
                    "max_score": None, "is_binary": is_binary,
                })
            continue
        i += 1
    return {"topic_id": topic_id, "points": points}


def parse_rules_file(filepath: Path) -> Dict[str, Dict[str, Any]]:
    """解析一个规则文件，返回 topic_id -> { topic_id, points }"""
    text = filepath.read_text(encoding="utf-8")
    blocks = re.split(r"\n--\s*\n", text)
    out = {}
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        parsed = _parse_one_topic_block(block)
        if parsed and parsed.get("topic_id"):
            out[parsed["topic_id"]] = parsed
    return out


def load_all_rules(math_path: Path, physics_path: Path) -> Dict[str, Dict[str, Any]]:
    """加载数学+物理规则，合并为 topic_id -> 题目规则。"""
    math_r = parse_rules_file(math_path) if math_path.exists() else {}
    physics_r = parse_rules_file(physics_path) if physics_path.exists() else {}
    return {**math_r, **physics_r}


def get_topic_order_from_sheet(df) -> List[str]:
    """按表格中首次出现顺序得到 topic_id 列表，用于与 image1..image6 对应。"""
    first = df.groupby("topic_id").apply(lambda g: g.index.min()).sort_values()
    return first.index.tolist()


if __name__ == "__main__":
    base = Path(__file__).resolve().parent
    math_p = base / "数学评分规则.txt"
    physics_p = base / "物理评分规则.txt"
    rules = load_all_rules(math_p, physics_p)
    for tid, data in rules.items():
        print(tid, "->", len(data["points"]), "points")
        for p in data["points"][:2]:
            print("  ", p["name"], ":", p["reasons"][:2])
