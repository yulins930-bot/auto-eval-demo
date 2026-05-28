# -*- coding: utf-8 -*-
"""
使用 Gemini 对单条作答进行评分。
输入：标答图（本地路径）、学生作答图（URL 或本地路径）、该题评分规则文本。
输出：每个采分点的 得分、原因（扣分时从规则中复制一条，满分则空）。
"""

import json
import random
import os
import re
import time
from pathlib import Path
from typing import Dict, Any, Optional, List

# ----------------- 配置（可直接修改） -----------------
# True：测试模式，会调 API，只处理前 TEST_LIMIT 行；False：正式跑，处理全部（或由 --limit 指定）
TEST_MODE = False
# 测试模式下只调 API 的前几行（可改；None 时默认 5）
TEST_LIMIT = 10
# 在此填写 API Key，留空则从环境变量 GEMINI_API_KEY 读取
GEMINI_API_KEY = "AIzaSyDTKuThkb34K8YQYDykVMjwfDOal4opSHs"
# 模型名
GEMINI_MODEL = "gemini-3-flash-preview"
# 图片 URL 下载：遇 SSL 错误时可设为 False（有安全风险，仅内网/测试用）
REQUEST_VERIFY_SSL = False
# 图片下载失败时重试次数
IMAGE_FETCH_RETRIES = 5
# 并发数（Paid Tier 1 / Gemini 3 Flash：RPM=1000，并发 15 是合适的上限）
CONCURRENCY = 15
# 单条 API 调用失败重试次数（仅 Gemini 调用，不含图片下载）
API_RETRIES = 3
# API 重试基础等待秒数（指数退避：base, 2*base, 4*base...）
API_RETRY_BASE_SECONDS = 2
# ----------------------------------------------------

# 可选：用 URL 时需 requests
try:
    import requests
except ImportError:
    requests = None

# 图片内存缓存（标答图 6 张 + 学生图去重，避免重复加载/下载）
_IMAGE_CACHE: Dict[str, Any] = {}
_IMAGE_CACHE_LOCK = None  # 并发时延迟初始化


def _get_cache_lock():
    global _IMAGE_CACHE_LOCK
    if _IMAGE_CACHE_LOCK is None:
        import threading
        _IMAGE_CACHE_LOCK = threading.Lock()
    return _IMAGE_CACHE_LOCK


def _load_image(source: str, is_url: bool):
    """从 URL 或本地路径加载图片，带内存缓存避免重复下载。"""
    cache_key = source
    lock = _get_cache_lock()
    with lock:
        if cache_key in _IMAGE_CACHE:
            return _IMAGE_CACHE[cache_key]

    if is_url:
        if not requests:
            raise RuntimeError("需要安装 requests 才能使用图片 URL：pip install requests")
        verify = globals().get("REQUEST_VERIFY_SSL", True)
        retries = globals().get("IMAGE_FETCH_RETRIES", 5)
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        if not verify:
            import urllib3
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        for attempt in range(retries):
            try:
                r = requests.get(source, timeout=60, verify=verify, headers=headers)
                r.raise_for_status()
                data = r.content
                break
            except Exception:
                if attempt == retries - 1:
                    raise
                import time
                time.sleep(3 * (attempt + 1))  # 3s, 6s, 9s...
    else:
        path = Path(source)
        if not path.exists():
            return None
        data = path.read_bytes()
    try:
        import PIL.Image
        import io
        img = PIL.Image.open(io.BytesIO(data)).convert("RGB")
    except Exception:
        img = data
    with lock:
        _IMAGE_CACHE[cache_key] = img
    return img


def _build_prompt(
    rules_text: str,
    point_names: List[str],
    point_max_scores: Optional[Dict[str, int]] = None,
    point_is_binary: Optional[Dict[str, bool]] = None,
) -> str:
    """point_max_scores: 采分点名称 -> 该点满分；point_is_binary: 该点是否二元给分（只能0或满分）。"""
    point_max_scores = point_max_scores or {}
    point_is_binary = point_is_binary or {}
    # 明确写出每个采分点的满分及是否二元，二元时只能 0 或 满分
    def _hint(name: str) -> str:
        max_s = point_max_scores.get(name, "?")
        if point_is_binary.get(name):
            return f"{name}满分{max_s}分（二元给分，只能0或{max_s}，不能给中间分）"
        return f"{name}满分{max_s}分"
    score_hint = "、".join(_hint(n) for n in point_names)
    # JSON 示例里用“满分”作为得分示例，让模型知道满分是多少（无满分信息时用 1 占位，避免 0 被当成满分）
    example = {
        name: {"score": point_max_scores.get(name) if point_max_scores.get(name) is not None else 1, "reason": ""}
        for name in point_names
    }
    return f"""你是一位阅卷老师。请根据以下「标准答案图片」和「学生作答图片」，严格按照「评分规则」对每个采分点打分。

【评分规则】
{rules_text}

【要求】
1. 本题采分点及每个的满分为：{score_hint}。每个采分点的得分必须是 0 到该点满分之间的整数，不得超出。
2. 每个采分点给出：得分（数字）+ 原因（字符串）。
   - 若该点得满分（得分=该点满分）：原因填空字符串 ""。
   - 若该点未得满分（得分<该点满分）：原因必填，且必须从上面规则中该采分点下的扣分/不给分条款里原样复制一条，说明为何扣分，不得留空或自己编。
3. 例如：某采分点满分2分却只给了1分或0分，则 reason 必须写上对应的扣分条款（如「明显没有用直尺作图，不给分」），不能为空。

请严格按以下 JSON 格式输出，不要输出其他内容。下例为满分时 reason 为空；若有扣分，对应项的 reason 必须填写：
{json.dumps(example, ensure_ascii=False, indent=2)}
"""


def call_gemini_with_images(
    std_image_path: str,
    student_image_source: str,
    student_image_is_url: bool,
    rules_text: str,
    point_names: List[str],
    *,
    point_max_scores: Optional[Dict[str, int]] = None,
    point_is_binary: Optional[Dict[str, bool]] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
) -> Dict[str, Dict[str, Any]]:
    """
    调用 Gemini 多模态接口，传入标答图、学生图与规则文本，返回各采分点 score/reason。
    """
    key = api_key or os.environ.get("GEMINI_API_KEY")
    if not key:
        raise ValueError("请设置 GEMINI_API_KEY 或传入 api_key")
    model = model or globals().get("GEMINI_MODEL", "gemini-3-flash-preview")
    std_img = _load_image(std_image_path, is_url=False)
    student_img = _load_image(student_image_source, is_url=student_image_is_url)
    if std_img is None or student_img is None:
        return {}

    # 优先使用新 SDK google.genai，避免弃用警告
    try:
        from google import genai as genai_new
        from google.genai import types
        client = genai_new.Client(api_key=key)
        prompt = _build_prompt(rules_text, point_names, point_max_scores, point_is_binary)
        # 新 SDK：图片需转为 Part；PIL Image 先转 bytes
        import io
        def img_to_part(img):
            if hasattr(img, "save"):
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                data = buf.getvalue()
                return types.Part.from_bytes(data=data, mime_type="image/png")
            return types.Part.from_bytes(data=img, mime_type="image/jpeg")
        contents = [
            img_to_part(std_img),
            "【以上是标准答案图片】",
            img_to_part(student_img),
            "【以上是学生作答图片】",
            prompt,
        ]
        response = client.models.generate_content(
            model=model,
            contents=contents,
        )
        text = response.text if hasattr(response, "text") and response.text else str(response)
    except ImportError:
        # 回退到旧版 google.generativeai
        import warnings
        with warnings.catch_warnings(action="ignore", category=FutureWarning):
            import google.generativeai as genai
        genai.configure(api_key=key)
        model_obj = genai.GenerativeModel(model)
        prompt = _build_prompt(rules_text, point_names, point_max_scores, point_is_binary)
        contents = [
            std_img,
            "【以上是标准答案图片】",
            student_img,
            "【以上是学生作答图片】",
            prompt,
        ]
        response = model_obj.generate_content(contents)
        text = response.text if hasattr(response, "text") else str(response)
    # 从回复中抽取 JSON
    text = text.strip()
    m = re.search(r"\{[\s\S]*\}", text)
    if not m:
        return {}
    raw = json.loads(m.group())
    point_max_scores = point_max_scores or {}
    point_is_binary = point_is_binary or {}
    out = {}
    for name in point_names:
        if name not in raw:
            out[name] = {"score": None, "reason": None}
            continue
        v = raw[name]
        if isinstance(v, dict):
            score = v.get("score")
            reason = v.get("reason") or None
            # 二元采分点后处理：模型若给出 1 等中间值，强制为 0 或 满分
            if point_is_binary.get(name) and score is not None and point_max_scores.get(name) is not None:
                max_s = point_max_scores[name]
                try:
                    s = float(score)
                    if s != 0 and s != max_s:
                        score = max_s if s >= max_s / 2 else 0
                        reason = reason if s < max_s / 2 else None  # 得满分时清空原因
                except (TypeError, ValueError):
                    pass
            out[name] = {"score": score, "reason": reason}
        else:
            out[name] = {"score": None, "reason": None}
    return out


def _process_one_row(
    rec: Dict,
    topic_to_std: Dict,
    rules: Dict,
    rules_to_text_fn,
    api_key: Optional[str],
) -> Optional[str]:
    """处理单行，更新 rec 中的 model_score/model_reason；成功返回 None，失败返回错误信息。"""
    topic_rules = rules.get(rec["topic_id"])
    if not topic_rules:
        return None
    topic_id = rec["topic_id"]
    std_path = topic_to_std.get(topic_id)
    student_url = rec.get("student_image_url", "")
    points = topic_rules["points"]
    point_names = [p["name"] for p in points]
    point_max_scores = {p["name"]: p["max_score"] for p in points if p.get("max_score") is not None}
    point_is_binary = {p["name"]: p.get("is_binary", False) for p in points}
    rules_text = rules_to_text_fn(topic_rules)
    retries = globals().get("API_RETRIES", 3)
    backoff_base = globals().get("API_RETRY_BASE_SECONDS", 2)
    last_err = None
    result = None
    for attempt in range(retries):
        try:
            result = call_gemini_with_images(
                str(std_path),
                student_url,
                student_image_is_url=True,
                rules_text=rules_text,
                point_names=point_names,
                point_max_scores=point_max_scores,
                point_is_binary=point_is_binary,
                api_key=api_key,
            )
            break
        except Exception as e:
            last_err = e
            if attempt == retries - 1:
                return f"Row {rec.get('row_index')} error: {e}"
            sleep_s = (backoff_base * (2 ** attempt)) + random.random()
            time.sleep(sleep_s)
    if result is None and last_err is not None:
        return f"Row {rec.get('row_index')} error: {last_err}"
    for name, val in result.items():
        if name in rec and isinstance(rec[name], dict):
            rec[name]["model_score"] = val.get("score")
            rec[name]["model_reason"] = val.get("reason")
    return None


def run_batch_and_save(
    outputs_path: Path,
    topic_to_std: Dict[str, Path],
    rules: Dict[str, Dict],
    rules_to_text_fn,
    *,
    api_key: Optional[str] = None,
    limit: Optional[int] = None,
    mock: bool = False,
    concurrency: int = 1,
) -> None:
    """
    读取 model_outputs.json，对每条调用 Gemini 填充 model_score/model_reason，写回。
    mock=True 时用人工标注填充；concurrency>1 时并发调用 API。
    """
    if not outputs_path.exists():
        raise FileNotFoundError("请先运行 run_eval.py 生成 model_outputs.json")
    outputs = json.loads(outputs_path.read_text(encoding="utf-8"))
    tasks = []
    skipped = 0
    for i, rec in enumerate(outputs):
        if limit and i >= limit:
            break
        topic_rules = rules.get(rec["topic_id"])
        if not topic_rules:
            continue
        if mock:
            for p in topic_rules["points"]:
                name = p["name"]
                if name in rec and isinstance(rec[name], dict):
                    rec[name]["model_score"] = rec[name].get("human_score")
                    rec[name]["model_reason"] = rec[name].get("human_reason")
            print("Mock row", rec.get("row_index"))
            continue
        # 已有结果则跳过（支持断点续跑）
        point_names = [p["name"] for p in topic_rules["points"]]
        already_done = all(
            isinstance(rec.get(n), dict) and rec[n].get("model_score") is not None
            for n in point_names
        )
        if already_done:
            skipped += 1
            continue
        tasks.append(rec)
    if skipped:
        print(f"已跳过 {skipped} 行（model_score 非 None）")
    if not tasks:
        outputs_path.write_text(json.dumps(outputs, ensure_ascii=False, indent=2), encoding="utf-8")
        return
    if concurrency <= 1:
        for rec in tasks:
            err = _process_one_row(rec, topic_to_std, rules, rules_to_text_fn, api_key)
            if err:
                print(err)
            else:
                print("Done row", rec.get("row_index"))
    else:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        with ThreadPoolExecutor(max_workers=concurrency) as ex:
            futs = {
                ex.submit(_process_one_row, rec, topic_to_std, rules, rules_to_text_fn, api_key): rec
                for rec in tasks
            }
            for fut in as_completed(futs):
                rec = futs[fut]
                try:
                    err = fut.result()
                    if err:
                        print(err)
                    else:
                        print("Done row", rec.get("row_index"))
                except Exception as e:
                    print("Row", rec.get("row_index"), "error:", e)
    outputs_path.write_text(json.dumps(outputs, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="用 Gemini 批跑评分，填充 model_outputs.json")
    p.add_argument("--limit", type=int, default=None, help="覆盖处理条数：正式跑时未指定则全部；测试模式用配置 TEST_LIMIT")
    p.add_argument("--api-key", type=str, default=None, help="覆盖本文件中的 GEMINI_API_KEY 或环境变量")
    args = p.parse_args()
    key = (args.api_key or GEMINI_API_KEY or os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        print("请在本文件顶部设置 GEMINI_API_KEY，或 set GEMINI_API_KEY=你的key")
    else:
        # 测试模式：只跑前 TEST_LIMIT 行；正式：用 --limit 或全部
        limit = args.limit if args.limit is not None else ((TEST_LIMIT or 5) if TEST_MODE else None)
        if TEST_MODE:
            print(f"测试模式 (TEST_MODE=True)：调 API，只处理前 {limit} 行（可在顶部改 TEST_LIMIT）")
        concurrency = globals().get("CONCURRENCY", 1)
        if concurrency > 1:
            print(f"并发数: {concurrency}")
        from rules_parser import load_all_rules
        from run_eval import build_topic_to_std_image, OUTPUT_JSON, load_or_run_model_outputs
        import pandas as pd
        base = Path(__file__).parent
        df = pd.read_excel(base / "sample.xlsx")
        rules = load_all_rules(base / "数学评分规则.txt", base / "物理评分规则.txt")
        topic_to_std = build_topic_to_std_image(df)
        # 自动保证骨架是全量：只跑 gemini_eval 也能直接全量评测
        expected_rows = len(
            df[
                df["topic_id"].isin(set(rules.keys()))
                & df["学生作答原图"].notna()
            ]
        )
        need_rebuild = True
        if OUTPUT_JSON.exists():
            try:
                current_outputs = json.loads(OUTPUT_JSON.read_text(encoding="utf-8"))
                need_rebuild = len(current_outputs) < expected_rows
            except Exception:
                need_rebuild = True
        if need_rebuild:
            # limit_rows=0 用于绕过 run_eval 里的“已有文件直接返回”逻辑，强制生成全量骨架
            seed_outputs = load_or_run_model_outputs(
                df, topic_to_std, rules, run_gemini=False, limit_rows=0
            )
            OUTPUT_JSON.write_text(
                json.dumps(seed_outputs, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            print(f"已自动重建全量骨架: {len(seed_outputs)} rows")
        else:
            print(f"检测到已有骨架: {expected_rows} rows，直接继续评测")
        run_batch_and_save(
            OUTPUT_JSON,
            topic_to_std,
            rules,
            lambda r: "\n\n".join(
                ("【{}】满分{}分{}\n{}\n".format(
                    p["name"],
                    p.get("max_score") if p.get("max_score") is not None else "?",
                    "（二元给分，只能0或满分）" if p.get("is_binary") else "",
                    p["description"],
                ) + "\n".join(p.get("reasons", [])))
                for p in r["points"]
            ),
            api_key=key,
            limit=limit,
            mock=False,
            concurrency=concurrency,
        )
        print("完成后可运行: python run_eval.py --stats-only 导出 Excel 并生成报告")
