"""
Script to grade Chinese homework using GPT-4 Vision API
- Reads images from Excel 'image' column
- Compares student answers with '正确答案'
- Writes results to 'judge' column (1, 0, or "ERROR")
- Includes explanations
"""

import openpyxl
from openpyxl.drawing.image import Image
import base64
import io
import os
import shutil
import time
from openai import OpenAI
import json
from PIL import Image as PILImage
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock

# Configuration
EXCEL_FILE = 'sample.xlsx'
# API Key: Use environment variable if set, otherwise use hardcoded key below
# For better security, use: OPENAI_API_KEY = os.getenv('OPENAI_API_KEY') or 'your-key-here'
OPENAI_API_KEY = os.getenv('OPENAI_API_KEY') or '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'

# Row limit for testing (set to None to process all rows)
# For testing: MAX_ROWS = 5
# For full processing: MAX_ROWS = None
MAX_ROWS = None  # Change to None to process all rows

# Concurrency settings
MAX_WORKERS = 10  # Number of concurrent API calls (adjust based on your API rate limits)
# Note: OpenAI has rate limits, so don't set this too high (5-15 is usually safe)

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

def call_gpt_vision_api(image_base64, correct_answer, num_chars=2, max_retries=3, timeout=120):
    """
    Call GPT-4 Vision API to:
    1. Read pinyin from the image
    2. Read student's handwritten Chinese characters
    3. Judge each character as: correct (a), 别字 (b), or 错字 (c)
    
    Args:
        image_base64: Base64 encoded image
        correct_answer: Correct answer string (2 or 4 characters)
        num_chars: Number of characters to judge (2 or 4)
        max_retries: Maximum number of retry attempts
        timeout: Request timeout in seconds
    """
    client = OpenAI(api_key=OPENAI_API_KEY, timeout=timeout)
    
    # Split correct answer into individual characters
    correct_chars = list(correct_answer.replace(' ', ''))
    if len(correct_chars) != num_chars:
        return {
            "error": "OCR_FAILED",
            "reason": f"正确答案字符数({len(correct_chars)})与预期({num_chars})不匹配"
        }
    
    correct_chars_str = "、".join(correct_chars)
    
    prompt = f"""# Role
你是一位拥有20年经验的资深小学语文教师，擅长识别学生的书写细节，尤其是捕捉由于笔画、结构错误导致的"错字"和因同音/形近导致的"别字"。

# Context
背景：批阅"看拼音写汉字"的作业。
输入：一张包含学生手写答案的图片。**注意：学生在田字格中书写汉字。**
正确答案序列：【{correct_answer}】（共 {num_chars} 个字）
正确答案拆分：{correct_chars_str}

# Task
请按照正确答案的顺序，一一对应地检查图片中学生手写的汉字。

# Definitions (Strict)
请严格基于以下标准进行判罚：
1.  **正确 (Correct - a)**：
    *   字形规范，与正确答案完全一致。
    *   允许正常的手写连笔或轻微的字体风格差异，只要不改变字形结构。

2.  **别字 (Typo - b)**：
    *   学生写了一个**现有的、合法的**汉字，但不是正确答案。
    *   通常是同音字（如"建意"vs"建议"）或形近字（如"未"vs"末"）。
    *   *特征：这个字在字典里能查到，只是用错了地方。*

3.  **错字 (Malformed - c)**：
    *   **这是最需要注意的错误**。学生创造了一个**不存在**的字，或字形结构严重错误。
    *   包含：多笔画、少笔画、部件写错（如"猴"右边写错，"染"上部写成"丸"）、结构错位。
    *   *特征：这个字在字典里通常查不到，是笔画层面的错误。*

# Step-by-Step Reasoning
在生成JSON之前，请先进行内部视觉分析（Thinking Process）：
1.  **定位**：根据正确答案的数量，在图片中找到对应的{num_chars}个手写区域。
2.  **笔画比对**：将学生的手写笔迹与标准印刷体汉字进行**像素级**比对。重点检查容易出错的偏旁、点、横、撇、捺。
3.  **归类**：
    *   如果是合法汉字但意思不对 -> 别字(b)
    *   如果结构不对、部件错误、非合法汉字 -> 错字(c)
    *   如果完全匹配 -> 正确(a)

# Output Format
请严格返回以下JSON格式。**所有字段都是必需的，不能省略！**

**重要要求**：
1. **confidence字段**：**必须是0-100之间的整数（纯数字），不能是文本！**表示你对手写汉字识别的自信程度
   - 100: 非常确定，手写清晰易识别
   - 80-99: 比较确定，手写较清晰
   - 60-79: 基本确定，手写可识别但有些模糊
   - 40-59: 不太确定，手写模糊或难以识别
   - 0-39: 非常不确定，几乎无法识别手写内容
   - **错误示例**：不要写成"学生书写准确"这样的文本，必须写成数字如95
2. **global_comment字段**：必须提供完整的评价，不能为空。这个字段用于总体评论，不要与confidence混淆
3. **每个result对象**：必须包含所有字段（index, pinyin, correct_char, student_output, judgment, issue_detail, confidence）
   - **特别注意**：confidence必须是数字，global_comment是文本，两者完全不同！
4. 如果判断为**错字(c)**，且该字无法用电脑打出来，`student_output` 字段请填入"最接近的汉字"或"?"

```json
{{
  "results": ["""
    
    # Build results array examples
    results_examples = []
    for i in range(1, num_chars + 1):
        char_idx = i - 1
        correct_char = correct_chars[char_idx] if char_idx < len(correct_chars) else ''
        results_examples.append(f'''    {{
      "index": {i},
      "pinyin": "对应拼音",
      "correct_char": "{correct_char}",
      "student_output": "识别到的学生手写字(如果是错字，填近似字)",
      "judgment": "a或b或c",
      "issue_detail": "如果是b或c，请详细描述错误细节；如果是a，填null",
      "confidence": 95
    }}''')
    
    results_str = ',\n'.join(results_examples)
    
    prompt += f"""
{results_str}
  ],
  "global_comment": "对学生书写整体情况的完整评价，包括书写质量、正确性、需要改进的地方等，至少50字"
}}
```

**再次强调**：
- 每个result对象中的confidence必须是0-100的整数
- global_comment必须提供完整的评价，不能为空或省略
- 所有字段都必须存在，不能缺失

如果图片无法识别或完全空白，请返回：
{{
    "error": "OCR_FAILED",
    "reason": "说明原因"
}}
"""
    
    # Retry logic
    for attempt in range(max_retries):
        try:
            # Try with JSON mode first
            try:
                response = client.chat.completions.create(
                    model="gpt-5.2",  # GPT-4o supports vision (faster and cheaper than gpt-4-vision-preview)
                    messages=[
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "text",
                                    "text": prompt
                                },
                                {
                                    "type": "image_url",
                                    "image_url": {
                                        "url": f"data:image/jpeg;base64,{image_base64}"
                                    }
                                }
                            ]
                        }
                    ],
                    # max_tokens=1000, #gpt 5.2 不支持 max_tokens
                    max_completion_tokens = 1000,
                    temperature=0,  # Set to 0 for deterministic, consistent outputs
                    response_format={"type": "json_object"}
                )
            except Exception as json_error:
                # If JSON mode fails, try without it and parse manually
                if attempt == 0:  # Only print on first attempt
                    print(f"    JSON mode failed, trying without: {json_error}")
                response = client.chat.completions.create(
                    model="gpt-5.2",
                    messages=[
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "text",
                                    "text": prompt
                                },
                                {
                                    "type": "image_url",
                                    "image_url": {
                                        "url": f"data:image/jpeg;base64,{image_base64}"
                                    }
                                }
                            ]
                        }
                    ],
                    # max_tokens=1000, #gpt 5.2 不支持 max_tokens
                    max_completion_tokens = 1000,
                    temperature=0  # Set to 0 for deterministic, consistent outputs
                )
        
            result_text = response.choices[0].message.content
            
            # Try to parse as JSON
            try:
                result = json.loads(result_text)
            except json.JSONDecodeError:
                # If not JSON, try to extract JSON from text (handle code blocks)
                import re
                # Try to extract JSON from markdown code blocks
                json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', result_text, re.DOTALL)
                if not json_match:
                    # Try without code blocks
                    json_match = re.search(r'\{.*\}', result_text, re.DOTALL)
                if json_match:
                    try:
                        result = json.loads(json_match.group(1) if json_match.lastindex else json_match.group())
                    except json.JSONDecodeError:
                        result = {
                            "error": "OCR_FAILED",
                            "reason": f"JSON解析失败: {result_text[:200]}"
                        }
                else:
                    # Fallback: create result from text
                    result = {
                        "error": "OCR_FAILED",
                        "reason": f"无法找到JSON格式: {result_text[:200]}"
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
        
        # Determine number of characters by checking biezi and cuozi columns
        num_chars = 2  # Default to 2
        for i in [1, 2, 3, 4]:
            biezi_col = headers.get(f'biezi_{i}')
            cuozi_col = headers.get(f'cuozi_{i}')
            if biezi_col or cuozi_col:
                # Check if this character position has data
                if biezi_col:
                    biezi_val = ws.cell(row=row, column=biezi_col).value
                else:
                    biezi_val = None
                if cuozi_col:
                    cuozi_val = ws.cell(row=row, column=cuozi_col).value
                else:
                    cuozi_val = None
                
                # If both are None, we've reached the end
                if biezi_val is None and cuozi_val is None:
                    break
                num_chars = max(num_chars, i)
        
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
        
        # Call GPT Vision API
        result = call_gpt_vision_api(image_base64, str(correct_answer), num_chars=num_chars)
        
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
                
                # Store issue_details and student_outputs but won't write to Excel
                issue_details.append(res.get("issue_detail", None))
                student_outputs.append(res.get("student_output", ""))
            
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
    
    if 'judge' not in headers:
        print("Error: 'judge' column not found!")
        print("Please create a 'judge' column in the Excel file before running the script.")
        print("The script will write AI judgment results (e.g., 'aa', 'bc') to this column.")
        wb.close()
        return
    
    image_col = headers['image']
    correct_answer_col = headers['正确答案']
    judge_col = headers['judge']
    
    # Setup explanation column (confidence columns will be created dynamically)
    if 'explanation' not in headers:
        # Find the last column after judge
        explanation_col = judge_col + 1
        # Check if there are existing confidence columns
        for i in range(1, 5):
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
        print(f"\n⚠ TESTING MODE: Processing only first {MAX_ROWS} rows (rows 2-{max_row_to_process-1})")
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
    
    print(f"Starting concurrent processing of {total} rows...\n")
    
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        # Submit all tasks
        future_to_row = {executor.submit(process_single_row, row_data): row_data[0] 
                         for row_data in row_data_list}
        
        # Process completed tasks
        for future in as_completed(future_to_row):
            row = future_to_row[future]
            try:
                result = future.result()
                results[row] = result
                completed += 1
                
                # Print progress
                if result['error']:
                    print(f"[{completed}/{total}] Row {row}: ERROR - {result['explanation'][:50]}")
                else:
                    confs = result.get('confidences', [])
                    conf_str = f" (置信度: {'/'.join(str(c) if c is not None else 'N' for c in confs)})" if confs else ""
                    print(f"[{completed}/{total}] Row {row}: {result['judge']}{conf_str}")
                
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
        
        # Write confidences (support up to 4 characters)
        confidences = result.get('confidences', [])
        for i, conf in enumerate(confidences[:4], 1):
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
        for i, output in enumerate(student_outputs[:4], 1):
            output_col_key = f'student_output{i}'
            if output_col_key not in headers:
                # Find position after last confidence column
                last_col = max([headers.get(f'confidence{j}', 0) for j in range(1, 5)] + [judge_col])
                output_col = last_col + i
                ws.cell(row=1, column=output_col).value = output_col_key
                headers[output_col_key] = output_col
            else:
                output_col = headers[output_col_key]
            ws.cell(row=row, column=output_col).value = output
        
        # Note: issue_detail and total_score are no longer written (removed as requested)
        
        # Write AI judgment results to biezi_ai and cuozi_ai columns
        judges = result.get('judges', [])
        for i, judgment in enumerate(judges[:4], 1):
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
                    last_col = max([headers.get(f'cuozi_ai_{j}', 0) for j in range(1, 5)] +
                                  [headers.get(f'biezi_ai_{j}', 0) for j in range(1, i)] +
                                  [headers.get(f'total_score', 0)] +
                                  [headers.get(f'issue_detail{j}', 0) for j in range(1, 5)] +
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
                                      [headers.get(f'biezi_ai_{j}', 0) for j in range(1, 5)] +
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
    if not OPENAI_API_KEY:
        print("Error: OPENAI_API_KEY environment variable not set!")
        print("Please set it using: set OPENAI_API_KEY=your_key_here (Windows)")
        print("Or replace OPENAI_API_KEY in the script directly.")
        exit(1)
    
    process_excel_file()

