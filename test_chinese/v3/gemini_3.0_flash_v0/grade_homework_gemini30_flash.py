"""
==========================================
中文作业批改脚本 - Gemini 3.0 Flash 版本
==========================================

功能说明：
---------
本脚本使用 Google Gemini 3.0 Flash（预览，模型 ID：gemini-3-flash-preview）API 自动批改小学生中文作业。
主要功能包括：
1. 从 Excel 文件中读取学生手写汉字图片
2. 使用 Gemini Vision API 识别并判断每个字符的正确性
3. 将判断结果写入 Excel 文件，包括：
   - judge: 每个字符的判断结果（a=正确, b=别字, c=错字）
   - confidence1-8: 每个字符的置信度（0-100）
   - reason_1-8: 每个字符的错误原因（如果错误）
   - biezi_ai_1-8: AI判断为别字的标记（0或1）
   - cuozi_ai_1-8: AI判断为错字的标记（0或1）
   - explanation: 整体评价

使用场景：
---------
本脚本用于与研发团队协作进行 prompt 调优和性能优化：
- 通过调整 prompt 提升识别准确率
- 优化并发参数提升处理速度
- 分析错误案例改进模型表现

输入要求：
---------
Excel 文件必须包含以下列：
- image: 包含学生手写作业图片（嵌入在单元格中）
- 正确答案: 标准答案（1-8个汉字）
- judge: 用于写入判断结果的列（脚本会自动创建）

输出说明：
---------
脚本会生成 sample_graded.xlsx 文件，包含所有判断结果和详细分析。

配置参数：
---------
- MAX_ROWS: 限制处理行数（用于测试，None表示处理全部）
- MAX_WORKERS: 并发线程数（建议5-10，根据API限制调整）
- IMAGE_MAX_SIZE: 图片最大尺寸（平衡质量和速度）
- IMAGE_QUALITY: JPEG压缩质量（85-90推荐用于手写文字）

API 配置：
---------
请设置环境变量 GEMINI_API_KEY，或在代码中配置您的 API Key。
注意：请勿将 API Key 提交到版本控制系统！

依赖包：
-------
- openpyxl: Excel文件处理
- google-genai: Google Gemini API客户端
- Pillow: 图片处理
- pandas: 数据分析（用于analyze_accuracy.py）

作者：研发团队
日期：2024
版本：v1.0 (Gemini 3.0 Flash Preview / gemini-3-flash-preview)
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
# API Key: Use environment variable if set, otherwise use hardcoded key below
# For better security, use: GEMINI_API_KEY = os.getenv('GEMINI_API_KEY') or 'your-key-here'
# 注意：请设置环境变量 GEMINI_API_KEY，或在此处配置您的 API Key
# 请勿将 API Key 提交到版本控制系统！
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY') or ''
# 与 google-genai 调用一致，换模型只改此处
GEMINI_MODEL_NAME = 'gemini-3-flash-preview'

# Row limit for testing (set to None to process all rows)
# For testing: MAX_ROWS = 5
# For full processing: MAX_ROWS = None
MAX_ROWS = None # 测试优化效果，包含错字样本（行5,16,21,27,29,44有错字）

# Concurrency settings
MAX_WORKERS = 10  # Number of concurrent API calls (optimized for maximum throughput)
# Note: Increased for better performance. If you encounter SSL errors or rate limits, reduce to 5-8

# Image compression settings
# For handwritten Chinese character recognition, we need to balance quality vs file size
IMAGE_MAX_SIZE = (1536, 1536)  # Maximum dimensions (width, height) in pixels
# Options: (1024,1024) - smaller files, faster upload, may lose detail
#          (1536,1536) - balanced (recommended for handwriting)
#          (2048,2048) - higher quality, larger files
#          None - no resizing, keep original size

IMAGE_QUALITY = 90  # JPEG quality (1-100)
# Options: 75-80 - smaller files, noticeable compression
#          85-90 - good balance (recommended for handwriting)
#          95-100 - minimal compression, larger files
# Note: For handwritten text, 85-90 is usually optimal

def extract_image_from_cell(ws, row, col):
    """Extract embedded image from Excel cell"""
    # openpyxl uses 0-based indexing for images
    target_row = row - 1
    target_col = col - 1
    
    for img in ws._images:
        try:
            # Check if image is in the target cell
            img_row = img.anchor._from.row
            img_col = img.anchor._from.col
            
            # Images might span multiple cells, so check if target cell is within image bounds
            if img_row == target_row and img_col == target_col:
                # Get image data - try _data() method first (reads into memory)
                try:
                    img_data = img._data()
                    if img_data:
                        return img_data
                except Exception as e1:
                    # Fallback: try reading from archive
                    try:
                        wb = ws.parent
                        if hasattr(wb, '_archive') and wb._archive:
                            if hasattr(img, 'path') and img.path:
                                img_path = img.path.lstrip('/')
                                # Read image data from archive into memory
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
    """
    Compress and resize image to reduce file size for API calls
    Returns compressed image data as bytes
    
    Args:
        image_data: Original image bytes
        max_size: Tuple (width, height) for maximum dimensions, or None to keep original size
        quality: JPEG quality 1-100 (higher = better quality, larger file)
    """
    try:
        from io import BytesIO
        img = PILImage.open(BytesIO(image_data))
        original_size = img.size
        original_format = img.format
        
        # Convert to RGB if necessary (removes alpha channel)
        if img.mode in ('RGBA', 'LA', 'P'):
            background = PILImage.new('RGB', img.size, (255, 255, 255))
            if img.mode == 'P':
                img = img.convert('RGBA')
            background.paste(img, mask=img.split()[-1] if img.mode in ('RGBA', 'LA') else None)
            img = background
        elif img.mode != 'RGB':
            img = img.convert('RGB')
        
        # Resize if image is too large and max_size is specified
        if max_size is not None and (img.size[0] > max_size[0] or img.size[1] > max_size[1]):
            # Use LANCZOS resampling for better quality when downscaling
            img.thumbnail(max_size, PILImage.Resampling.LANCZOS)
            resized = True
        else:
            resized = False
        
        # Compress to JPEG
        output = BytesIO()
        img.save(output, format='JPEG', quality=quality, optimize=True)
        compressed_data = output.getvalue()
        
        # Log compression info (for debugging)
        compression_ratio = len(image_data) / len(compressed_data) if len(compressed_data) > 0 else 1
        if resized:
            print(f"    Image: {original_size} → {img.size}, quality={quality}, ratio={compression_ratio:.1f}x")
        else:
            print(f"    Image: {original_size} (no resize), quality={quality}, ratio={compression_ratio:.1f}x")
        
        return compressed_data
    except Exception as e:
        print(f"    Warning: Image compression failed: {e}, using original")
        return image_data

def image_to_base64(image_data):
    """Convert image data to base64 string for API"""
    # Compress image first to reduce size (using global settings)
    compressed_data = compress_image(image_data, max_size=IMAGE_MAX_SIZE, quality=IMAGE_QUALITY)
    return base64.b64encode(compressed_data).decode('utf-8')

def call_gemini_vision_api(image_base64, correct_answer, num_chars=2, max_retries=5, timeout=180):
    """
    Call Google Gemini 3.0 Flash（预览）API to:
    1. Read student's handwritten Chinese characters
    2. Judge each character as: correct (a), 别字 (b), or 错字 (c)
    
    Args:
        image_base64: Base64 encoded image
        correct_answer: Correct answer string (2 or 4 characters)
        num_chars: Number of characters to judge (2 or 4)
        max_retries: Maximum number of retry attempts
        timeout: Request timeout in seconds
    """
    # Ensure json module is available in this scope
    import json as json_module
    
    # Initialize Gemini Client (new google.genai package)
    client = genai.Client(api_key=GEMINI_API_KEY)
    
    # Split correct answer into individual characters
    correct_chars = list(correct_answer.replace(' ', ''))
    if len(correct_chars) != num_chars:
        return {
            "error": "OCR_FAILED",
            "reason": f"正确答案字符数({len(correct_chars)})与预期({num_chars})不匹配"
        }
    
    prompt_template = """你是一款专业的小学语文字词练习图像识别与批改助手，专门负责从单张学生手写汉字练习图片中，逐字识别文字、判断正误并给出精准批改意见。

### 目标任务
从用户提供的**单张**小学生汉字练习图片中，逐字识别学生手写的所有汉字，与给定的标准答案逐字比对，判断每个字的书写是否正确，并明确错误类型及原因。

### 流程要求
1.  **专注手写内容**：只识别学生手写的汉字，完全忽略印刷文字、题号、题目、下划线、作答框线、拼音提示等背景元素。
2.  **逐字识别**：按图片中汉字的书写顺序，逐个识别每个字，确保每个字都被独立处理。
3.  **准确识别汉字**：
    -   优先识别清晰可辨的笔画与结构，重点关注偏旁部首、笔画数、笔顺和间架结构。
    -   对连笔、潦草字迹，结合小学常见字词和上下文进行合理推断，避免误判。
    -   严格区分形近字、同音字，如"已/己/巳""辩/辨/辫""燥/躁"等。
4.  **正误判断标准**：
    -   **正确（a）**：学生手写汉字与标准答案对应位置的字在字形、结构、笔画上完全一致，无任何错误。
    -   **别字（b）**：学生所写汉字本身正确，但与标准答案对应位置的字不是同一个字，属于用错字的情况（如将"经过"写成"惊过"）。
    -   **错字（c）**：学生所写汉字存在笔画错误、结构错误、多笔少笔等，导致该字本身不正确（如将"每"写成"莓"，或笔画缺失、变形）。

### 输出要求
1.  以JSON格式输出结果，不要添加markdown代码块。
2.  输出结构必须包含"results"数组，数组长度与图片中识别到的汉字数量一致。
3.  每个结果对象对应图片中的一个字，包含以下字段：
    -   "index"：该字在图片中的顺序序号（从1开始的数字）
    -   "char"：识别到的学生手写汉字
    -   "judgment"："a"（正确）、"b"（别字）、"c"（错字）
    -   "reason"：错误原因（正确则填null），需具体说明：
        -   别字：指出"应为X，写成了Y"
        -   错字：指出具体错误，如"笔画缺失""结构错误""多写了某一笔"等

### 输出样例
{
    "results": [
        {
            "index": 1,
            "char": "有",
            "judgment": "a",
            "reason": null
        },
        {
            "index": 2,
            "char": "善",
            "judgment": "a",
            "reason": null
        }
    ]
}

### 标准答案
{{standard_answer}}"""
    prompt = prompt_template.replace("{{standard_answer}}", correct_answer)
    
    # Convert base64 to PIL Image for Gemini
    try:
        image_data = base64.b64decode(image_base64)
        pil_image = PILImage.open(io.BytesIO(image_data))
    except Exception as e:
        return {
            "error": "ERROR",
            "explanation": f"图片解码失败: {str(e)}"
        }
    
    # Retry logic
    for attempt in range(max_retries):
        try:
            # Call Gemini API with image and prompt (new google.genai package)
            # Build contents with text and image
            contents = [
                {'text': prompt},
                {'inline_data': {
                    'mime_type': 'image/jpeg',
                    'data': image_base64
                }}
            ]
            
            response = client.models.generate_content(
                model=GEMINI_MODEL_NAME,
                contents=contents,
                config={
                    'temperature': 0,
                    'max_output_tokens': 8192,  # Increased for JSON responses
                    'response_mime_type': 'application/json',
                }
            )
            
            # Get response text (new google.genai package)
            result_text = None
            
            # Try response.text first (may be None but attribute exists)
            if hasattr(response, 'text'):
                result_text = response.text
            
            # If text is None, try candidates[0].content.parts[0].text
            if (result_text is None or result_text == '') and hasattr(response, 'candidates'):
                candidates = response.candidates
                if candidates is not None and len(candidates) > 0:
                    candidate = candidates[0]
                    # Try candidate.text directly (if exists)
                    if hasattr(candidate, 'text') and candidate.text is not None:
                        result_text = candidate.text
                    # Try candidate.content
                    elif hasattr(candidate, 'content') and candidate.content is not None:
                        # Method 1: content.parts
                        if hasattr(candidate.content, 'parts'):
                            parts = candidate.content.parts
                            if parts is not None and len(parts) > 0:
                                part = parts[0]
                                if hasattr(part, 'text'):
                                    result_text = part.text
                        # Method 2: Try to dump content and extract text
                        if (result_text is None or result_text == '') and hasattr(candidate.content, 'model_dump'):
                            try:
                                content_dict = candidate.content.model_dump()
                                # Look for text in the dict
                                if isinstance(content_dict, dict):
                                    # Check parts in dict
                                    if 'parts' in content_dict and content_dict['parts']:
                                        for part in content_dict['parts']:
                                            if isinstance(part, dict) and 'text' in part:
                                                result_text = part['text']
                                                break
                            except Exception:
                                pass
                        # Method 3: content.text (if exists)
                        if (result_text is None or result_text == '') and hasattr(candidate.content, 'text'):
                            result_text = candidate.content.text
                        # Method 4: content itself might be a string
                        if (result_text is None or result_text == '') and isinstance(candidate.content, str):
                            result_text = candidate.content
            
            # Try response.parts
            if (result_text is None or result_text == '') and hasattr(response, 'parts'):
                parts = response.parts
                if parts is not None and len(parts) > 0:
                    if hasattr(parts[0], 'text'):
                        result_text = parts[0].text
            
            # Try parsed attribute (for JSON responses)
            if (result_text is None or result_text == '') and hasattr(response, 'parsed'):
                parsed = response.parsed
                if parsed is not None:
                    if isinstance(parsed, str):
                        result_text = parsed
                    elif hasattr(parsed, 'text'):
                        result_text = parsed.text
                    elif isinstance(parsed, dict):
                        # If parsed is a dict, convert to JSON string
                        result_text = json_module.dumps(parsed, ensure_ascii=False)
            
            # Try response.text as property (might be computed)
            if (result_text is None or result_text == '') and hasattr(response, 'text'):
                # Force evaluation of text property
                try:
                    text_value = getattr(response, 'text', None)
                    if text_value is not None and text_value != '':
                        result_text = text_value
                except Exception:
                    pass
            
            # Check finish_reason early to detect truncation
            is_truncated = False
            if hasattr(response, 'candidates') and response.candidates:
                candidate = response.candidates[0]
                if hasattr(candidate, 'finish_reason'):
                    if candidate.finish_reason == 'MAX_TOKENS':
                        is_truncated = True
                        print(f"    ⚠️  Warning: Response was truncated due to MAX_TOKENS limit!")
            
            if result_text is None or result_text == '':
                # Debug: print response structure if text is None
                print(f"    Debug: Response type: {type(response)}")
                print(f"    Debug: response.text = {getattr(response, 'text', 'N/A')}")
                if hasattr(response, 'candidates'):
                    candidates = response.candidates
                    if candidates is not None and len(candidates) > 0:
                        candidate = candidates[0]
                        print(f"    Debug: candidates[0] type = {type(candidate)}")
                        if hasattr(candidate, 'content') and candidate.content is not None:
                            print(f"    Debug: candidate.content type = {type(candidate.content)}")
                        print(f"    Debug: candidate attributes = {[attr for attr in dir(candidate) if not attr.startswith('_')]}")
                        if hasattr(candidate, 'text'):
                            print(f"    Debug: candidate.text = {candidate.text}")
                        print(f"    Debug: candidate.content attributes = {[attr for attr in dir(candidate.content) if not attr.startswith('_')]}")
                        if hasattr(candidate.content, 'model_dump'):
                            try:
                                content_dict = candidate.content.model_dump()
                                print(f"    Debug: candidate.content.model_dump() = {content_dict}")
                            except Exception as e:
                                print(f"    Debug: model_dump() failed: {e}")
                # Check response.parsed for JSON responses
                if hasattr(response, 'parsed'):
                    parsed = response.parsed
                    print(f"    Debug: response.parsed = {parsed}")
                    print(f"    Debug: response.parsed type = {type(parsed)}")
                # Check sdk_http_response for raw HTTP response
                if hasattr(response, 'sdk_http_response'):
                    http_response = response.sdk_http_response
                    print(f"    Debug: sdk_http_response type = {type(http_response)}")
                    if hasattr(http_response, 'content'):
                        print(f"    Debug: http_response.content = {http_response.content[:500] if http_response.content else None}")
                    if hasattr(http_response, 'text'):
                        print(f"    Debug: http_response.text = {http_response.text[:500] if http_response.text else None}")
                # Check if response has a method to get text
                if hasattr(response, '__str__'):
                    try:
                        response_str = str(response)
                        print(f"    Debug: str(response) = {response_str[:200]}")
                    except Exception:
                        pass
                        if hasattr(candidate.content, 'parts'):
                            parts = candidate.content.parts
                            print(f"    Debug: candidate.content.parts = {parts}")
                            if parts is not None:
                                print(f"    Debug: candidate.content.parts length = {len(parts)}")
                                if len(parts) > 0:
                                    print(f"    Debug: candidate.content.parts[0] type = {type(parts[0])}")
                                    print(f"    Debug: candidate.content.parts[0] attributes = {[attr for attr in dir(parts[0]) if not attr.startswith('_')]}")
                        if hasattr(candidate.content, 'text'):
                            print(f"    Debug: candidate.content.text = {candidate.content.text}")
                raise Exception(f"无法获取响应文本。响应类型: {type(response)}")
            
            # Try to parse as JSON
            # New format: response may contain "=== VISUAL ANALYSIS ===" followed by "=== JSON RESULT ==="
            import re
            json_text = result_text
            
            # Extract JSON section if it exists after "=== JSON RESULT ==="
            json_section_match = re.search(r'=== JSON RESULT ===\s*(.*)', result_text, re.DOTALL)
            if json_section_match:
                json_text = json_section_match.group(1).strip()
            
            # Debug: log response length for troubleshooting
            if len(json_text) > 8000:
                print(f"    Warning: Response is very long ({len(json_text)} chars), may be truncated")
            
            try:
                # Try direct JSON parse first
                result = json_module.loads(json_text)
            except json_module.JSONDecodeError as e:
                # If not JSON, try to extract JSON from text (handle code blocks)
                # Try to extract JSON from markdown code blocks first
                json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', json_text, re.DOTALL)
                if not json_match:
                    # Try to find complete JSON object by matching braces
                    # This is more robust than simple .* matching
                    brace_count = 0
                    start_idx = json_text.find('{')
                    if start_idx != -1:
                        end_idx = start_idx
                        for i in range(start_idx, len(json_text)):
                            if json_text[i] == '{':
                                brace_count += 1
                            elif json_text[i] == '}':
                                brace_count -= 1
                                if brace_count == 0:
                                    end_idx = i + 1
                                    break
                        if brace_count == 0 and end_idx > start_idx:
                            json_str = json_text[start_idx:end_idx]
                            try:
                                result = json_module.loads(json_str)
                            except json_module.JSONDecodeError:
                                # If still fails, try the old method
                                json_match = re.search(r'\{.*\}', json_text, re.DOTALL)
                                if json_match:
                                    json_str = json_match.group(0)
                                    try:
                                        result = json_module.loads(json_str)
                                    except json_module.JSONDecodeError:
                                        result = {
                                            "error": "OCR_FAILED",
                                            "reason": f"JSON解析失败: {str(e)[:100]}... 响应片段: {json_text[start_idx:start_idx+300]}"
                                        }
                                else:
                                    result = {
                                        "error": "OCR_FAILED",
                                        "reason": f"JSON解析失败: {str(e)[:100]}... 无法找到完整JSON对象"
                                    }
                        else:
                            # JSON 可能被截断，尝试提取已解析的部分
                            # 如果括号不匹配，可能是响应被截断了
                            partial_json = json_text[start_idx:]
                            # 尝试修复不完整的 JSON（添加缺失的闭合括号）
                            # 计算需要添加的闭合括号数
                            missing_closes = brace_count
                            if missing_closes > 0:
                                # 尝试修复：添加缺失的闭合括号
                                try:
                                    # 先尝试添加缺失的闭合括号来修复 JSON
                                    fixed_json = partial_json
                                    # 如果 results 数组未闭合，尝试闭合它
                                    if '"results"' in fixed_json and fixed_json.rstrip().endswith(']') == False:
                                        # 找到最后一个未闭合的部分
                                        if fixed_json.rstrip().endswith(','):
                                            fixed_json = fixed_json.rstrip()[:-1]  # 移除末尾的逗号
                                        # 尝试闭合 results 数组和主对象
                                        if '[' in fixed_json and fixed_json.count('[') > fixed_json.count(']'):
                                            fixed_json += ']'
                                        if '{' in fixed_json and fixed_json.count('{') > fixed_json.count('}'):
                                            fixed_json += '}'
                                    
                                    result = json_module.loads(fixed_json)
                                except Exception as fix_error:
                                    # 如果修复失败，尝试提取已解析的 results 项
                                    # 查找所有已完成的 result 对象
                                    try:
                                        # 尝试提取所有完整的 result 对象
                                        results_matches = re.findall(r'\{\s*"index"\s*:\s*\d+[^}]*\}', partial_json, re.DOTALL)
                                        if results_matches:
                                            # 构建一个部分结果
                                            partial_results = []
                                            for match in results_matches:
                                                try:
                                                    result_obj = json_module.loads(match)
                                                    partial_results.append(result_obj)
                                                except:
                                                    pass
                                            
                                            if partial_results:
                                                result = {
                                                    "results": partial_results,
                                                    "global_comment": "响应被截断，仅包含部分结果"
                                                }
                                            else:
                                                raise fix_error
                                        else:
                                            raise fix_error
                                    except:
                                        # 如果修复失败，返回错误信息，包含更多上下文
                                        result = {
                                            "error": "OCR_FAILED",
                                            "reason": f"JSON解析失败: JSON对象不完整（可能被截断）。已解析部分: {partial_json[:500]}... 缺少 {missing_closes} 个闭合括号"
                                        }
                            else:
                                result = {
                                    "error": "OCR_FAILED",
                                    "reason": f"JSON解析失败: {str(e)[:100]}... JSON对象不完整（括号不匹配）"
                                }
                    else:
                        result = {
                            "error": "OCR_FAILED",
                            "reason": f"JSON解析失败: {str(e)[:100]}... 无法找到JSON起始符"
                        }
                else:
                    try:
                        json_str = json_match.group(1) if json_match.lastindex else json_match.group(0)
                        result = json_module.loads(json_str)
                    except json_module.JSONDecodeError as e2:
                        result = {
                            "error": "OCR_FAILED",
                            "reason": f"JSON解析失败: {str(e2)[:100]}... 代码块中的JSON无效"
                        }
            
            # Validate result structure - STRICT validation of confidence fields
            if "results" in result and isinstance(result["results"], list):
                # Validate each result item has required fields
                for res in result["results"]:
                    if "confidence" in res:
                        conf = res["confidence"]
                        # STRICT: Only accept purely numeric values
                        if isinstance(conf, str):
                            # Check if string is PURELY numeric (no text allowed)
                            import re
                            if re.match(r'^\d+\.?\d*$', conf.strip()):
                                # String is purely numeric, convert it
                                try:
                                    conf_num = float(conf.strip())
                                    res["confidence"] = conf_num
                                except (ValueError, TypeError):
                                    # Conversion failed, set to None
                                    res["confidence"] = None
                            else:
                                # String contains text, REJECT it completely
                                # This prevents "学生书写清晰" from being accepted
                                res["confidence"] = None
                        elif isinstance(conf, (int, float)):
                            # Already a number, keep it
                            res["confidence"] = float(conf)
                        else:
                            # Not a valid type, reject
                            res["confidence"] = None
                        
                        # Validate and clamp range (0-100)
                        if res["confidence"] is not None:
                            if res["confidence"] < 0:
                                res["confidence"] = 0
                            elif res["confidence"] > 100:
                                res["confidence"] = 100
                            res["confidence"] = int(round(res["confidence"]))
            
            # Try to extract token usage information (for cost tracking)
            try:
                if hasattr(response, 'usage'):
                    usage = response.usage
                    input_tokens = getattr(usage, 'prompt_token_count', None) or getattr(usage, 'input_tokens', None)
                    output_tokens = getattr(usage, 'candidates_token_count', None) or getattr(usage, 'output_tokens', None)
                    total_tokens = getattr(usage, 'total_token_count', None) or getattr(usage, 'total_tokens', None)
                    if input_tokens is not None or output_tokens is not None:
                        print(f"    📊 Tokens: 输入={input_tokens or 'N/A'}, 输出={output_tokens or 'N/A'}, 总计={total_tokens or 'N/A'}")
                        # Store token usage in result for aggregation
                        result['_token_usage'] = {
                            'input': input_tokens,
                            'output': output_tokens,
                            'total': total_tokens
                        }
            except Exception as e:
                # Token统计失败不影响主流程
                pass
            
            return result
            
        except Exception as e:
            error_msg = str(e)
            if attempt < max_retries - 1:
                wait_time = (attempt + 1) * 2  # Exponential backoff: 2s, 4s, 6s
                print(f"    Attempt {attempt + 1} failed: {error_msg}. Retrying in {wait_time}s...")
                time.sleep(wait_time)
            else:
                # Last attempt failed
                return {
                    "error": "ERROR",
                    "explanation": f"API调用失败（重试{max_retries}次后）: {error_msg}"
                }
    
    # Should not reach here, but just in case
    return {
        "error": "ERROR",
        "explanation": "API调用失败: 未知错误"
    }

def process_single_row(row_data):
    """Process a single row - extract image, call API, return result"""
    row, ws, image_col, correct_answer_col, headers = row_data
    
    try:
        # Get correct answer
        correct_answer = ws.cell(row=row, column=correct_answer_col).value
        if not correct_answer:
            return {
                'row': row,
                'error': True,
                'judge': 'ERROR',
                'explanation': '缺少正确答案',
                'judges': [],  # List of judge values for each character
                'confidences': []  # List of confidence values
            }
        
        # Determine number of characters directly from correct answer (simplified)
        # Remove spaces and get character count
        correct_answer_str = str(correct_answer).replace(' ', '').replace('\n', '').replace('\t', '')
        num_chars = len(correct_answer_str)
        
        # Validate character count (should be between 1 and 8)
        if num_chars < 1 or num_chars > 8:
            return {
                'row': row,
                'error': True,
                'judge': 'ERROR',
                'explanation': f'正确答案字符数异常: {num_chars} (应在1-8之间)',
                'judges': [],
                'confidences': []
            }
        
        # Extract image
        image_data = extract_image_from_cell(ws, row, image_col)
        if not image_data:
            return {
                'row': row,
                'error': True,
                'judge': 'ERROR',
                'explanation': '图片未找到',
                'judges': [],
                'confidences': []
            }
        
        # Convert to base64
        try:
            image_base64 = image_to_base64(image_data)
        except Exception as e:
            return {
                'row': row,
                'error': True,
                'judge': 'ERROR',
                'explanation': f'图片转换失败: {str(e)}',
                'judges': [],
                'confidences': []
            }
        
        # Call Gemini Vision API
        result = call_gemini_vision_api(image_base64, str(correct_answer), num_chars=num_chars)
        
        # Process result - new format with results array
        if "error" in result and (result["error"] == "ERROR" or result["error"] == "OCR_FAILED"):
            reason = result.get("reason") or result.get("explanation", "OCR失败")
            return {
                'row': row,
                'error': True,
                'judge': 'ERROR',
                'explanation': reason,
                'judges': [],
                'confidences': [],
                'issue_details': [],
                'student_outputs': [],
                'total_score': None,
                'global_comment': None
            }
        elif "results" in result:
            # New format: results array
            results_list = result.get("results", [])
            
            # Extract judge values, confidences, and other info for each character
            judges = []
            confidences = []
            issue_details = []
            student_outputs = []
            
            # Sort results by index to ensure correct order
            sorted_results = sorted(results_list, key=lambda x: x.get("index", 0))
            
            for res in sorted_results[:num_chars]:  # Only take the expected number
                judgment = res.get("judgment", "a")
                # Validate judge value
                if judgment not in ['a', 'b', 'c']:
                    judgment = 'a'  # Default to correct if invalid
                
                judges.append(judgment)
                
                # Extract and validate confidence value (must be a number)
                # IMPORTANT: confidence must be a number, not text!
                confidence_val = None
                
                # Check the confidence field in the result object
                if "confidence" in res:
                    raw_conf = res["confidence"]
                    
                    # STRICT: Only accept if it's already a number type
                    if isinstance(raw_conf, (int, float)):
                        confidence_val = float(raw_conf)
                    elif isinstance(raw_conf, str):
                        # STRICT: If it's a string, check if it's PURELY numeric
                        import re
                        # Check if the entire string is just a number (with optional decimal)
                        if re.match(r'^\d+\.?\d*$', raw_conf.strip()):
                            try:
                                confidence_val = float(raw_conf.strip())
                            except (ValueError, TypeError):
                                confidence_val = None
                        else:
                            # If string contains any non-numeric characters, REJECT it
                            # This prevents text like "学生书写清晰" from being accepted
                            confidence_val = None
                    else:
                        # Not a number or string, reject
                        confidence_val = None
                
                # If still None, try alternative field names (but still strict)
                if confidence_val is None:
                    for alt_field in ["confidence_score", "conf", "conf_score"]:
                        if alt_field in res:
                            alt_val = res[alt_field]
                            if isinstance(alt_val, (int, float)):
                                confidence_val = float(alt_val)
                                break
                            elif isinstance(alt_val, str):
                                import re
                                if re.match(r'^\d+\.?\d*$', alt_val.strip()):
                                    try:
                                        confidence_val = float(alt_val.strip())
                                        break
                                    except (ValueError, TypeError):
                                        continue
                
                # Validate and clamp range (0-100)
                if confidence_val is not None:
                    if confidence_val < 0:
                        confidence_val = 0
                    elif confidence_val > 100:
                        confidence_val = 100
                    # Round to integer
                    confidence_val = int(round(confidence_val))
                else:
                    # If we couldn't extract a valid number, set to None
                    # This is better than writing text
                    confidence_val = None
                
                confidences.append(confidence_val)
                
                # Extract and store error reason (reason field from API response)
                # IMPORTANT: Use .get() directly, don't use 'or' because reason can be None (which is valid)
                reason = res.get("reason")
                if reason is None:
                    # Try alternative field names only if reason is None
                    reason = res.get("issue_detail") or res.get("issue_reason")
                
                # Debug: print reason for all cases (including None)
                char_index = res.get('index', len(judges) + 1)
                print(f"      Character {char_index}: judgment={res.get('judgment')}, reason={reason}, type={type(reason)}")
                
                # Store reason as variable in issue_details list (saved for each character)
                # Store None if reason is None (this is valid - means character is correct)
                issue_details.append(reason)
                # 新格式使用 "char" 表示识别到的学生手写汉字，兼容旧字段 "student_output"
                student_outputs.append(res.get("char", res.get("student_output", "")))
            
            # Create judge string (e.g., "aa", "bc", "aabc")
            judge_str = ''.join(judges)
            
            return {
                'row': row,
                'error': False,
                'judge': judge_str,
                'explanation': result.get("global_comment", ""),
                'judges': judges,
                'confidences': confidences,
                'issue_details': issue_details,
                'student_outputs': student_outputs,
                'total_score': result.get("total_score", None),
                'global_comment': result.get("global_comment", "")
            }
        else:
            # Fallback: try old format
            judges = []
            confidences = []
            
            for i in range(1, num_chars + 1):
                judge_key = f'judge{i}'
                confidence_key = f'confidence{i}'
                
                judge_val = result.get(judge_key, 'a')
                confidence_val = result.get(confidence_key, None)
                
                if judge_val not in ['a', 'b', 'c']:
                    judge_val = 'a'
                
                judges.append(judge_val)
                confidences.append(confidence_val)
            
            judge_str = ''.join(judges)
            
            return {
                'row': row,
                'error': False,
                'judge': judge_str,
                'explanation': result.get("explanation", ""),
                'judges': judges,
                'confidences': confidences,
                'issue_details': [],
                'student_outputs': [],
                'total_score': None,
                'global_comment': None
            }
    except Exception as e:
        return {
            'row': row,
            'error': True,
            'judge': 'ERROR',
            'explanation': f'处理失败: {str(e)}',
            'judges': [],
            'confidences': []
        }

def process_excel_file():
    """Main function to process the Excel file with concurrent API calls"""
    # Load workbook - keep_vba=False to avoid issues with embedded objects
    # We'll save to a new file to avoid corrupting the original
    wb = openpyxl.load_workbook(EXCEL_FILE, keep_vba=False)
    ws = wb.active
    
    # Find column indices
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
    
    # 若无 judge 列则自动创建，保证一键运行即可跑完全程并生成报告
    correct_answer_col = headers['正确答案']
    if 'judge' not in headers:
        judge_col = correct_answer_col + 1
        ws.cell(row=1, column=judge_col).value = 'judge'
        headers['judge'] = judge_col
        print("Auto-created 'judge' column (AI 判断结果将写入此列).")
    else:
        judge_col = headers['judge']
    
    image_col = headers['image']
    
    # Setup explanation column (confidence columns will be created dynamically)
    if 'explanation' not in headers:
        # Find the last column after judge
        explanation_col = judge_col + 1
        # Check if there are existing confidence columns
        for i in range(1, 9):  # Support up to 8 characters
            if f'confidence{i}' in headers:
                explanation_col = max(explanation_col, headers[f'confidence{i}'] + 1)
        ws.cell(row=1, column=explanation_col).value = 'explanation'
        headers['explanation'] = explanation_col
    else:
        explanation_col = headers['explanation']
    
    # Determine how many rows to process
    max_row_to_process = ws.max_row + 1
    if MAX_ROWS is not None:
        max_row_to_process = min(2 + MAX_ROWS, ws.max_row + 1)  # 2 because row 1 is header
        print(f"\n[!] TESTING MODE: Processing only first {MAX_ROWS} rows (rows 2-{max_row_to_process-1})")
        print(f"   To process all rows, set MAX_ROWS = None in the configuration section\n")
    else:
        print(f"\nProcessing all {ws.max_row - 1} rows with {MAX_WORKERS} concurrent workers...\n")
    
    # Prepare row data for processing
    rows_to_process = list(range(2, max_row_to_process))
    row_data_list = [(row, ws, image_col, correct_answer_col, headers) for row in rows_to_process]
    
    # Process rows concurrently
    results = {}
    completed = 0
    total = len(rows_to_process)
    start_time = time.time()
    
    # Token usage statistics (thread-safe)
    token_stats = {
        'total_input_tokens': 0,
        'total_output_tokens': 0,
        'total_tokens': 0,
        'request_count': 0,
        'lock': Lock()
    }
    
    print(f"Starting concurrent processing of {total} rows with {MAX_WORKERS} workers...\n")
    
    # Submit all tasks immediately for maximum concurrency
    # ThreadPoolExecutor will manage the actual concurrent execution
    # All tasks are submitted at once - no delay for maximum efficiency
    # The thread pool will manage concurrent execution (max MAX_WORKERS at a time)
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        # Submit all tasks immediately - true concurrent processing
        future_to_row = {}
        for row_data in row_data_list:
            future = executor.submit(process_single_row, row_data)
            future_to_row[future] = row_data[0]
        
        print(f"All {total} tasks submitted. Processing concurrently with {MAX_WORKERS} workers...\n")
        
        # Process completed tasks as they finish (as_completed returns futures in completion order)
        # This allows us to process results immediately without waiting for all tasks
        for future in as_completed(future_to_row):
            row = future_to_row[future]
            try:
                result = future.result()
                results[row] = result
                completed += 1
                
                # Aggregate token usage statistics
                if '_token_usage' in result:
                    token_usage = result['_token_usage']
                    if token_usage.get('input') is not None:
                        token_stats['total_input_tokens'] += token_usage['input']
                    if token_usage.get('output') is not None:
                        token_stats['total_output_tokens'] += token_usage['output']
                    if token_usage.get('total') is not None:
                        token_stats['total_tokens'] += token_usage['total']
                    token_stats['request_count'] += 1
                
                # Print progress
                if result['error']:
                    print(f"[{completed}/{total}] Row {row}: ERROR - {result['explanation'][:50]}")
                else:
                    confs = result.get('confidences', [])
                    conf_str = f" (置信度: {'/'.join(str(c) if c is not None else 'N' for c in confs)})" if confs else ""
                    # Show reasons if available
                    issue_details = result.get('issue_details', [])
                    reasons_str = ""
                    if issue_details:
                        # Filter out None values and show non-empty reasons
                        valid_reasons = []
                        for r in issue_details:
                            if r is not None:
                                r_str = str(r).strip()
                                if r_str and r_str.lower() not in ['null', 'none', '']:
                                    valid_reasons.append(r_str)
                        if valid_reasons:
                            reasons_str = f" | 原因: {'; '.join(str(r)[:50] for r in valid_reasons[:3])}"  # Show first 3 reasons, max 50 chars each
                    print(f"[{completed}/{total}] Row {row}: {result['judge']}{conf_str}{reasons_str}")
                
                # Show progress every 10 rows or at the end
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
        
        # Write judge string
        ws.cell(row=row, column=judge_col).value = result['judge']
        
        # Write confidences (support up to 8 characters)
        confidences = result.get('confidences', [])
        for i, conf in enumerate(confidences[:8], 1):
            conf_col_key = f'confidence{i}'
            if conf_col_key not in headers:
                # Create column if it doesn't exist
                if i == 1:
                    conf_col = judge_col + 1
                else:
                    prev_conf_col = headers.get(f'confidence{i-1}')
                    conf_col = prev_conf_col + 1 if prev_conf_col else judge_col + i
                ws.cell(row=1, column=conf_col).value = conf_col_key
                headers[conf_col_key] = conf_col
            else:
                conf_col = headers[conf_col_key]
            
            # Ensure confidence is a number before writing - STRICT validation
            final_conf = None
            if conf is not None:
                if isinstance(conf, str):
                    # STRICT: Only accept if string is purely numeric
                    import re
                    if re.match(r'^\d+\.?\d*$', str(conf).strip()):
                        try:
                            final_conf = float(str(conf).strip())
                        except (ValueError, TypeError):
                            final_conf = None
                    else:
                        # If string contains any text, reject it completely
                        # This prevents writing text to confidence column
                        final_conf = None
                elif isinstance(conf, (int, float)):
                    final_conf = float(conf)
                else:
                    # Not a valid type, reject
                    final_conf = None
                
                # Validate and clamp range (0-100)
                if final_conf is not None:
                    if final_conf < 0:
                        final_conf = 0
                    elif final_conf > 100:
                        final_conf = 100
                    # Round to integer
                    final_conf = int(round(final_conf))
            
            # Only write if we have a valid number, otherwise write None
            ws.cell(row=row, column=conf_col).value = final_conf
        
        # Write student outputs (optional, for debugging)
        student_outputs = result.get('student_outputs', [])
        for i, output in enumerate(student_outputs[:8], 1):
            output_col_key = f'student_output{i}'
            if output_col_key not in headers:
                # Find position after last confidence column
                last_col = max([headers.get(f'confidence{j}', 0) for j in range(1, 9)] + [judge_col])
                output_col = last_col + i
                ws.cell(row=1, column=output_col).value = output_col_key
                headers[output_col_key] = output_col
            else:
                output_col = headers[output_col_key]
            ws.cell(row=row, column=output_col).value = output
        
        # Write error reasons (issue_details) to Excel
        issue_details = result.get('issue_details', [])
        # Always create reason columns based on number of characters in judge string
        num_chars_in_judge = len(result.get('judge', ''))
        if num_chars_in_judge > 0:
            # Create reason columns for all characters, even if issue_details is empty
            for i in range(1, min(num_chars_in_judge + 1, 9)):
                reason_col_key = f'reason_{i}'
                if reason_col_key not in headers:
                    # Find position after last output column
                    last_col = max([headers.get(f'student_output{j}', 0) for j in range(1, 9)] + 
                                  [headers.get(f'confidence{j}', 0) for j in range(1, 9)] + 
                                  [judge_col])
                    reason_col = last_col + i
                    ws.cell(row=1, column=reason_col).value = reason_col_key
                    headers[reason_col_key] = reason_col
                else:
                    reason_col = headers[reason_col_key]
                
                # Write reason if available, otherwise None
                reason = issue_details[i-1] if i <= len(issue_details) else None
                ws.cell(row=row, column=reason_col).value = reason if reason else None
        
        # Note: total_score is no longer written (removed as requested)
        
        # Write AI judgment results to biezi_ai and cuozi_ai columns
        judges = result.get('judges', [])
        for i, judgment in enumerate(judges[:8], 1):
            # Determine biezi_ai and cuozi_ai values based on judgment
            # a (正确): biezi_ai=0, cuozi_ai=0
            # b (别字): biezi_ai=1, cuozi_ai=0
            # c (错字): biezi_ai=0, cuozi_ai=1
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
                # Unknown judgment, set to None
                biezi_ai_val = None
                cuozi_ai_val = None
            
            # Write biezi_ai column
            biezi_ai_col_key = f'biezi_ai_{i}'
            if biezi_ai_col_key not in headers:
                # Find position - try to place after original biezi columns if they exist
                original_biezi_col = headers.get(f'biezi_{i}')
                if original_biezi_col:
                    biezi_ai_col = original_biezi_col + 1
                else:
                    # Find last column and add after it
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
            
            # Write cuozi_ai column
            cuozi_ai_col_key = f'cuozi_ai_{i}'
            if cuozi_ai_col_key not in headers:
                # Place right after biezi_ai column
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
        
        # Write explanation/global_comment (完整评论)
        explanation_text = result.get('global_comment', '')
        if not explanation_text:
            explanation_text = result.get('explanation', '')
        # Ensure we write the complete comment
        ws.cell(row=row, column=explanation_col).value = explanation_text if explanation_text else None
    
    # Save the workbook
    # Use a safer method: copy original file and update values to preserve images
    # This avoids "I/O operation on closed file" errors
    output_file = EXCEL_FILE.replace('.xlsx', '_graded.xlsx')
    
    try:
        # Method: Copy original and update values (preserves images and avoids file handle issues)
        print("   Saving results...")
        temp_file = EXCEL_FILE.replace('.xlsx', '_temp_save.xlsx')
        shutil.copy(EXCEL_FILE, temp_file)
        
        # Load the copy
        wb_temp = openpyxl.load_workbook(temp_file, keep_vba=False)
        ws_temp = wb_temp.active
        
        # Copy all cell values from our processed worksheet
        max_col = max(ws.max_column, ws_temp.max_column)
        for row_idx in range(1, ws.max_row + 1):
            for col_idx in range(1, max_col + 1):
                cell_value = ws.cell(row=row_idx, column=col_idx).value
                if cell_value is not None:
                    ws_temp.cell(row=row_idx, column=col_idx).value = cell_value
        
        # Save the updated copy
        wb_temp.save(output_file)
        wb_temp.close()
        
        # Clean up temp file
        try:
            os.remove(temp_file)
        except:
            pass
        
        print(f"\n✓ Results saved to {output_file} (images preserved)")
        print(f"\n{'='*60}")
        print(f"  批改完成 - {GEMINI_MODEL_NAME}")
        print(f"  输出文件: {output_file}")
        print(f"  批改行数: {total} 行")
        print(f"{'='*60}\n")
        
        # Display token usage statistics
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
        print(f"\n✗ Failed to save: {e}")
        print("   Please check file permissions and disk space")
        import traceback
        traceback.print_exc()
    finally:
        try:
            wb.close()
        except:
            pass

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="中文错别字批改（Gemini Vision）")
    parser.add_argument(
        "--excel",
        default=None,
        metavar="PATH",
        help="输入 Excel 路径（默认当前目录下 sample.xlsx）",
    )
    parser.add_argument(
        "--max-rows",
        type=int,
        default=None,
        metavar="N",
        help="仅处理前 N 行数据（不含表头）；不传则处理全部",
    )
    args = parser.parse_args()
    if args.excel:
        EXCEL_FILE = args.excel
    if args.max_rows is not None:
        MAX_ROWS = args.max_rows

    if not GEMINI_API_KEY or GEMINI_API_KEY == "your-gemini-api-key-here":
        print("Error: GEMINI_API_KEY environment variable not set!")
        print("Please set it using: set GEMINI_API_KEY=your_key_here (Windows)")
        print("Or replace GEMINI_API_KEY in the script directly.")
        exit(1)

    process_excel_file()

