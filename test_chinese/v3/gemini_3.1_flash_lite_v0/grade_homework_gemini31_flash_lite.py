"""
==========================================
中文作业批改脚本 - Gemini 3.1 Flash Lite（预览版）
==========================================

功能说明：
---------
本脚本使用 Google Gemini 3.1 Flash Lite（预览）API 自动批改小学生中文作业。
采用两阶段策略：
  阶段一：模型纯识别（不做判对错）
  阶段二：Python 程序逐字比对生成 a/b/c 判断

主要功能包括：
1. 从 Excel 文件中读取学生手写汉字图片
2. 使用 Gemini 3.1 Flash Lite（预览）识别手写内容
3. 程序端逐字比对标准答案，生成判断结果
4. 将判断结果写入 Excel 文件

输入要求：
---------
Excel 文件必须包含以下列：
- image: 包含学生手写作业图片（嵌入在单元格中）
- 正确答案: 标准答案（1-8个汉字）
- judge: 用于写入判断结果的列（脚本会自动创建）

依赖包：
-------
- openpyxl: Excel文件处理
- google-genai: Google Gemini API客户端
- Pillow: 图片处理

作者：研发团队
日期：2024
版本：v1.0 (Gemini 3.1 Flash Lite Preview) - 两阶段策略
"""

import openpyxl
from openpyxl.drawing.image import Image
import base64
import io
import os
import shutil
import time
from google import genai
import json
from PIL import Image as PILImage
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock

# Configuration
EXCEL_FILE = 'sample.xlsx'
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY') or 'AIzaSyDTKuThkb34K8YQYDykVMjwfDOal4opSHs'
# 与 google-genai 调用一致，改模型时只改此处
GEMINI_MODEL_NAME = 'gemini-3.1-flash-lite-preview'

MAX_ROWS = None
MAX_WORKERS = 10

IMAGE_MAX_SIZE = (1536, 1536)
IMAGE_QUALITY = 90


def extract_image_from_cell(ws, row, col):
    """Extract embedded image from Excel cell"""
    target_row = row - 1
    target_col = col - 1

    for img in ws._images:
        try:
            img_row = img.anchor._from.row
            img_col = img.anchor._from.col

            if img_row == target_row and img_col == target_col:
                try:
                    img_data = img._data()
                    if img_data:
                        return img_data
                except Exception as e1:
                    try:
                        wb = ws.parent
                        if hasattr(wb, '_archive') and wb._archive:
                            if hasattr(img, 'path') and img.path:
                                img_path = img.path.lstrip('/')
                                img_data = wb._archive.read(img_path)
                                if img_data:
                                    return img_data
                    except Exception as e2:
                        print(f"    Warning: Error extracting image data: {e1}, {e2}")
        except Exception as e:
            print(f"    Warning: Error extracting image: {e}")
            continue

    return None


def compress_image(image_data, max_size=IMAGE_MAX_SIZE, quality=IMAGE_QUALITY):
    """Compress and resize image to reduce file size for API calls."""
    try:
        from io import BytesIO
        img = PILImage.open(BytesIO(image_data))
        original_size = img.size

        if img.mode in ('RGBA', 'LA', 'P'):
            background = PILImage.new('RGB', img.size, (255, 255, 255))
            if img.mode == 'P':
                img = img.convert('RGBA')
            background.paste(img, mask=img.split()[-1] if img.mode in ('RGBA', 'LA') else None)
            img = background
        elif img.mode != 'RGB':
            img = img.convert('RGB')

        if max_size is not None and (img.size[0] > max_size[0] or img.size[1] > max_size[1]):
            img.thumbnail(max_size, PILImage.Resampling.LANCZOS)
            resized = True
        else:
            resized = False

        output = BytesIO()
        img.save(output, format='JPEG', quality=quality, optimize=True)
        compressed_data = output.getvalue()

        compression_ratio = len(image_data) / len(compressed_data) if len(compressed_data) > 0 else 1
        if resized:
            print(f"    Image: {original_size} -> {img.size}, quality={quality}, ratio={compression_ratio:.1f}x")
        else:
            print(f"    Image: {original_size} (no resize), quality={quality}, ratio={compression_ratio:.1f}x")

        return compressed_data
    except Exception as e:
        print(f"    Warning: Image compression failed: {e}, using original")
        return image_data


def image_to_base64(image_data):
    """Convert image data to base64 string for API"""
    compressed_data = compress_image(image_data, max_size=IMAGE_MAX_SIZE, quality=IMAGE_QUALITY)
    return base64.b64encode(compressed_data).decode('utf-8')


# ────────────────────────────────────────────
# 阶段一：Gemini 3.1 Flash Lite（预览）纯识别
# ────────────────────────────────────────────
def call_gemini_api(image_base64, correct_answer, num_chars=2, max_retries=5, timeout=180):
    """
    阶段一：调用 Gemini 3.1 Flash Lite（预览）进行纯识别（不做判对错）。
    返回模型的原始识别结果 dict（含 results 数组），或 error dict。
    """
    import json as json_module

    client = genai.Client(api_key=GEMINI_API_KEY)

    correct_chars = list(correct_answer.replace(' ', ''))
    if len(correct_chars) != num_chars:
        return {
            "error": "OCR_FAILED",
            "reason": f"正确答案字符数({len(correct_chars)})与预期({num_chars})不匹配"
        }

    # ── 阶段一 Prompt：纯识别，禁止判对错 ──
    prompt_template = """你是一款手写汉字图像识别引擎。你的唯一任务是：从图片中逐字识别学生手写的汉字，如实报告你看到的内容。

### 关键规则（必须遵守）
1. 只看学生手写笔迹，完全忽略印刷文字、题号、题目、下划线、作答框线、拼音提示等一切非手写内容。
2. 按书写顺序从左到右逐字识别，总共应识别 {{num_chars}} 个字。
3. 对每个位置，报告你实际看到的那个字。
4. 如果某个位置的字迹模糊、连笔严重、结构不完整、无法确定是哪个字，必须将 is_uncertain 设为 true，observed_char 设为 null。绝对不允许猜测或脑补。
5. observed_char 只能是单个汉字或 null，不允许填写多个字、拼音、英文或其他内容。
6. confidence 是你对自己识别结果的视觉置信度，0-100 的整数。看得越清楚数值越高，模糊不清则给低值。
7. 下方提供的标准答案仅供你了解字数，禁止将标准答案当作识别结果直接填入。如果你看到的字与标准答案不同，必须如实报告你看到的字，不允许因为标准答案存在就把模糊字强行识别成标准答案。
8. 不要做任何正误判断，不要输出 judgment、reason 等字段，不要评价学生写得对不对。

### 输出格式
直接输出 JSON，不要添加 markdown 代码块，不要添加任何自然语言前缀或后缀。
结构如下：
{
  "results": [
    {
      "index": 1,
      "observed_char": "春",
      "is_uncertain": false,
      "confidence": 92,
      "note": null
    },
    {
      "index": 2,
      "observed_char": null,
      "is_uncertain": true,
      "confidence": 28,
      "note": "该字连笔严重，无法稳定识别"
    }
  ]
}

字段要求：
- index: 从 1 开始的整数序号
- observed_char: 单个汉字或 null
- is_uncertain: 布尔值 true/false
- confidence: 0-100 整数
- note: 简短说明（一句话以内）或 null

### 标准答案（仅供参考字数，禁止抄写）
{{standard_answer}}

### 需要识别的字数
{{num_chars}}"""

    prompt = (prompt_template
              .replace("{{standard_answer}}", correct_answer)
              .replace("{{num_chars}}", str(num_chars)))

    try:
        image_data = base64.b64decode(image_base64)
        PILImage.open(io.BytesIO(image_data))
    except Exception as e:
        return {
            "error": "ERROR",
            "explanation": f"图片解码失败: {str(e)}"
        }

    contents = [
        {'text': prompt},
        {'inline_data': {
            'mime_type': 'image/jpeg',
            'data': image_base64
        }}
    ]

    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model=GEMINI_MODEL_NAME,
                contents=contents,
                config={
                    'temperature': 0,
                    'max_output_tokens': 4096,
                    'response_mime_type': 'application/json',
                }
            )

            # ── 提取响应文本 ──
            result_text = _extract_gemini_response_text(response, json_module)

            if result_text is None or result_text == '':
                raise Exception(f"无法获取响应文本。响应类型: {type(response)}")

            # ── JSON 解析 ──
            result = _robust_json_parse(result_text)

            # ── 校验 confidence 字段 ──
            if "results" in result and isinstance(result["results"], list):
                for res in result["results"]:
                    res["confidence"] = _sanitize_confidence(res.get("confidence"))

            # ── Token 统计 ──
            try:
                usage = getattr(response, 'usage_metadata', None)
                if usage:
                    input_tokens = getattr(usage, 'prompt_token_count', None)
                    output_tokens = getattr(usage, 'candidates_token_count', None)
                    total_tokens = getattr(usage, 'total_token_count', None)
                    if input_tokens is not None or output_tokens is not None:
                        print(f"    Tokens: in={input_tokens or 'N/A'}, out={output_tokens or 'N/A'}, total={total_tokens or 'N/A'}")
                        result["_token_usage"] = {
                            "input": input_tokens,
                            "output": output_tokens,
                            "total": total_tokens,
                        }
            except Exception:
                pass

            return result

        except Exception as e:
            error_msg = str(e)
            if attempt < max_retries - 1:
                wait_time = (attempt + 1) * 2
                print(f"    Attempt {attempt + 1} failed: {error_msg}. Retrying in {wait_time}s...")
                time.sleep(wait_time)
            else:
                return {
                    "error": "ERROR",
                    "explanation": f"API调用失败（重试{max_retries}次后）: {error_msg}"
                }

    return {"error": "ERROR", "explanation": "API调用失败: 未知错误"}


def _extract_gemini_response_text(response, json_module):
    """从 Gemini 响应对象中鲁棒地提取文本。"""
    result_text = None

    if hasattr(response, 'text'):
        result_text = response.text

    if (result_text is None or result_text == '') and hasattr(response, 'candidates'):
        candidates = response.candidates
        if candidates and len(candidates) > 0:
            candidate = candidates[0]
            if hasattr(candidate, 'text') and candidate.text is not None:
                result_text = candidate.text
            elif hasattr(candidate, 'content') and candidate.content is not None:
                if hasattr(candidate.content, 'parts'):
                    parts = candidate.content.parts
                    if parts and len(parts) > 0 and hasattr(parts[0], 'text'):
                        result_text = parts[0].text
                if (result_text is None or result_text == '') and hasattr(candidate.content, 'model_dump'):
                    try:
                        content_dict = candidate.content.model_dump()
                        if isinstance(content_dict, dict) and 'parts' in content_dict:
                            for part in content_dict['parts']:
                                if isinstance(part, dict) and 'text' in part:
                                    result_text = part['text']
                                    break
                    except Exception:
                        pass

    if (result_text is None or result_text == '') and hasattr(response, 'parts'):
        parts = response.parts
        if parts and len(parts) > 0 and hasattr(parts[0], 'text'):
            result_text = parts[0].text

    if (result_text is None or result_text == '') and hasattr(response, 'parsed'):
        parsed = response.parsed
        if parsed is not None:
            if isinstance(parsed, str):
                result_text = parsed
            elif isinstance(parsed, dict):
                result_text = json_module.dumps(parsed, ensure_ascii=False)

    return result_text


# ────────────────────────────────────────────
# 辅助函数：鲁棒 JSON 解析
# ────────────────────────────────────────────
def _robust_json_parse(json_text):
    """从模型返回的文本中鲁棒地提取 JSON dict。"""
    import json as json_module
    import re

    try:
        return json_module.loads(json_text)
    except json_module.JSONDecodeError:
        pass

    md_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', json_text, re.DOTALL)
    if md_match:
        try:
            return json_module.loads(md_match.group(1))
        except json_module.JSONDecodeError:
            pass

    brace_count = 0
    start_idx = json_text.find('{')
    if start_idx != -1:
        for i in range(start_idx, len(json_text)):
            if json_text[i] == '{':
                brace_count += 1
            elif json_text[i] == '}':
                brace_count -= 1
                if brace_count == 0:
                    try:
                        return json_module.loads(json_text[start_idx:i + 1])
                    except json_module.JSONDecodeError:
                        break

    if start_idx != -1:
        partial = json_text[start_idx:]
        fixed = partial.rstrip().rstrip(',')
        open_brackets = fixed.count('[') - fixed.count(']')
        open_braces = fixed.count('{') - fixed.count('}')
        fixed += ']' * max(open_brackets, 0) + '}' * max(open_braces, 0)
        try:
            return json_module.loads(fixed)
        except json_module.JSONDecodeError:
            pass

        results_matches = re.findall(r'\{\s*"index"\s*:\s*\d+[^}]*\}', partial, re.DOTALL)
        if results_matches:
            partial_results = []
            for m in results_matches:
                try:
                    partial_results.append(json_module.loads(m))
                except json_module.JSONDecodeError:
                    pass
            if partial_results:
                return {"results": partial_results}

    return {
        "error": "OCR_FAILED",
        "reason": f"JSON解析失败: {json_text[:300]}"
    }


def _sanitize_confidence(val):
    """将 confidence 值规范化为 0-100 整数或 None。"""
    import re as _re
    if isinstance(val, (int, float)):
        c = int(round(float(val)))
    elif isinstance(val, str) and _re.match(r'^\d+\.?\d*$', val.strip()):
        try:
            c = int(round(float(val.strip())))
        except (ValueError, TypeError):
            return None
    else:
        return None
    return max(0, min(100, c))


# ────────────────────────────────────────────
# 阶段二：程序端逐字比对，生成 a/b/c 判断
# ────────────────────────────────────────────
def compare_and_judge(recognition_results, correct_answer, num_chars):
    """
    根据模型的纯识别结果与标准答案做逐字比对。

    返回列表，每个元素为 dict:
        {
            "index": int,
            "standard_char": str,
            "observed_char": str | None,
            "is_uncertain": bool,
            "confidence": int | None,
            "note": str | None,
            "judge": "a" | "b" | "c",
            "judge_reason": str
        }
    """
    correct_chars = list(correct_answer.replace(' ', ''))

    raw_list = recognition_results if isinstance(recognition_results, list) else []

    indexed_map = {}
    for item in raw_list:
        idx = item.get("index")
        if isinstance(idx, int) and 1 <= idx <= num_chars and idx not in indexed_map:
            indexed_map[idx] = item

    aligned = []
    for pos in range(1, num_chars + 1):
        if pos in indexed_map:
            aligned.append(indexed_map[pos])
        else:
            aligned.append({
                "index": pos,
                "observed_char": None,
                "is_uncertain": True,
                "confidence": None,
                "note": "模型未返回该位置的识别结果，自动标记为 uncertain"
            })

    judgments = []
    for i, item in enumerate(aligned):
        std_char = correct_chars[i] if i < len(correct_chars) else "?"
        obs = item.get("observed_char")
        uncertain = item.get("is_uncertain", False)
        conf = item.get("confidence")
        note = item.get("note")

        if obs is not None:
            obs = str(obs).strip()
            if len(obs) != 1:
                uncertain = True
                note = (note or "") + f"（observed_char 长度异常: '{obs}'）"
                obs = None

        conf = _sanitize_confidence(conf)

        if uncertain or obs is None:
            judge = "c"
            reason = "模型标记 uncertain 或无法识别"
        elif obs == std_char:
            judge = "a"
            reason = "与标准答案一致"
        else:
            judge = "b"
            reason = f"应为「{std_char}」，识别为「{obs}」"

        entry = {
            "index": i + 1,
            "standard_char": std_char,
            "observed_char": obs,
            "is_uncertain": uncertain,
            "confidence": conf,
            "note": note,
            "judge": judge,
            "judge_reason": reason,
        }
        judgments.append(entry)

        print(f"      [{i+1}] 标准={std_char} | 识别={obs} | uncertain={uncertain} "
              f"| conf={conf} | judge={judge} | {reason}")

    return judgments


def process_single_row(row_data):
    """
    处理单行：提取图片 -> 阶段一（模型识别） -> 阶段二（程序比对） -> 返回兼容旧格式的结果。
    """
    row, ws, image_col, correct_answer_col, headers = row_data

    _err = lambda msg: {
        'row': row, 'error': True, 'judge': 'ERROR', 'explanation': msg,
        'judges': [], 'confidences': [], 'issue_details': [],
        'student_outputs': [], 'total_score': None, 'global_comment': None
    }

    try:
        correct_answer = ws.cell(row=row, column=correct_answer_col).value
        if not correct_answer:
            return _err('缺少正确答案')

        correct_answer_str = str(correct_answer).replace(' ', '').replace('\n', '').replace('\t', '')
        num_chars = len(correct_answer_str)

        if num_chars < 1 or num_chars > 8:
            return _err(f'正确答案字符数异常: {num_chars} (应在1-8之间)')

        image_data = extract_image_from_cell(ws, row, image_col)
        if not image_data:
            return _err('图片未找到')

        try:
            image_base64 = image_to_base64(image_data)
        except Exception as e:
            return _err(f'图片转换失败: {str(e)}')

        # ── 阶段一：调模型做纯识别 ──
        api_result = call_gemini_api(image_base64, str(correct_answer), num_chars=num_chars)

        if "error" in api_result and api_result["error"] in ("ERROR", "OCR_FAILED"):
            reason = api_result.get("reason") or api_result.get("explanation", "OCR失败")
            return _err(reason)

        if "results" not in api_result:
            return _err(f"模型返回格式异常，缺少 results 字段: {str(api_result)[:200]}")

        # ── 阶段二：程序端逐字比对 ──
        print(f"    Row {row}: 阶段二比对 (标准答案={correct_answer_str})")
        judgments = compare_and_judge(api_result["results"], correct_answer_str, num_chars)

        # ── 转换为旧系统兼容字段 ──
        judges = [j["judge"] for j in judgments]
        confidences = [j["confidence"] for j in judgments]
        issue_details = [j["judge_reason"] if j["judge"] != "a" else None for j in judgments]
        student_outputs = [j["observed_char"] or "" for j in judgments]

        judge_str = ''.join(judges)

        result_out = {
            'row': row,
            'error': False,
            'judge': judge_str,
            'explanation': '',
            'judges': judges,
            'confidences': confidences,
            'issue_details': issue_details,
            'student_outputs': student_outputs,
            'total_score': None,
            'global_comment': '',
        }

        if '_token_usage' in api_result:
            result_out['_token_usage'] = api_result['_token_usage']

        return result_out

    except Exception as e:
        return _err(f'处理失败: {str(e)}')


def process_excel_file():
    """Main function to process the Excel file with concurrent API calls"""
    wb = openpyxl.load_workbook(EXCEL_FILE, keep_vba=False)
    ws = wb.active

    headers = {}
    for col in range(1, ws.max_column + 1):
        header = ws.cell(row=1, column=col).value
        if header:
            headers[header] = col

    print(f"Found columns: {list(headers.keys())}")

    if 'image' not in headers:
        print("Error: 'image' column not found!")
        return

    if '正确答案' not in headers:
        print("Error: '正确答案' column not found!")
        return

    correct_answer_col = headers['正确答案']
    if 'judge' not in headers:
        judge_col = correct_answer_col + 1
        ws.cell(row=1, column=judge_col).value = 'judge'
        headers['judge'] = judge_col
        print("Auto-created 'judge' column (AI 判断结果将写入此列).")
    else:
        judge_col = headers['judge']

    image_col = headers['image']

    if 'explanation' not in headers:
        explanation_col = judge_col + 1
        for i in range(1, 9):
            if f'confidence{i}' in headers:
                explanation_col = max(explanation_col, headers[f'confidence{i}'] + 1)
        ws.cell(row=1, column=explanation_col).value = 'explanation'
        headers['explanation'] = explanation_col
    else:
        explanation_col = headers['explanation']

    max_row_to_process = ws.max_row + 1
    if MAX_ROWS is not None:
        max_row_to_process = min(2 + MAX_ROWS, ws.max_row + 1)
        print(f"\n[!] TESTING MODE: Processing only first {MAX_ROWS} rows (rows 2-{max_row_to_process-1})")
        print(f"   To process all rows, set MAX_ROWS = None in the configuration section\n")
    else:
        print(f"\nProcessing all {ws.max_row - 1} rows with {MAX_WORKERS} concurrent workers...\n")

    rows_to_process = list(range(2, max_row_to_process))
    row_data_list = [(row, ws, image_col, correct_answer_col, headers) for row in rows_to_process]

    results = {}
    completed = 0
    total = len(rows_to_process)
    start_time = time.time()

    token_stats = {
        'total_input_tokens': 0,
        'total_output_tokens': 0,
        'total_tokens': 0,
        'request_count': 0,
        'lock': Lock()
    }

    print(f"Starting concurrent processing of {total} rows with {MAX_WORKERS} workers...\n")

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_to_row = {}
        for row_data in row_data_list:
            future = executor.submit(process_single_row, row_data)
            future_to_row[future] = row_data[0]

        print(f"All {total} tasks submitted. Processing concurrently with {MAX_WORKERS} workers...\n")

        for future in as_completed(future_to_row):
            row = future_to_row[future]
            try:
                result = future.result()
                results[row] = result
                completed += 1

                if '_token_usage' in result:
                    token_usage = result['_token_usage']
                    if token_usage.get('input') is not None:
                        token_stats['total_input_tokens'] += token_usage['input']
                    if token_usage.get('output') is not None:
                        token_stats['total_output_tokens'] += token_usage['output']
                    if token_usage.get('total') is not None:
                        token_stats['total_tokens'] += token_usage['total']
                    token_stats['request_count'] += 1

                if result['error']:
                    print(f"[{completed}/{total}] Row {row}: ERROR - {result['explanation'][:50]}")
                else:
                    confs = result.get('confidences', [])
                    conf_str = f" (置信度: {'/'.join(str(c) if c is not None else 'N' for c in confs)})" if confs else ""
                    issue_details = result.get('issue_details', [])
                    reasons_str = ""
                    if issue_details:
                        valid_reasons = []
                        for r in issue_details:
                            if r is not None:
                                r_str = str(r).strip()
                                if r_str and r_str.lower() not in ['null', 'none', '']:
                                    valid_reasons.append(r_str)
                        if valid_reasons:
                            reasons_str = f" | 原因: {'; '.join(str(r)[:50] for r in valid_reasons[:3])}"
                    print(f"[{completed}/{total}] Row {row}: {result['judge']}{conf_str}{reasons_str}")

                if completed % 10 == 0 or completed == total:
                    elapsed = time.time() - start_time
                    rate = completed / elapsed if elapsed > 0 else 0
                    remaining = (total - completed) / rate if rate > 0 else 0
                    print(f"  Progress: {completed}/{total} ({completed*100//total}%) | "
                          f"Speed: {rate:.1f} rows/sec | "
                          f"ETA: {remaining:.0f}s")
            except Exception as e:
                results[row] = {
                    'row': row,
                    'error': True,
                    'judge': 'ERROR',
                    'explanation': f'处理异常: {str(e)}',
                    'judges': [],
                    'confidences': [],
                    'issue_details': [],
                    'student_outputs': [],
                    'total_score': None,
                    'global_comment': None
                }
                completed += 1
                print(f"[{completed}/{total}] Row {row}: EXCEPTION - {str(e)}")

    # Write all results to Excel
    print(f"\nWriting results to Excel...")
    for row in sorted(results.keys()):
        result = results[row]

        ws.cell(row=row, column=judge_col).value = result['judge']

        confidences = result.get('confidences', [])
        for i, conf in enumerate(confidences[:8], 1):
            conf_col_key = f'confidence{i}'
            if conf_col_key not in headers:
                if i == 1:
                    conf_col = judge_col + 1
                else:
                    prev_conf_col = headers.get(f'confidence{i-1}')
                    conf_col = prev_conf_col + 1 if prev_conf_col else judge_col + i
                ws.cell(row=1, column=conf_col).value = conf_col_key
                headers[conf_col_key] = conf_col
            else:
                conf_col = headers[conf_col_key]

            final_conf = None
            if conf is not None:
                if isinstance(conf, str):
                    import re
                    if re.match(r'^\d+\.?\d*$', str(conf).strip()):
                        try:
                            final_conf = float(str(conf).strip())
                        except (ValueError, TypeError):
                            final_conf = None
                elif isinstance(conf, (int, float)):
                    final_conf = float(conf)

                if final_conf is not None:
                    if final_conf < 0:
                        final_conf = 0
                    elif final_conf > 100:
                        final_conf = 100
                    final_conf = int(round(final_conf))

            ws.cell(row=row, column=conf_col).value = final_conf

        student_outputs = result.get('student_outputs', [])
        for i, output in enumerate(student_outputs[:8], 1):
            output_col_key = f'student_output{i}'
            if output_col_key not in headers:
                last_col = max([headers.get(f'confidence{j}', 0) for j in range(1, 9)] + [judge_col])
                output_col = last_col + i
                ws.cell(row=1, column=output_col).value = output_col_key
                headers[output_col_key] = output_col
            else:
                output_col = headers[output_col_key]
            ws.cell(row=row, column=output_col).value = output

        issue_details = result.get('issue_details', [])
        num_chars_in_judge = len(result.get('judge', ''))
        if num_chars_in_judge > 0:
            for i in range(1, min(num_chars_in_judge + 1, 9)):
                reason_col_key = f'reason_{i}'
                if reason_col_key not in headers:
                    last_col = max([headers.get(f'student_output{j}', 0) for j in range(1, 9)] +
                                  [headers.get(f'confidence{j}', 0) for j in range(1, 9)] +
                                  [judge_col])
                    reason_col = last_col + i
                    ws.cell(row=1, column=reason_col).value = reason_col_key
                    headers[reason_col_key] = reason_col
                else:
                    reason_col = headers[reason_col_key]

                reason = issue_details[i-1] if i <= len(issue_details) else None
                ws.cell(row=row, column=reason_col).value = reason if reason else None

        judges = result.get('judges', [])
        for i, judgment in enumerate(judges[:8], 1):
            if judgment == 'a':
                biezi_ai_val = 0
                cuozi_ai_val = 0
            elif judgment == 'b':
                biezi_ai_val = 1
                cuozi_ai_val = 0
            elif judgment == 'c':
                biezi_ai_val = 0
                cuozi_ai_val = 1
            else:
                biezi_ai_val = None
                cuozi_ai_val = None

            biezi_ai_col_key = f'biezi_ai_{i}'
            if biezi_ai_col_key not in headers:
                original_biezi_col = headers.get(f'biezi_{i}')
                if original_biezi_col:
                    biezi_ai_col = original_biezi_col + 1
                else:
                    last_col = max([headers.get(f'cuozi_ai_{j}', 0) for j in range(1, 9)] +
                                  [headers.get(f'biezi_ai_{j}', 0) for j in range(1, i)] +
                                  [headers.get(f'total_score', 0)] +
                                  [headers.get(f'issue_detail{j}', 0) for j in range(1, 9)] +
                                  [explanation_col])
                    biezi_ai_col = last_col + 1
                ws.cell(row=1, column=biezi_ai_col).value = biezi_ai_col_key
                headers[biezi_ai_col_key] = biezi_ai_col
            else:
                biezi_ai_col = headers[biezi_ai_col_key]
            ws.cell(row=row, column=biezi_ai_col).value = biezi_ai_val

            cuozi_ai_col_key = f'cuozi_ai_{i}'
            if cuozi_ai_col_key not in headers:
                biezi_ai_col = headers.get(biezi_ai_col_key)
                if biezi_ai_col:
                    cuozi_ai_col = biezi_ai_col + 1
                else:
                    original_cuozi_col = headers.get(f'cuozi_{i}')
                    if original_cuozi_col:
                        cuozi_ai_col = original_cuozi_col + 1
                    else:
                        last_col = max([headers.get(f'cuozi_ai_{j}', 0) for j in range(1, i)] +
                                      [headers.get(f'biezi_ai_{j}', 0) for j in range(1, 9)] +
                                      [headers.get(f'total_score', 0)] +
                                      [explanation_col])
                        cuozi_ai_col = last_col + 1
                ws.cell(row=1, column=cuozi_ai_col).value = cuozi_ai_col_key
                headers[cuozi_ai_col_key] = cuozi_ai_col
            else:
                cuozi_ai_col = headers[cuozi_ai_col_key]
            ws.cell(row=row, column=cuozi_ai_col).value = cuozi_ai_val

        explanation_text = result.get('global_comment', '')
        if not explanation_text:
            explanation_text = result.get('explanation', '')
        ws.cell(row=row, column=explanation_col).value = explanation_text if explanation_text else None

    # Save the workbook
    output_file = EXCEL_FILE.replace('.xlsx', '_graded.xlsx')

    try:
        print("   Saving results...")
        temp_file = EXCEL_FILE.replace('.xlsx', '_temp_save.xlsx')
        shutil.copy(EXCEL_FILE, temp_file)

        wb_temp = openpyxl.load_workbook(temp_file, keep_vba=False)
        ws_temp = wb_temp.active

        max_col = max(ws.max_column, ws_temp.max_column)
        for row_idx in range(1, ws.max_row + 1):
            for col_idx in range(1, max_col + 1):
                cell_value = ws.cell(row=row_idx, column=col_idx).value
                if cell_value is not None:
                    ws_temp.cell(row=row_idx, column=col_idx).value = cell_value

        wb_temp.save(output_file)
        wb_temp.close()

        try:
            os.remove(temp_file)
        except:
            pass

        print(f"\n Results saved to {output_file} (images preserved)")
        print(f"\n{'='*60}")
        print(f"  批改完成 - {GEMINI_MODEL_NAME}")
        print(f"  输出文件: {output_file}")
        print(f"  批改行数: {total} 行")
        print(f"{'='*60}\n")

        if token_stats['request_count'] > 0:
            print("\n" + "="*80)
            print("Token 使用统计")
            print("="*80)
            print(f"成功请求数: {token_stats['request_count']}")
            print(f"总输入 Tokens: {token_stats['total_input_tokens']:,}")
            print(f"总输出 Tokens: {token_stats['total_output_tokens']:,}")
            print(f"总计 Tokens: {token_stats['total_tokens']:,}")
            if token_stats['request_count'] > 0:
                avg_input = token_stats['total_input_tokens'] / token_stats['request_count']
                avg_output = token_stats['total_output_tokens'] / token_stats['request_count']
                avg_total = token_stats['total_tokens'] / token_stats['request_count']
                print(f"\n平均每请求:")
                print(f"  输入: {avg_input:.0f} tokens")
                print(f"  输出: {avg_output:.0f} tokens")
                print(f"  总计: {avg_total:.0f} tokens")
            print("="*80)

    except Exception as e:
        print(f"\n Failed to save: {e}")
        print("   Please check file permissions and disk space")
        import traceback
        traceback.print_exc()
    finally:
        try:
            wb.close()
        except:
            pass


if __name__ == "__main__":
    if not GEMINI_API_KEY or GEMINI_API_KEY == "your-gemini-api-key-here":
        print("Error: GEMINI_API_KEY environment variable not set!")
        print("Please set it using: set GEMINI_API_KEY=your_key_here (Windows)")
        print("Or replace GEMINI_API_KEY in the script directly.")
        print("API keys: https://aistudio.google.com/apikey")
        exit(1)

    process_excel_file()
