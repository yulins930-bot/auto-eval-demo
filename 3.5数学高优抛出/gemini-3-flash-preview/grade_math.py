"""
数学作业 AI 批改脚本 — Google Gemini API
输入:  sample_clean.xlsx（由 clean_answers.py 生成，已过滤空答案）
输出:  sample_graded.xlsx

依赖: pip install google-genai  （或 google-generativeai 作为备选）
环境: 设置 GEMINI_API_KEY 或在本文件顶部填写

评分规则（以答案结果为准，不评过程）:
  解答题（批改类型含"解"）: 1.0 全对 / 0.5 半对 / 0.0 错误 / -1.0 拒批
  填空题（其他）:           1.0 全对 /           0.0 错误 / -1.0 拒批（无0.5档）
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

# Google Gemini API（需 pip install google-genai）
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or "AIzaSyDTKuThkb34K8YQYDykVMjwfDOal4opSHs"   # 留空则从环境变量读取
GEMINI_MODEL   = os.getenv("GEMINI_MODEL")   or "gemini-3-flash-preview"  # 支持视觉：gemini-2.0-flash / gemini-1.5-flash / gemini-1.5-pro

MAX_ROWS     = 200   # 测试时改为小数字，全量跑设 None
MAX_WORKERS  = 15   # 线程池大小
MAX_CONCURRENT = 8  # 同时进行的 API 请求数，遇 429 可改小
_api_sem = Semaphore(MAX_CONCURRENT)
MAX_RETRIES  = 3      # 单题最大重试次数

# 图片压缩（数学手写图建议保留细节）
IMG_MAX_SIZE = (1536, 1536)
IMG_QUALITY  = 85

# 输出列名
COL_AI_SCORE      = "ai_score"
COL_AI_CONFIDENCE = "ai_confidence"   # 置信度 0-100
COL_AI_REASON     = "ai_reason"

# 题型列名（按列名查找，不硬编码位置）
COL_QUESTION_TYPE = "批改类型"   # 含"解" → 解答题；其他 → 填空题

# 其他关键列名（按列名查找）
COL_CORRECT_ANS = "正确答案_clean"   # clean_answers.py 生成的清洗列；回退到"正确答案"
COL_IMG_PREFIX  = "切图前缀"
COL_IMG_PATH    = "切图"
COL_QUESTION_SLOT = "题空号"   # 题空号：图片中可能有多题，从上至下、从左至右数，此为第几个题空
# ══════════════════════════════════════════════════════════


def sanitize_for_excel(s: str) -> str:
    """移除 Excel 不允许的控制字符，避免 IllegalCharacterError"""
    if not s:
        return ""
    s = str(s)
    # 移除控制字符 \x00-\x08 \x0b \x0c \x0e-\x1f \x7f（openpyxl 不允许）
    return "".join(c for c in s if ord(c) >= 32 and ord(c) != 127)


def clean_correct_answer(raw: str) -> str:
    """将正确答案从各种格式（ifly-latex / HTML img / 纯文本）还原为可读文本"""
    if not raw:
        return ""
    from urllib.parse import unquote
    s = str(raw)

    # 格式1：ifly-latex-begin ... ifly-latex-end
    s = re.sub(r'ifly-latex-begin\s*(.*?)\s*ifly-latex-end', r'$\1$', s)
    s = s.replace("ifly-latex-begin", "").replace("ifly-latex-end", "")
    s = s.replace(r"\enter", " ")   # 换行符 → 空格（保持单行可读）

    # 格式2：HTML <img> 标签，提取 data-latex 属性（URL 解码后直接展开，不加 $...$）
    def _extract_latex(m):
        attr = m.group(0)
        dl = re.search(r'data-latex="([^"]*)"', attr)
        if dl:
            return unquote(dl.group(1))
        return ""
    s = re.sub(r'<img[^>]+/?\s*>', _extract_latex, s, flags=re.DOTALL)

    # 清理残余 HTML 标签 & 实体
    s = re.sub(r'<[^>]+>', '', s)
    s = re.sub(r'&[a-zA-Z#0-9]+;', ' ', s)

    # 常见 LaTeX 命令 → Unicode，让人和模型都更直观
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
        (r'\\,|\\;|\\:',''),   # LaTeX 空格命令 → 删除
        (r'\\quad|\\qquad', ' '),
        (r'\\left|\\right', ''),  # 括号尺寸命令 → 删除
    ]
    for pat, repl in _LATEX_UNICODE:
        s = re.sub(pat, repl, s)

    # 清理 $...$（把数学公式标记去掉，保留内容）
    s = re.sub(r'\$([^$]*)\$', r'\1', s)

    # 合并多余空白
    s = re.sub(r'[ \t]{2,}', ' ', s)
    s = re.sub(r'\n{3,}', '\n\n', s)

    return s.strip()


def build_url(prefix: str, path: str) -> str:
    """合并切图前缀和切图路径，保证不出现双斜杠"""
    prefix = prefix.strip().rstrip("/")
    path   = path.strip().lstrip("/")
    return f"{prefix}/{path}"


def download_image(url: str, timeout=20, retries=3) -> tuple[bytes, str]:
    """
    下载图片。
    返回 (image_bytes, "") 表示成功；
    返回 (None, error_msg) 表示失败。
    同时验证返回内容确实是图片（content-type 或魔术字节）。
    """
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0"}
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

            # 验证是图片：content-type 或魔术字节
            is_img_ct    = ct.startswith("image/")
            magic        = data[:4] if len(data) >= 4 else b""
            is_img_magic = (
                magic[:3] == b"\xff\xd8\xff"   # JPEG
                or magic == b"\x89PNG"          # PNG
                or magic[:4] == b"GIF8"         # GIF
                or magic[:4] == b"RIFF"         # WebP
            )
            if not is_img_ct and not is_img_magic:
                # OSS 返回 XML 错误页
                if b"<Error>" in data[:500] or b"<?xml" in data[:100]:
                    msg = "OSS 链接失效"
                    if b"NoSuchKey" in data[:500]:
                        msg = "OSS NoSuchKey（资源不存在）"
                    elif b"AccessDenied" in data[:500]:
                        msg = "OSS AccessDenied（无权限）"
                    return None, msg
                return None, f"下载内容非图片（Content-Type={ct}）"

            return data, ""
        except Exception as e:
            if attempt < retries - 1:
                time.sleep(1)
            else:
                return None, f"下载异常: {e}"
    return None, "下载失败（超出重试次数）"


def compress_image(data: bytes) -> bytes:
    """
    压缩图片到指定尺寸/质量，统一转为 JPEG。
    失败时抛异常（不静默返回坏数据）。
    """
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


def _parse_gemini_response(text: str, is_jieda: bool) -> dict:
    """从 Gemini 返回文本中解析 JSON，提取 score/confidence/reason"""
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
    valid_scores = (0, 0.5, 1, -1, 0.0, 1.0, -1.0)
    if score not in valid_scores:
        raise ValueError(f"score 值非法: {score}")
    score = float(score)
    if not is_jieda and score == 0.5:
        score = 0.0
    try:
        conf = max(0, min(100, int(round(float(conf)))))
    except (TypeError, ValueError):
        conf = None
    return {"score": score, "confidence": conf, "reason": str(reason)}


def call_api(correct_answer: str, is_jieda: bool = True,
             *, image_bytes: bytes = b"", question_slot: str = "") -> dict:
    """
    调用 Gemini 多模态 API，返回 {"score": float, "confidence": int, "reason": str}
    图片必须以 bytes 传入（Gemini 不支持 URL 拉取）
    """
    key = GEMINI_API_KEY or os.environ.get("GEMINI_API_KEY", "")
    if not key:
        return {"score": None, "confidence": None, "reason": "ERROR: 未设置 GEMINI_API_KEY"}

    slot_ref = f"（位置辅助：从上至下从左至右约第 {question_slot} 个题空）" \
               if question_slot and str(question_slot).strip() else ""

    if is_jieda:
        score_lines = (
            "- 1   全对：答案结果与标准答案一致（数学等价即可，书写格式不限）\n"
            "- 0.5 半对：题目明确包含多个子问，学生只答对其中部分；单问题不给0.5\n"
            "- 0   错误：答案错误、未作答、题空为空\n"
            "- -1  拒批：图片本身严重模糊/残缺，根本无法辨认内容（学生未作答≠拒批）"
        )
        score_options = "1 或 0.5 或 0 或 -1"
    else:
        score_lines = (
            "- 1   全对：答案结果与标准答案一致（数学等价即可，书写格式不限）\n"
            "- 0   错误：答案错误、未作答、题空为空（填空题无半对）\n"
            "- -1  拒批：图片本身严重模糊/残缺，根本无法辨认内容（学生未作答≠拒批）"
        )
        score_options = "1 或 0 或 -1"

    prompt = f"""你是一名数学阅卷员，判断学生手写作答是否与标准答案一致。

【标准答案】{correct_answer}

【定位】图中可能有多题，请找到与标准答案对应的那道题{slot_ref}，只批改该题空，忽略其他题目。

【评分】只看答案结果，不评解题过程。
{score_lines}

【置信度】confidence 反映你对"定位是否准确"和"判断是否正确"的综合把握：
- 只有图片清晰、定位明确、答案对比无歧义时才给 95+
- 字迹潦草、定位有疑问、或答案存在歧义时，应给 70-90
- 严重不确定时给低分并考虑拒批

返回 JSON，不输出其他内容：
{{"score": <{score_options}>, "confidence": <整数0-100>, "reason": "<一句话说明>"}}"""

    for attempt in range(MAX_RETRIES):
        try:
            with _api_sem:
                # 优先使用新 SDK google.genai
                try:
                    from google import genai as genai_new
                    from google.genai import types
                    client = genai_new.Client(api_key=key)
                    img_part = types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg")
                    contents = [img_part, prompt]
                    response = client.models.generate_content(
                        model=GEMINI_MODEL,
                        contents=contents,
                    )
                    text = response.text if hasattr(response, "text") and response.text else str(response)
                except ImportError:
                    # 回退到旧版 google.generativeai
                    import warnings
                    with warnings.catch_warnings(action="ignore", category=FutureWarning):
                        import google.generativeai as genai
                    genai.configure(api_key=key)
                    model_obj = genai.GenerativeModel(GEMINI_MODEL)
                    # 旧 SDK 接受 PIL 或 dict；这里用 inline_data
                    contents = [
                        {"mime_type": "image/jpeg", "data": base64.b64encode(image_bytes).decode()},
                        prompt,
                    ]
                    response = model_obj.generate_content(contents)
                    text = response.text if hasattr(response, "text") else str(response)

            if not text or not text.strip():
                raise Exception("Gemini 未返回文本内容")

            return _parse_gemini_response(text, is_jieda)

        except Exception as e:
            err_str = str(e).lower()
            if "429" in err_str or "quota" in err_str or "rate" in err_str:
                wait = (attempt + 1) * 10
                print(f"    [限流] 等待 {wait}s 后重试...")
                if attempt < MAX_RETRIES - 1:
                    time.sleep(wait)
                    continue
            if attempt < MAX_RETRIES - 1:
                time.sleep((attempt + 1) * 2)
            else:
                return {"score": None, "confidence": None, "reason": f"ERROR: {e}"}

    return {"score": None, "confidence": None, "reason": "ERROR: 未知错误"}


def process_row(args) -> dict:
    """处理单行：下载图片 → 调用 API → 返回结果"""
    row_idx, row_values, col_idx = args
    # col_idx: {"批改类型": i, "正确答案": j, "切图前缀": k, "切图": l}

    try:
        # 判断题型：批改类型含"解" → 解答题（允许0.5），否则 → 填空题
        q_type   = str(row_values[col_idx[COL_QUESTION_TYPE]] or "") if COL_QUESTION_TYPE in col_idx else ""
        is_jieda = "解" in q_type

        prefix = str(row_values[col_idx[COL_IMG_PREFIX]] or "").strip()
        path   = str(row_values[col_idx[COL_IMG_PATH]]   or "").strip()
        if not prefix or not path:
            return {"row": row_idx, "score": None, "confidence": None, "reason": "ERROR: 缺少图片URL"}

        url = build_url(prefix, path)

        raw_ans = row_values[col_idx[COL_CORRECT_ANS]]
        correct  = clean_correct_answer(str(raw_ans)) if raw_ans else "(无正确答案)"

        question_slot = ""
        if COL_QUESTION_SLOT in col_idx:
            question_slot = str(row_values[col_idx[COL_QUESTION_SLOT]] or "").strip()

        # Gemini 需要图片 bytes，下载失败则无法批改
        img_data, dl_err = download_image(url)
        if img_data is None:
            return {"row": row_idx, "score": None, "confidence": None, "reason": f"ERROR: 图片下载失败 {dl_err}"}
        img_compressed = compress_image(img_data)
        result = call_api(correct, is_jieda=is_jieda, image_bytes=img_compressed, question_slot=question_slot)
        result["row"]    = row_idx
        result["q_type"] = q_type
        return result

    except Exception as e:
        return {"row": row_idx, "score": None, "confidence": None, "reason": f"ERROR: {e}"}


def main():
    print(f"读取: {INPUT_FILE}")
    wb = openpyxl.load_workbook(INPUT_FILE)
    ws = wb.active

    # ── 按列名建索引（strip 掉前后空格，兼容「 切图前缀」等）──
    headers = {}
    col_idx = {}
    for excel_col, cell in enumerate(ws[1], 1):
        name = cell.value
        if name:
            key = str(name).strip()
            headers[key] = excel_col
            col_idx[key] = excel_col - 1

    # 打印所有列名，方便核对
    print(f"表格共 {len(headers)} 列: {list(headers.keys())}\n")

    # 正确答案列：优先用 _clean，没有就回退到原始列
    if COL_CORRECT_ANS not in headers:
        fallback = "正确答案"
        if fallback in headers:
            print(f"[警告] 找不到「{COL_CORRECT_ANS}」，回退到「{fallback}」")
            col_idx[COL_CORRECT_ANS] = col_idx[fallback]
            headers[COL_CORRECT_ANS] = headers[fallback]
        else:
            print(f"错误：找不到正确答案列（{COL_CORRECT_ANS} / {fallback}）")
            return

    # 检查其余必需列
    required = [COL_IMG_PREFIX, COL_IMG_PATH]
    missing  = [c for c in required if c not in headers]
    if missing:
        print(f"错误：找不到必需列 {missing}，请核对上方列名后修改脚本顶部的 COL_* 配置")
        return
    if COL_QUESTION_TYPE not in headers:
        print(f"警告：找不到「{COL_QUESTION_TYPE}」列（上方列名中没有），所有题目将按解答题处理（允许0.5）")
    if COL_QUESTION_SLOT not in headers:
        print(f"提示：找不到「{COL_QUESTION_SLOT}」列，prompt 中不包含题空定位说明（多题图片时可能无法精确定位）")

    # ── 找或创建输出列（顺序：ai_score → ai_confidence → ai_reason）──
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

    # ── 收集待处理行（断点续跑：已有 ai_score 的跳过）──────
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
    key = GEMINI_API_KEY or os.environ.get("GEMINI_API_KEY", "")
    if not key:
        print("错误：未设置 GEMINI_API_KEY，请在脚本顶部或环境变量中配置")
        return
    print(f"模型: {GEMINI_MODEL}  线程: {MAX_WORKERS}  并发请求: {MAX_CONCURRENT}")

    # 打印前3条完整图片URL，方便手动验证是否可访问
    print("\n── 前3条图片URL（可手动打开验证）──")
    for _, row, cidx in todo[:3]:
        pre  = str(row[cidx.get(COL_IMG_PREFIX, 26)] or "").strip()
        pth  = str(row[cidx.get(COL_IMG_PATH,   27)] or "").strip()
        print(f"  {build_url(pre, pth)}")
    print()

    if total == 0:
        print("没有需要处理的行，退出。")
        return

    # ── 并发跑批 ──────────────────────────────────────────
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
            eta  = (total - done) / rate if rate else 0

            score_str = str(res["score"]) if res["score"] is not None else "ERROR"
            conf_str  = str(res.get("confidence", "?"))
            q_label   = "解答" if "解" in str(res.get("q_type", "")) else "填空"
            reason_preview = str(res.get("reason", ""))[:120]
            print(f"[{done}/{total}] 行{row_idx} [{q_label}]: score={score_str} conf={conf_str} | {reason_preview}")

            if done % 10 == 0 or done == total:
                print(f"  >> 进度 {done*100//total}% | 速度 {rate:.1f}行/s | 预计剩余 {eta:.0f}s")

    # ── 写回 Excel（每 50 行存盘一次，崩溃不丢已写数据）────────────────
    print("\n写入结果...")
    sorted_rows = sorted(results.items(), key=lambda x: x[0])
    for i, (row_idx, res) in enumerate(sorted_rows):
        try:
            ws.cell(row=row_idx, column=ai_score_col).value  = res.get("score")
            ws.cell(row=row_idx, column=ai_conf_col).value   = res.get("confidence")
            ws.cell(row=row_idx, column=ai_reason_col).value = sanitize_for_excel(res.get("reason", ""))
        except Exception as e:
            print(f"  [警告] 行{row_idx} 写入异常: {e}，已用安全值替代")
            ws.cell(row=row_idx, column=ai_score_col).value  = res.get("score")
            ws.cell(row=row_idx, column=ai_conf_col).value   = res.get("confidence")
            ws.cell(row=row_idx, column=ai_reason_col).value = sanitize_for_excel(str(res.get("reason", ""))[:500]) or "(内容含非法字符已过滤)"
        if (i + 1) % 50 == 0 or i + 1 == len(results):
            wb.save(OUTPUT_FILE)
            print(f"  已存盘 {i+1}/{len(results)} 行")
    print(f"已保存: {OUTPUT_FILE}")

    # ── 统计 ──────────────────────────────────────────────
    from collections import Counter
    scores = [r["score"] for r in results.values() if r["score"] is not None]
    errors = [r for r in results.values() if r["score"] is None]
    confs  = [r["confidence"] for r in results.values() if r.get("confidence") is not None]
    print("\n本次批改分布:")
    for k, v in sorted(Counter(scores).items(), key=lambda x: str(x[0])):
        print(f"  {k}: {v}条")
    if errors:
        print(f"  ERROR: {len(errors)}条")
    if confs:
        print(f"\n置信度统计: 均值={sum(confs)/len(confs):.1f} | 最低={min(confs)} | 最高={max(confs)}")


if __name__ == "__main__":
    main()
