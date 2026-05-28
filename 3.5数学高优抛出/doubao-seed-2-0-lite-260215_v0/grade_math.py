"""
数学作业 AI 批改脚本 — 豆包 2.0 Seed（火山方舟 Responses API）
输入:  sample_clean.xlsx（由 clean_answers.py 生成，已过滤空答案）
输出:  sample_graded.xlsx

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

# 火山方舟 API（标准路径，支持多模态图片理解）
# ⚠️ Coding Plan 的 /api/coding/v3/ 路径不支持图片，必须用标准路径
VOLC_API_URL = os.getenv("VOLC_API_URL") or "https://ark.cn-beijing.volces.com/api/v3/responses"
VOLC_API_KEY = os.getenv("VOLC_API_KEY") or "cd24a06c-4822-4100-a241-80681e6577db"
# ⚠️ 在火山方舟控制台 → 模型推理 → 我的接入点，创建一个支持视觉的接入点，把接入点ID填在这里
# 支持视觉的模型：doubao-seed-2-0-pro-260215 / doubao-vision-pro-32k 等
VOLC_MODEL   = os.getenv("VOLC_MODEL")   or "doubao-seed-2-0-lite-260215"

MAX_ROWS     = None   # 测试时改为小数字，全量跑设 None
MAX_WORKERS  = 15   # 线程池大小
MAX_CONCURRENT = 8  # 同时进行的 API 请求数（行业常见 5–20），遇 429 可改小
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


def call_api(correct_answer: str, is_jieda: bool = True,
             *, image_url: str = "", image_b64: str = "", question_slot: str = "") -> dict:
    """
    调用豆包 Responses API，返回 {"score": float, "confidence": int, "reason": str}
    图片传递方式：优先用 image_url（公网URL），备选 image_b64（base64）
    """
    if is_jieda:
        score_rules = """- 1   全对：学生答案与正确答案完全一致（允许书写格式差异，数学结果相同即可）
- 0.5 半对：答案部分正确（如多问题只答对一部分，或有小误差但主体正确）
- 0   错误：答案错误、未作答、未看到作答、或与正确答案无关（能看清图片但答案不对/没写，一律给0）
- -1  拒批：仅当图片模糊/无法辨认/极端不确定无法判断时使用（不确定才拒批，未看到作答不是拒批）"""
        score_options = "1 或 0.5 或 0 或 -1"
    else:
        score_rules = """- 1   全对：学生答案与正确答案完全一致（允许书写格式差异，数学结果相同即可）
- 0   错误：答案错误、未作答、未看到作答、部分正确也算错误（填空题无半对；能看清但没写/写错，给0）
- -1  拒批：仅当图片模糊/无法辨认/极端不确定无法判断时使用（不确定才拒批，未看到作答不是拒批）
注意：此题为填空题，只有全对(1)和错误(0)，不存在半对，禁止输出0.5"""
        score_options = "1 或 0 或 -1"

    slot_hint = ""
    if question_slot and str(question_slot).strip():
        slot_hint = f"""
【题空定位】图片中可能有多道题目，请按从上至下、从左至右的顺序数题空。本题是第 {question_slot} 个题空，请只批改该题空的作答，忽略其他题空。"""

    prompt = f"""你是一位数学老师，正在批改学生的数学作业。

【正确答案】
{correct_answer}
{slot_hint}

【评分说明】
只看答案结果是否正确，不评解题过程。

【评分档位】
{score_rules}

【置信度说明】
confidence 表示你对本次判断的把握程度（0-100整数）：
- 90-100：图片清晰、答案对比明确，非常确定
- 70-89 ：基本确定，但存在轻微不确定因素（如字迹略潦草）
- 50-69 ：有一定把握，但图片或答案存在歧义
- 0-49  ：把握很低，建议人工复核（此时应考虑给 -1 拒批）

只返回 JSON，不要输出其他内容：
{{"score": <{score_options}>, "confidence": <0到100的整数>, "reason": "<简短中文说明，不超过100字>"}}"""

    # 优先公网URL，备选base64 data-url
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
            # 信号量限制并发数，最多 MAX_CONCURRENT 个请求同时进行
            with _api_sem:
                resp = requests.post(VOLC_API_URL, headers=headers, json=payload, timeout=120)

            # 安全解析 JSON（空响应 / 非 JSON 都不崩溃）
            try:
                data = resp.json()
            except Exception:
                body = resp.text or (resp.content[:500].decode("utf-8", errors="replace") if resp.content else "（空）")
                raise Exception(f"HTTP {resp.status_code}，响应非JSON: {body[:400]}")

            if not resp.ok:
                msg = (data.get("error", {}) or {}).get("message") or resp.text
                # 限流时延长等待后重试（等待 10/20/30 秒）
                if "flow control" in str(msg).lower() or resp.status_code == 429:
                    wait = (attempt + 1) * 10
                    print(f"    [限流] 等待 {wait}s 后重试...")
                    if attempt < MAX_RETRIES - 1:
                        time.sleep(wait)
                        continue
                raise Exception(f"HTTP {resp.status_code}: {msg}")

            # ── 提取最终回答文本 ──────────────────────────────
            # seed-2-0-pro 是推理模型，output 结构：
            #   [{"type":"reasoning", "summary":[...]}, {"type":"message","content":[...]}]
            # 必须取 type=="message" 的那一段，不能取推理链
            text = ""
            output = data.get("output") or data.get("outputs") or []

            # 优先：找 type=="message" 的输出块
            if isinstance(output, list):
                for block in output:
                    if isinstance(block, dict) and block.get("type") == "message":
                        for part in block.get("content", []):
                            if isinstance(part, dict) and part.get("type") in ("output_text", "text"):
                                text = str(part.get("text", "")).strip()
                                break
                        if text:
                            break

            # 兜底：旧格式 choices[0].message.content
            if not text and data.get("choices"):
                try:
                    text = data["choices"][0]["message"]["content"].strip()
                except Exception:
                    pass

            if not text:
                raise Exception(f"API 未返回文本内容，完整响应: {json.dumps(data, ensure_ascii=False)[:400]}")

            # 解析 JSON
            raw = text.strip()
            # 去掉可能的 ```json ... ``` 包裹
            m = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', raw, re.DOTALL)
            if m:
                raw = m.group(1)
            # 直接找 { ... }
            if not raw.startswith("{"):
                start = raw.find("{")
                end   = raw.rfind("}") + 1
                if start != -1 and end > start:
                    raw = raw[start:end]

            result = json.loads(raw)
            score  = result.get("score")
            reason = result.get("reason", "")
            conf   = result.get("confidence")

            # 校验分值
            valid = (0, 0.5, 1, -1, 0.0, 1.0, -1.0)
            if score not in valid:
                raise Exception(f"score 值非法: {score}")

            score = float(score)
            # 填空题安全兜底：即使模型给了0.5也强制降为0
            if not is_jieda and score == 0.5:
                score = 0.0

            # 校验置信度（整数 0-100）
            try:
                conf = int(round(float(conf)))
                conf = max(0, min(100, conf))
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

        # 优先用 URL 直传（豆包 API 会自行拉取），本地下载失败时也能跑
        img_data, dl_err = download_image(url)
        if img_data is not None:
            img_compressed = compress_image(img_data)
            img_b64 = base64.b64encode(img_compressed).decode()
            result = call_api(correct, is_jieda=is_jieda, image_b64=img_b64, question_slot=question_slot)
        else:
            # 本地下载失败，直接传 URL 让 API 拉取（API 服务器网络可能可访问 OSS）
            result = call_api(correct, is_jieda=is_jieda, image_url=url, question_slot=question_slot)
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
    print(f"模型: {VOLC_MODEL}  线程: {MAX_WORKERS}  并发请求: {MAX_CONCURRENT}")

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
