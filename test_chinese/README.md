# Chinese Homework Grading System

This script uses GPT-4 Vision API to automatically grade Chinese homework by comparing student handwritten answers with correct answers.

## Setup

1. **Install Python** (if not already installed)
   - Download from https://www.python.org/downloads/
   - Make sure to check "Add Python to PATH" during installation

2. **Install required packages**
   ```bash
   pip install -r requirements.txt
   ```

3. **Set up OpenAI API Key**
   
   Option 1: Set as environment variable (Windows PowerShell)
   ```powershell
   $env:OPENAI_API_KEY="your-api-key-here"
   ```
   
   Option 2: Set as environment variable (Windows CMD)
   ```cmd
   set OPENAI_API_KEY=your-api-key-here
   ```
   
   Option 3: Edit the script directly
   - Open `grade_homework.py`
   - Replace `os.getenv('OPENAI_API_KEY')` with your API key string

## Usage

1. Place your Excel file (`sample.xlsx`) in the same directory
2. Make sure the Excel file has:
   - `image` column: Contains embedded images with pinyin and student answers
   - `正确答案` column: Contains the correct Chinese characters
   - `judge` column: Will be populated with results (1, 0, or "ERROR")

3. Run the script:
   ```bash
   python grade_homework.py
   ```

4. Results will be saved to `sample_graded.xlsx`

## How it works

1. **Image Extraction**: Extracts embedded images from the `image` column
2. **OCR & Analysis**: Uses GPT-4 Vision API to:
   - Identify the two pinyin in the image
   - Read the student's handwritten Chinese characters in each answer box
   - Compare with the correct answer
3. **Grading**: 
   - `1` if both answers are correct (both Chinese characters match)
   - `0` if any answer is wrong
   - `ERROR` if OCR fails or image cannot be processed
4. **Explanation**: Provides detailed explanation in the `explanation` column

## Excel File Format

Your Excel file should have:
- **`image` column**: Contains embedded images. Each image should show:
  - Two pinyin (拼音)
  - Two answer boxes with student's handwritten Chinese characters
- **`正确答案` column**: Contains the correct answer (two Chinese characters, e.g., "你好" or "苹果")
- **`judge` column**: Will be populated with results (1, 0, or "ERROR")
- **`explanation` column**: Will be created automatically to store detailed explanations

## Testing Setup

Before running the main script, test your setup:
```bash
python test_setup.py
```

This will verify:
- All required packages are installed
- Excel file is readable
- Required columns exist
- Images are found
- API key is configured

## Notes

- The script processes all rows in the Excel file
- Images must be embedded in the Excel cells (not file paths)
- Each image should contain two pinyin and corresponding answer boxes
- The script will create an `explanation` column if it doesn't exist

