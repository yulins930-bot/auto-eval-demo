"""
英语作业 AI 批改脚本 — 豆包 2.0 Seed Lite（火山方舟 Responses API）
输入:  sample_clean.xlsx（由 clean_answers.py 生成，已过滤空答案）
输出:  sample_graded.xlsx

评分规则（以答案结果为准）:
  主观题（批改类型含"解"/"写"/"作"等）: 1.0 全对 / 0.5 半对 / 0.0 错误 / -1.0 拒批
  客观题（填空/选择等）:               1.0 全对 /           0.0 错误 / -1.0 拒批（无0.5档）
"""

import os, re, time, json, base64, requests, openpyxl
from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO
from threading import Semaphore

# ══════════════════════════════════════════════════════════
#  配置区 — 按需修改
# ══════════════════════════════════════════════════════════
SCRIPT_DIR   = os.path.dirname(os.path.abspath(__file__))
INPUT_FILE   = os.path.join(SCRIPT_DIR, "sample_clean.xlsx")
OUTPUT_FILE  = os.path.join(SCRIPT_DIR, "sample_graded.xlsx")

VOLC_API_URL = os.getenv("VOLC_API_URL") or "https://ark.cn-beijing.volces.com/api/v3/responses"
VOLC_API_KEY = os.getenv("VOLC_API_KEY") or "cd24a06c-4822-4100-a241-80681e6577db"
VOLC_MODEL   = os.getenv("VOLC_MODEL")   or "doubao-seed-2-0-lite-260215"

MAX_ROWS     = None  # 全量 500 条，测试时可改小
MAX_WORKERS  = 15
MAX_CONCURRENT = 8
_api_sem = Semaphore(MAX_CONCURRENT)
MAX_RETRIES  = 3

IMG_MAX_SIZE = (1536, 1536)
IMG_QUALITY  = 85

COL_AI_SCORE      = "ai_score"
COL_AI_CONFIDENCE = "ai_confidence"
COL_AI_REASON     = "ai_reason"
COL_QUESTION_TYPE = "批改类型"   # 含"解"/"写"/"作" → 主观题（允许0.5）；否则 → 客观题
COL_CORRECT_ANS   = "正确答案_clean"
COL_IMG_PREFIX    = "切图前缀"
COL_IMG_PATH      = "切图"
COL_QUESTION_SLOT = "题空号"
# ══════════════════════════════════════════════════════════


def sanitize_for_excel(s: str) -> str:
    if not s:
        return ""
    s = str(s)
    return "".join(c for c in s if ord(c) >= 32 and ord(c) != 127)


def clean_correct_answer(raw: str) -> str:
    """将正确答案从 HTML/特殊格式还原为可读文本（英语以纯文本为主）"""
    if not raw:
        return ""
    from urllib.parse import unquote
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


def build_url(prefix: str, path: str) -> str:
    prefix = prefix.strip().rstrip("/")
    path   = path.strip().lstrip("/")
    return f"{prefix}/{path}"


def download_image(url: str, timeout=20, retries=3) -> tuple[bytes, str]:
    headers = {"User-Agent": "Mozilla/5.0"}
    for attempt in range(retries):
        try:
            r = requests.get(url, headers=headers, timeout=timeout)
            if r.status_code != 200:
                err = f"HTTP {r.status_code}（URL: {url}）"
                if attempt < retries - 1:
                    time.sleep(1)
                    continue
                return None, err
            data = r.content
            ct   = r.headers.get("Content-Type", "")
            is_img_ct = ct.startswith("image/")
            magic = data[:4] if len(data) >= 4 else b""
            is_img_magic = (
                magic[:3] == b"\xff\xd8\xff" or magic == b"\x89PNG"
                or magic[:4] == b"GIF8" or magic[:4] == b"RIFF"
            )
            if not is_img_ct and not is_img_magic:
                preview = data[:200].decode("utf-8", errors="replace")
                return None, f"下载内容非图片（Content-Type={ct}，内容预览: {preview[:100]}）"
            return data, ""
        except Exception as e:
            if attempt < retries - 1:
                time.sleep(1)
            else:
                return None, f"下载异常: {e}"
    return None, "下载失败（超出重试次数）"


def compress_image(data: bytes) -> bytes:
    from PIL import Image as PILImage
    img = PILImage.open(BytesIO(data))
    if img.mode in ("RGBA", "LA", "P"):
        bg = PILImage.new("RGB", img.size, (255, 255, 255))
        if img.mode == "P":
            img = img.convert("RGBA")
        bg.paste(img, mask=img.split()[-1] if img.mode in ("RGBA", "LA") else None)
        img = bg
    elif img.mode != "RGB":
        img = img.convert("RGB")
    if IMG_MAX_SIZE and (img.width > IMG_MAX_SIZE[0] or img.height > IMG_MAX_SIZE[1]):
        img.thumbnail(IMG_MAX_SIZE, PILImage.Resampling.LANCZOS)
    out = BytesIO()
    img.save(out, format="JPEG", quality=IMG_QUALITY, optimize=True)
    return out.getvalue()


def call_api(correct_answer: str, is_subjective: bool = True,
             *, image_url: str = "", image_b64: str = "", question_slot: str = "") -> dict:
    slot_ref = f"（位置辅助：从上至下从左至右约第 {question_slot} 个题空）" \
               if question_slot and str(question_slot).strip() else ""

    if is_subjective:
        score_lines = (
            "- 1   全对：答案与标准答案一致（拼写、语法、含义均正确）\n"
            "- 0.5 半对：部分正确（如拼写小误但含义对、或只答对部分子问）\n"
            "- 0   错误：答案错误、未作答、题空为空\n"
            "- -1  拒批：图片严重模糊/残缺无法辨认（学生未作答≠拒批）"
        )
        score_options = "1 或 0.5 或 0 或 -1"
    else:
        score_lines = (
            "- 1   全对：答案与标准答案一致\n"
            "- 0   错误：答案错误、未作答、题空为空（客观题无半对）\n"
            "- -1  拒批：图片严重模糊/残缺无法辨认（学生未作答≠拒批）"
        )
        score_options = "1 或 0 或 -1"

    prompt = f"""你是一名英语阅卷员，判断学生手写作答是否与标准答案一致。

【标准答案】{correct_answer}

【定位】图中可能有多题，请找到与标准答案对应的那道题{slot_ref}，只批改该题空，忽略其他题目。

【评分】以答案结果为准。英语需考虑拼写、大小写、标点；可接受同义表达。
{score_lines}

【置信度】confidence 反映你对定位准确度和判断把握：图片清晰、对比无歧义时给 95+；字迹潦草或存在歧义时给 70-90。

返回 JSON，不输出其他内容：
{{"score": <{score_options}>, "confidence": <整数0-100>, "reason": "<一句话说明>"}}"""

    img_ref = image_url if image_url else f"data:image/jpeg;base64,{image_b64}"
    payload = {
        "model": VOLC_MODEL,
        "input": [
            {
                "role": "user",
                "content": [
                    {"type": "input_image", "image_url": img_ref},
                    {"type": "input_text",  "text": prompt},
                ],
            }
        ],
    }
    headers = {
        "Authorization": f"Bearer {VOLC_API_KEY}",
        "Content-Type":  "application/json",
    }

    for attempt in range(MAX_RETRIES):
        try:
            with _api_sem:
                resp = requests.post(VOLC_API_URL, headers=headers, json=payload, timeout=120)
            try:
                data = resp.json()
            except Exception:
                body = resp.text or (resp.content[:500].decode("utf-8", errors="replace") if resp.content else "（空）")
                raise Exception(f"HTTP {resp.status_code}，响应非JSON: {body[:400]}")

            if not resp.ok:
                msg = (data.get("error", {}) or {}).get("message") or resp.text
                if "flow control" in str(msg).lower() or resp.status_code == 429:
                    wait = (attempt + 1) * 10
                    print(f"    [限流] 等待 {wait}s 后重试...")
                    if attempt < MAX_RETRIES - 1:
                        time.sleep(wait)
                        continue
                raise Exception(f"HTTP {resp.status_code}: {msg}")

            text = ""
            output = data.get("output") or data.get("outputs") or []
            if isinstance(output, list):
                for block in output:
                    if isinstance(block, dict) and block.get("type") == "message":
                        for part in block.get("content", []):
                            if isinstance(part, dict) and part.get("type") in ("output_text", "text"):
                                text = str(part.get("text", "")).strip()
                                break
                        if text:
                            break
            if not text and data.get("choices"):
                try:
                    text = data["choices"][0]["message"]["content"].strip()
                except Exception:
                    pass
            if not text:
                raise Exception(f"API 未返回文本内容，完整响应: {json.dumps(data, ensure_ascii=False)[:400]}")

            raw = text.strip()
            m = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', raw, re.DOTALL)
            if m:
                raw = m.group(1)
            if not raw.startswith("{"):
                start, end = raw.find("{"), raw.rfind("}") + 1
                if start != -1 and end > start:
                    raw = raw[start:end]

            result = json.loads(raw)
            score  = result.get("score")
            reason = result.get("reason", "")
            conf   = result.get("confidence")
            valid = (0, 0.5, 1, -1, 0.0, 1.0, -1.0)
            if score not in valid:
                raise Exception(f"score 值非法: {score}")
            score = float(score)
            if not is_subjective and score == 0.5:
                score = 0.0
            try:
                conf = max(0, min(100, int(round(float(conf)))))
            except (TypeError, ValueError):
                conf = None
            return {"score": score, "confidence": conf, "reason": str(reason)}

        except Exception as e:
            if attempt < MAX_RETRIES - 1:
                time.sleep((attempt + 1) * 2)
            else:
                return {"score": None, "confidence": None, "reason": f"ERROR: {e}"}
    return {"score": None, "confidence": None, "reason": "ERROR: 未知错误"}


def process_row(args) -> dict:
    row_idx, row_values, col_idx = args
    try:
        q_type = str(row_values[col_idx[COL_QUESTION_TYPE]] or "") if COL_QUESTION_TYPE in col_idx else ""
        is_subjective = any(x in q_type for x in ["解", "写", "作"])
        prefix = str(row_values[col_idx[COL_IMG_PREFIX]] or "").strip()
        path   = str(row_values[col_idx[COL_IMG_PATH]]   or "").strip()
        if not prefix or not path:
            return {"row": row_idx, "score": None, "confidence": None, "reason": "ERROR: 缺少图片URL"}
        url = build_url(prefix, path)
        raw_ans = row_values[col_idx[COL_CORRECT_ANS]]
        correct = clean_correct_answer(str(raw_ans)) if raw_ans else "(无正确答案)"
        question_slot = str(row_values[col_idx[COL_QUESTION_SLOT]] or "").strip() if COL_QUESTION_SLOT in col_idx else ""
        img_data, _ = download_image(url)
        if img_data is not None:
            img_b64 = base64.b64encode(compress_image(img_data)).decode()
            result = call_api(correct, is_subjective=is_subjective, image_b64=img_b64, question_slot=question_slot)
        else:
            result = call_api(correct, is_subjective=is_subjective, image_url=url, question_slot=question_slot)
        result["row"] = row_idx
        result["q_type"] = q_type
        return result
    except Exception as e:
        return {"row": row_idx, "score": None, "confidence": None, "reason": f"ERROR: {e}"}


def main():
    print(f"读取: {INPUT_FILE}")
    wb = openpyxl.load_workbook(INPUT_FILE)
    ws = wb.active
    headers = {}
    col_idx = {}
    for excel_col, cell in enumerate(ws[1], 1):
        name = cell.value
        if name:
            key = str(name).strip()
            headers[key] = excel_col
            col_idx[key] = excel_col - 1
    print(f"表格共 {len(headers)} 列: {list(headers.keys())}\n")

    if COL_CORRECT_ANS not in headers:
        if "正确答案" in headers:
            col_idx[COL_CORRECT_ANS] = col_idx["正确答案"]
            headers[COL_CORRECT_ANS] = headers["正确答案"]
        else:
            print("错误：找不到正确答案列")
            return
    required = [COL_IMG_PREFIX, COL_IMG_PATH]
    if any(c not in headers for c in required):
        print(f"错误：找不到必需列 {required}")
        return

    def get_or_create_col(name):
        if name in headers:
            return headers[name]
        c = ws.max_column + 1
        ws.cell(row=1, column=c).value = name
        headers[name] = c
        return c
    ai_score_col = get_or_create_col(COL_AI_SCORE)
    ai_conf_col  = get_or_create_col(COL_AI_CONFIDENCE)
    ai_reason_col= get_or_create_col(COL_AI_REASON)

    all_rows = list(ws.iter_rows(min_row=2, values_only=True))
    if MAX_ROWS:
        all_rows = all_rows[:MAX_ROWS]
    todo, skipped = [], 0
    for i, row in enumerate(all_rows, start=2):
        if ws.cell(row=i, column=ai_score_col).value not in (None, ""):
            skipped += 1
        else:
            todo.append((i, row, col_idx))

    total = len(todo)
    print(f"共 {len(all_rows)} 行，已有结果 {skipped} 行，本次处理 {total} 行")
    print(f"模型: {VOLC_MODEL}  线程: {MAX_WORKERS}  并发: {MAX_CONCURRENT}\n")

    if total == 0:
        print("没有需要处理的行，退出。")
        return

    results = {}
    done, t0 = 0, time.time()
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        future_map = {pool.submit(process_row, args): args[0] for args in todo}
        for future in as_completed(future_map):
            row_idx = future_map[future]
            try:
                res = future.result()
            except Exception as e:
                res = {"row": row_idx, "score": None, "confidence": None, "reason": f"ERROR: {e}"}
            results[row_idx] = res
            done += 1
            elapsed = time.time() - t0
            rate = done / elapsed if elapsed else 0
            eta = (total - done) / rate if rate else 0
            score_str = str(res["score"]) if res["score"] is not None else "ERROR"
            conf_str = str(res.get("confidence", "?"))
            q_label = "主观" if any(x in str(res.get("q_type", "")) for x in ["解","写","作"]) else "客观"
            print(f"[{done}/{total}] 行{row_idx} [{q_label}]: score={score_str} conf={conf_str} | {str(res.get('reason',''))[:80]}")
            if done % 10 == 0 or done == total:
                print(f"  >> 进度 {done*100//total}% | 速度 {rate:.1f}行/s | 预计剩余 {eta:.0f}s")

    print("\n写入结果...")
    for i, (row_idx, res) in enumerate(sorted(results.items(), key=lambda x: x[0])):
        ws.cell(row=row_idx, column=ai_score_col).value = res.get("score")
        ws.cell(row=row_idx, column=ai_conf_col).value = res.get("confidence")
        ws.cell(row=row_idx, column=ai_reason_col).value = sanitize_for_excel(res.get("reason", ""))
        if (i + 1) % 50 == 0 or i + 1 == len(results):
            wb.save(OUTPUT_FILE)
            print(f"  已存盘 {i+1}/{len(results)} 行")
    print(f"已保存: {OUTPUT_FILE}")

    from collections import Counter
    scores = [r["score"] for r in results.values() if r["score"] is not None]
    errors = [r for r in results.values() if r["score"] is None]
    confs = [r["confidence"] for r in results.values() if r.get("confidence") is not None]
    print("\n本次批改分布:")
    for k, v in sorted(Counter(scores).items(), key=lambda x: str(x[0])):
        print(f"  {k}: {v}条")
    if errors:
        print(f"  ERROR: {len(errors)}条")
    if confs:
        print(f"置信度: 均值={sum(confs)/len(confs):.1f} | 最低={min(confs)} | 最高={max(confs)}")


if __name__ == "__main__":
    main()
