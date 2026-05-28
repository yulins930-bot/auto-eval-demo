"""
Math Homework Grading System
Automatically grades math homework using Google Gemini 3 Flash Preview API by comparing
student answer images against correct answer text descriptions.
"""

import os
import sys
import json
import base64
import io
import hashlib
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
import requests
import google.generativeai as genai
from PIL import Image as PILImage
import pandas as pd
from bs4 import BeautifulSoup


# Configuration
MODEL_NAME = "gemini-3-flash-preview"  # Google Gemini 3.0 Flash model
MAX_RETRIES = 3
REQUEST_TIMEOUT = 60

# Test mode: Set to a number to only process first N rows, or None to process all rows
# Example: TEST_ROWS = 3  # Only process first 3 rows
#          TEST_ROWS = None  # Process all rows
TEST_ROWS = None

# Concurrency settings
MAX_WORKERS = 5  # Number of concurrent threads for processing student answers


def get_gemini_client():
    """Initialize Gemini client with API key from environment."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY environment variable is not set. "
            "Please set it using: $env:GEMINI_API_KEY='your-key' (PowerShell) "
            "or export GEMINI_API_KEY='your-key' (macOS/Linux)"
        )
    genai.configure(api_key=api_key)
    return genai.GenerativeModel(MODEL_NAME)


def extract_text_from_html(html_content: str) -> str:
    """
    Extract plain text from HTML content, preserving mathematical content.
    
    Args:
        html_content: HTML-formatted string
    
    Returns:
        Plain text with HTML tags removed
    """
    if pd.isna(html_content) or not html_content:
        return ""
    
    try:
        # Parse HTML
        soup = BeautifulSoup(str(html_content), 'html.parser')
        
        # Extract text, preserving structure
        text = soup.get_text(separator=' ', strip=True)
        
        # Clean up multiple spaces
        text = re.sub(r'\s+', ' ', text)
        
        # Decode HTML entities
        text = text.replace('&deg;', '°')
        text = text.replace('&nbsp;', ' ')
        
        return text.strip()
    except Exception as e:
        print(f"Warning: Error extracting text from HTML: {e}")
        # Fallback: try to remove HTML tags with regex
        text = re.sub(r'<[^>]+>', ' ', str(html_content))
        text = re.sub(r'\s+', ' ', text)
        return text.strip()


def download_image_from_url(url: str) -> Optional[bytes]:
    """
    Download image from URL.
    
    Args:
        url: Image URL
    
    Returns:
        Image bytes or None if download fails
    """
    try:
        response = requests.get(url, timeout=30, stream=True)
        response.raise_for_status()
        return response.content
    except Exception as e:
        print(f"Warning: Failed to download image from {url}: {e}")
        return None


def image_to_base64(image_bytes: bytes) -> str:
    """Convert image bytes to base64 string."""
    return base64.b64encode(image_bytes).decode('utf-8')


def prepare_image_for_api(image_bytes: bytes) -> PILImage.Image:
    """
    Prepare image for Gemini API.
    Returns PIL Image object.
    """
    try:
        img = PILImage.open(io.BytesIO(image_bytes))
        # Convert to RGB if necessary
        if img.mode in ('RGBA', 'LA', 'P'):
            rgb_img = PILImage.new('RGB', img.size, (255, 255, 255))
            if img.mode == 'P':
                img = img.convert('RGBA')
            rgb_img.paste(img, mask=img.split()[-1] if img.mode in ('RGBA', 'LA') else None)
            img = rgb_img
        elif img.mode != 'RGB':
            img = img.convert('RGB')
        return img
    except Exception as e:
        print(f"Warning: Error processing image: {e}")
        # Fallback: try to use as-is
        try:
            return PILImage.open(io.BytesIO(image_bytes)).convert('RGB')
        except:
            raise ValueError(f"Failed to process image: {e}")


def extract_grading_rubric(model, correct_answer_text: str, question_id: str, max_score: float = 10.0) -> str:
    """
    Extract grading rubric from correct answer text (only called once per question).
    
    Args:
        model: Gemini model instance
        correct_answer_text: Plain text of correct answer
        question_id: Question identifier for tracking
        max_score: Maximum score for this question
    
    Returns:
        Grading rubric text
    """
    prompt = f"""你是一名中国国内数学阅卷老师，需要从标准答案文本中提取统一的评分标准。

我将提供标准答案文本：

【标准答案文本】
{correct_answer_text}

题目编号：{question_id}

我将提供一张图片：

Image A：标准答案图（正确作图、必要辅助线、关键标注、标准推理）

题目编号：{question_id}

你的任务是：
从标准答案文本中提取统一的评分标准，这个标准将用于批改所有学生的答案。

评分原则：
- 默认总分 {max_score} 分
- 若标准答案文本中明确体现了小问结构或分值倾向，请按"小问"拆分给分
- 必须支持部分分：作图对但证明不完整、思路对但缺关键依据、标注缺失但关系画对等

请从标准答案文本中提取"小问评分点"：

对每一小问：
- 提取 2–5 个可判定给分点
- 每个给分点必须是文本中可见证据（如：提到了某条关键辅助线、标出了平行/垂直/等长关系、写出了关键关系或结论、出现"由……得……"这类推理语句）

对每个给分点，请给出：
- 给分点编号（如 Q1-P1、Q2-P2）
- 给分点内容（一句话）
- 标准答案中的证据特征（你在文本中看到什么）
- 分值（整数或 0.5 分）
- 允许的等价表现（如不同辅助线、等价推理）

所有给分点分值之和 = {max_score} 分
允许不同小问分值不均等

输出格式：

【题目编号】{question_id}

【评分标准】

【第（1）问】
Q1-P1：给分点内容 - 分值 X 分 - 标准答案中的证据特征 - 允许的等价表现
Q1-P2：给分点内容 - 分值 X 分 - 标准答案中的证据特征 - 允许的等价表现
...

【第（2）问】（如果有）
Q2-P1：给分点内容 - 分值 X 分 - 标准答案中的证据特征 - 允许的等价表现
...

【总分】{max_score} 分

现在请从标准答案文本中提取评分标准："""
    
    try:
        response = model.generate_content(
            prompt,
            generation_config=genai.types.GenerationConfig(
                max_output_tokens=2000,
                temperature=0.2
            )
        )
        
        return response.text
    except Exception as e:
        print(f"Error extracting grading rubric: {e}")
        return f"评分标准提取失败: {str(e)}"


def grade_answer_with_rubric(model, student_answer_image: bytes, 
                             grading_rubric: str, question_id: str, max_score: float = 10.0) -> Dict:
    """
    Grade student answer using pre-extracted grading rubric.
    
    Args:
        model: Gemini model instance
        student_answer_image: Bytes of student answer image
        grading_rubric: Pre-extracted grading rubric text
        question_id: Question identifier for tracking
    
    Returns:
        Dictionary with grading results
    """
    
    # Prepare student answer image
    image_b = prepare_image_for_api(student_answer_image)
    
    # Construct the prompt using pre-extracted rubric
    prompt = f"""你是一名中国国内数学阅卷老师，负责批改"作图 + 证明/推理"的主观题。

题目编号：{question_id}

我将提供：
1. 统一的评分标准（已从标准答案图中提取）
2. 学生作答图（Image B）

【评分标准】
{grading_rubric}

【学生作答图】
Image B：学生作答图（学生作图、辅助线、标注、推理书写）

你的任务是：
使用上述统一的评分标准，对照学生作答图进行批改。
不得补充题外信息，不得替学生脑补未写出的推理。
如关键信息看不清，请明确写"看不清 / 无法判定"，并保守给分。

评分原则：

必须严格按照上述评分标准进行批改，不得修改评分标准。

必须支持部分分：
- 作图对、证明不完整
- 思路对、缺关键依据
- 标注缺失但关系画对
都应合理给部分分

对照批改学生答案图（逐小问）

阅读 Image B，按小问、按给分点逐一判定：

达成：给满分

部分达成：给部分分（说明缺失之处）

未达成：0 分

无法判定：保守给 0 或最多 0.5 分（仅在学生文字明确但图像不清时）

每个给分点必须输出：

判定结果 + 得分

学生证据（具体指出图中位置 / 文字 / 符号）

扣分理由（一句话，必须可核对）

3）输出结果

请输出以下内容：

各小问得分

总分 /{max_score}

一句话总评
（如：作图基本正确，但关键推理依据缺失，证明不完整）

3 条改进建议（面向学生，短句）

4）输出格式（必须严格遵守）

注意：评分标准已在上面提供，不需要重新提取。

A. 逐点评分（学生对照）

必须详细列出每个给分点的得分情况，格式如下：

小问	给分点	满分	得分	判定	学生证据（位置/文字/符号）	扣分理由
（1）	Q1-P1	1	1	达成	…	—
（1）	Q1-P2	1	0.5	部分达成	…	…
（2）	Q2-P1	2	0	未达成	…	…

注意：必须明确说明每个给分点得了多少分，为什么得分或扣分，以及学生在图中哪些位置体现了该给分点。

C. 汇总

第（1）问：X 分

第（2）问：X 分

总分：X /{max_score}

总评：……
建议：
1）……
2）……
3）……

5）阅卷规则（必须遵守）

只看图上信息：学生没写、没画的内容不能补。

图形小误差不扣分：线歪、点不准不影响；对象画错必须扣。

符号优先：有符号即视为明确；无符号但文字说明也可给分。

等价推理可给分：只要逻辑闭环、图或文字中可见。

看不清要说明：并保守给分。

现在开始批改：
使用上述统一的评分标准，对照学生作答图（Image B）进行批改。

【重要说明 - explanation字段的要求】

explanation字段必须重点解释"学生答案（Image B）为什么得到这个分数"，而不是解释标准答案。

必须包含以下内容：

1. 总分和步骤分：
   - 首先明确给出总分：X/{max_score}
   - 然后列出每个小问的得分：第（1）问 X 分，第（2）问 X 分（如果有多个小问）
   - 详细列出每个给分点的得分情况：
     * 给分点 Q1-P1：得分 X/满分 X（例如：1/1 或 0.5/1）
     * 给分点 Q1-P2：得分 X/满分 X
     * ...（列出所有给分点）

2. 学生答案的得分原因（重点）：
   - 对于每个给分点，明确说明：
     * 学生在图中哪些位置、文字或符号体现了该给分点
     * 为什么给了这个分数（得分的原因或扣分的原因）
     * 如果扣分，具体说明学生答案中缺失了什么、哪里不正确、或哪里不清晰
   - 重点对比：学生的答案与标准答案的差异，以及这些差异如何影响得分

3. 不要只是描述标准答案，而要解释学生答案的得分情况。

示例格式：
---
【总分】1.5/{max_score}

【步骤分】
第（1）问：1.5分
- Q1-P1（画辅助线）：得分 1/1，学生正确画出了辅助线XX，位置在图中XX处
- Q1-P2（标注平行）：得分 0.5/1，学生画出了平行关系但未标注符号，扣0.5分
- Q1-P3（推理过程）：得分 0/2，学生未写出推理过程，缺失关键步骤

【得分说明】
学生答案中：...（具体说明学生做了什么，为什么得分或扣分）
---"""
    
    # Make API call
    try:
        response = model.generate_content(
            [prompt, image_b],
            generation_config=genai.types.GenerationConfig(
                max_output_tokens=4000,
                temperature=0.3
            )
        )
        
        result_text = response.text
        
        # Parse the result to extract key information
        # Try to extract total score
        total_score = None
        judge_text = ""
        reason_text = ""
        explanation_text = result_text
        
        # Look for "总分：X /max_score" pattern (multiple variations)
        score_patterns = [
            rf'总分[：:]\s*(\d+(?:\.\d+)?)\s*/?\s*{max_score}',  # 总分：X /max_score
            r'总分[：:]\s*(\d+(?:\.\d+)?)\s*分',      # 总分：X分
            rf'(\d+(?:\.\d+)?)\s*/?\s*{max_score}\s*分',         # X/max_score分
            rf'得分[：:]\s*(\d+(?:\.\d+)?)\s*/?\s*{max_score}',  # 得分：X/max_score
        ]
        
        for pattern in score_patterns:
            score_match = re.search(pattern, result_text)
            if score_match:
                try:
                    total_score = float(score_match.group(1))
                    # Validate score is reasonable (0-max_score)
                    if 0 <= total_score <= max_score:
                        break
                except (ValueError, IndexError):
                    continue
        
        # Extract summary (总评) - look for more context
        summary_match = re.search(r'总评[：:]([^\n]+(?:\n[^\n]+){0,2})', result_text)
        if summary_match:
            reason_text = summary_match.group(1).strip()
        else:
            # Try to extract from "建议" section or summary
            summary_match = re.search(r'(总评|总结)[：:]([^\n]+)', result_text)
            if summary_match:
                reason_text = summary_match.group(2).strip()
        
        # Format judge field with score
        if total_score is not None:
            # Format as "X/max_score" or "X.X/max_score"
            if total_score == int(total_score):
                judge_text = f"{int(total_score)}/{int(max_score)}"
            else:
                # Format to 1 decimal place
                judge_text = f"{total_score:.1f}/{max_score}"
        else:
            # Fallback: try to extract any numeric score from text
            # Look for patterns like "X分" or "X.5分" in the summary
            fallback_score_match = re.search(r'(\d+(?:\.\d+)?)\s*分', result_text)
            if fallback_score_match:
                try:
                    fallback_score = float(fallback_score_match.group(1))
                    if 0 <= fallback_score <= max_score:
                        total_score = fallback_score
                        if total_score == int(total_score):
                            judge_text = f"{int(total_score)}/{int(max_score)}"
                        else:
                            judge_text = f"{total_score:.1f}/{max_score}"
                except (ValueError, IndexError):
                    pass
            
            # If still no score, use category
            if not total_score:
                if "正确" in result_text or "完全" in result_text:
                    judge_text = "correct"
                elif "部分" in result_text or "不完整" in result_text:
                    judge_text = "partial"
                else:
                    judge_text = "incorrect"
        
        # Ensure explanation's total score matches judge field
        if total_score is not None and judge_text:
            # Update or add total score at the beginning of explanation to ensure consistency
            # Remove any existing "总分：X/max_score" patterns and replace with consistent format
            score_patterns_to_replace = [
                rf'总分[：:]\s*\d+(?:\.\d+)?\s*/?\s*{max_score}',
                r'总分[：:]\s*\d+(?:\.\d+)?\s*分',
                rf'【总分】\s*\d+(?:\.\d+)?\s*/?\s*{max_score}',
                r'【总分】\s*\d+(?:\.\d+)?\s*分',
            ]
            
            # Replace all existing total score patterns
            updated_explanation = explanation_text
            for pattern in score_patterns_to_replace:
                updated_explanation = re.sub(pattern, f'总分：{judge_text}', updated_explanation, flags=re.IGNORECASE)
            
            # If no total score was found, add it at the beginning
            if not re.search(r'总分[：:]', updated_explanation, re.IGNORECASE):
                # Check if there's a "【总分】" section
                if not re.search(r'【总分】', updated_explanation):
                    # Add total score at the beginning
                    updated_explanation = f"【总分】{judge_text}\n\n{updated_explanation}"
                else:
                    # Replace existing 【总分】section
                    updated_explanation = re.sub(r'【总分】[^\n]*', f'【总分】{judge_text}', updated_explanation)
            
            explanation_text = updated_explanation
        
        return {
            "judge": judge_text,
            "reason": reason_text or "已批改",
            "explanation": explanation_text,
            "score": total_score
        }
        
    except Exception as e:
        print(f"Error calling Gemini API: {e}")
        return {
            "judge": "error",
            "reason": f"API调用失败: {str(e)}",
            "explanation": f"处理过程中发生错误: {str(e)}",
            "score": None
        }




def process_single_row(idx: int, row: pd.Series,
                       model, rubric_cache: Dict[str, str],
                       correct_text_cache: Dict[str, str],
                       cache_lock: Lock) -> Tuple[int, Dict]:
    """
    Process a single row (thread-safe).
    
    Returns:
        Tuple of (row_index, result_dict)
    """
    question_id = str(row['题目ID'])
    result = {
        '大模型评分': '',
        '评分理由': '',
        '详细说明': '',
        'score': None
    }
    
    try:
        # Extract correct answer text from HTML
        correct_answer_html = row['正确答案']
        if pd.isna(correct_answer_html) or not correct_answer_html:
            print(f"  [Row {idx + 1}] Warning: Empty or invalid content in '正确答案' column")
            result['大模型评分'] = "error"
            result['评分理由'] = "标准答案缺失"
            result['详细说明'] = "无法提取标准答案文本"
            return (idx, result)
        
        # Extract plain text from HTML
        correct_answer_text = extract_text_from_html(correct_answer_html)
        if not correct_answer_text:
            print(f"  [Row {idx + 1}] Warning: Failed to extract text from HTML")
            result['大模型评分'] = "error"
            result['评分理由'] = "标准答案文本提取失败"
            result['详细说明'] = "无法从HTML中提取文本内容"
            return (idx, result)
        
        # Get max score for this question
        max_score = row.get('满分', 10.0)
        if pd.isna(max_score):
            max_score = 10.0
        else:
            max_score = float(max_score)
        
        # Get or extract grading rubric for this question (thread-safe)
        with cache_lock:
            if question_id not in rubric_cache:
                print(f"  [Row {idx + 1}] Extracting grading rubric for question {question_id} (first time)...")
                
                # Cache the correct answer text for this question
                correct_text_cache[question_id] = correct_answer_text
                
                # Extract grading rubric (outside lock to avoid blocking)
                rubric = extract_grading_rubric(model, correct_answer_text, question_id, max_score)
                rubric_cache[question_id] = rubric
                print(f"  [Row {idx + 1}] Grading rubric extracted and cached for question {question_id}")
            else:
                # Verify that the standard answer text is consistent
                cached_text = correct_text_cache.get(question_id, "")
                if correct_answer_text.strip() != cached_text.strip():
                    print(f"  [Row {idx + 1}] Warning: Standard answer text differs for question {question_id}, using cached version")
                
                print(f"  [Row {idx + 1}] Using cached grading rubric for question {question_id}")
                rubric = rubric_cache[question_id]
        
        # Download student answer image
        answer_url = row['切图']
        if pd.isna(answer_url) or not answer_url:
            print(f"  [Row {idx + 1}] Warning: Empty or invalid URL in '切图' column")
            result['大模型评分'] = "error"
            result['评分理由'] = "学生答案URL缺失"
            result['详细说明'] = "无法获取学生答案图片URL"
            return (idx, result)
        
        student_image = download_image_from_url(answer_url)
        if student_image is None:
            print(f"  [Row {idx + 1}] Warning: Failed to download student answer image")
            result['大模型评分'] = "error"
            result['评分理由'] = "学生答案图下载失败"
            result['详细说明'] = f"无法从URL下载图片: {answer_url}"
            return (idx, result)
        
        # Grade the answer using cached rubric
        print(f"  [Row {idx + 1}] Grading answer...")
        grading_result = grade_answer_with_rubric(model, student_image, rubric, question_id, max_score)
        
        result['大模型评分'] = grading_result['judge']
        result['评分理由'] = grading_result['reason']
        result['详细说明'] = grading_result['explanation']
        result['score'] = grading_result['score']
        
        # Debug output
        if result['score'] is not None:
            print(f"  [Row {idx + 1}] Score: {result['score']}/{max_score} - 大模型评分: {result['大模型评分']}")
        else:
            print(f"  [Row {idx + 1}] Result: {result['大模型评分']} (score extraction failed)")
            # Try to extract score from explanation text as fallback
            score_in_text = re.search(rf'(\d+(?:\.\d+)?)\s*/?\s*{max_score}', result['详细说明'])
            if score_in_text:
                try:
                    extracted_score = float(score_in_text.group(1))
                    if 0 <= extracted_score <= max_score:
                        if extracted_score == int(extracted_score):
                            result['大模型评分'] = f"{int(extracted_score)}/{int(max_score)}"
                        else:
                            result['大模型评分'] = f"{extracted_score:.1f}/{max_score}"
                        print(f"  [Row {idx + 1}] Extracted score from text: {extracted_score}/{max_score}")
                except:
                    pass
    
    except Exception as e:
        print(f"  [Row {idx + 1}] Error: {e}")
        result['大模型评分'] = "error"
        result['评分理由'] = f"处理错误: {str(e)}"
        result['详细说明'] = f"处理过程中发生异常: {str(e)}"
    
    return (idx, result)


def process_excel_file(input_file: str, output_file: str, test_rows: Optional[int] = None):
    """
    Process Excel file and grade all rows.
    
    Args:
        input_file: Path to input Excel file
        output_file: Path to output Excel file
        test_rows: If specified, only process the first N rows (for testing)
    """
    print(f"Loading Excel file: {input_file}")
    
    # Read with pandas for easier column access
    df = pd.read_excel(input_file)
    
    # Validate required columns
    required_columns = ['题目ID', '正确答案', '切图']
    missing_columns = [col for col in required_columns if col not in df.columns]
    if missing_columns:
        raise ValueError(f"Missing required columns: {missing_columns}")
    
    # Ensure output columns exist with string dtype
    if '大模型评分' not in df.columns:
        df['大模型评分'] = ''
    else:
        # Convert to string type if it exists but is numeric
        df['大模型评分'] = df['大模型评分'].astype(str)
    
    if '评分理由' not in df.columns:
        df['评分理由'] = ''
    else:
        df['评分理由'] = df['评分理由'].astype(str)
    
    if '详细说明' not in df.columns:
        df['详细说明'] = ''
    else:
        df['详细说明'] = df['详细说明'].astype(str)
    
    # Explicitly set dtype to object (string) to avoid type conflicts
    df['大模型评分'] = df['大模型评分'].astype('object')
    df['评分理由'] = df['评分理由'].astype('object')
    df['详细说明'] = df['详细说明'].astype('object')
    
    # Initialize Gemini model
    print("Initializing Gemini model...")
    model = get_gemini_client()
    
    total_rows = len(df)
    
    # Apply test mode if specified
    if test_rows is not None:
        if test_rows > 0:
            df = df.head(test_rows)
            total_rows = len(df)
            print(f"TEST MODE: Processing only first {test_rows} row(s)...")
        else:
            print("Warning: test_rows must be > 0, processing all rows")
    else:
        print(f"Processing {total_rows} rows...")
    
    # Cache for grading rubrics (key: question_id, value: rubric_text)
    rubric_cache: Dict[str, str] = {}
    # Cache for correct answer text (key: question_id, value: text)
    correct_text_cache: Dict[str, str] = {}
    # Lock for thread-safe cache access
    cache_lock = Lock()
    
    # Prepare tasks for concurrent processing
    tasks = []
    for idx, row in df.iterrows():
        tasks.append((idx, row))
    
    print(f"Starting concurrent processing with {MAX_WORKERS} workers...")
    
    # Process rows concurrently
    results = {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        # Submit all tasks
        future_to_idx = {
            executor.submit(
                process_single_row,
                idx, row,
                model, rubric_cache, correct_text_cache, cache_lock
            ): idx
            for idx, row in tasks
        }
        
        # Collect results as they complete
        completed = 0
        for future in as_completed(future_to_idx):
            completed += 1
            idx = future_to_idx[future]
            try:
                row_idx, result = future.result()
                results[row_idx] = result
                print(f"Completed {completed}/{total_rows} rows")
            except Exception as e:
                print(f"  [Row {idx + 1}] Exception occurred: {e}")
                results[idx] = {
                    '大模型评分': "error",
                    '评分理由': f"处理异常: {str(e)}",
                    '详细说明': f"处理过程中发生异常: {str(e)}",
                    'score': None
                }
    
    # Update dataframe with results
    for idx, result in results.items():
        df.at[idx, '大模型评分'] = result['大模型评分']
        df.at[idx, '评分理由'] = result['评分理由']
        df.at[idx, '详细说明'] = result['详细说明']
    
    # Save results
    print(f"\nSaving results to {output_file}...")
    df.to_excel(output_file, index=False)
    print("Done!")


def main():
    """Main entry point."""
    if len(sys.argv) > 1:
        input_file = sys.argv[1]
    else:
        input_file = "sample.xlsx"
    
    if not os.path.exists(input_file):
        print(f"Error: Input file '{input_file}' not found.")
        sys.exit(1)
    
    # Generate output filename
    input_path = Path(input_file)
    if TEST_ROWS is not None:
        output_file = input_path.stem + f"_test{TEST_ROWS}_graded" + input_path.suffix
    else:
        output_file = input_path.stem + "_graded" + input_path.suffix
    
    try:
        process_excel_file(input_file, output_file, test_rows=TEST_ROWS)
    except Exception as e:
        print(f"Fatal error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()