Math Homework Grading System

This project uses the Google Gemini 3 Flash Preview API to automatically grade math homework with handwritten answers by comparing student answer images against correct answer text descriptions.

The system is designed for Chinese-style subjective math problems, especially:

geometry construction problems,

draw-and-prove questions,

handwritten reasoning with auxiliary lines.

Key feature:
There is no predefined scoring rubric.
The LLM infers grading criteria directly from the correct answer text, then evaluates the student answer image against those inferred criteria and assigns partial credit when appropriate.

Requirements

Python 3.10+ (recommended: 3.11)

Internet access

Google Gemini API key with access to Gemini 3 Flash Preview

Supported OS:

Windows

macOS

Linux

Setup
1. Install Python

Download Python from:
https://www.python.org/downloads/

On Windows, ensure:

✅ “Add Python to PATH”

Verify installation:

python --version
pip --version

2. Install dependencies

(Optional but recommended) create a virtual environment:

python -m venv .venv


Activate it:

Windows (PowerShell)

.\.venv\Scripts\Activate.ps1


macOS / Linux

source .venv/bin/activate


Install required packages:

pip install -r requirements.txt

3. Configure Google Gemini API Key

The script reads the API key from the environment variable GEMINI_API_KEY.

Windows PowerShell

$env:GEMINI_API_KEY="your-api-key-here"


Windows CMD

set GEMINI_API_KEY=your-api-key-here


macOS / Linux

export GEMINI_API_KEY="your-api-key-here"


⚠️ Never hardcode your API key in the repository.

Excel Input Format

Place your Excel file (e.g. sample.xlsx) in the same directory as grade_homework.py.

Required columns
Column	Required	Description
题目ID	Yes	Question identifier. Rows with the same value belong to the same question.
正确答案	Yes	HTML-formatted text containing the correct answer. The script will automatically extract plain text from this column.
切图	Yes	URL linking to the student's handwritten answer image. The image may also contain the question text.

Output columns (auto-created if missing):
大模型评分	Yes	Output column. Will be overwritten with the LLM's numeric score.
评分理由	Yes	Output column. Short justification for the score.
详细说明	Yes	Output column. Detailed, auditable reasoning for the grading decision.

Note: All other columns in the input file will be preserved in the output file.

Data Requirements
Correct answer text (正确答案 column)

Must be HTML-formatted text in the Excel cell.

The script automatically extracts plain text from the HTML, removing tags while preserving the mathematical content.

Should clearly describe:

the correct final diagram or construction,

all necessary auxiliary lines,

key markings (parallel, perpendicular, equal length, angle symbols),

written reasoning if proof steps are expected.

Student answer image (切图 column)

Must be accessible via the provided URL.

Should show:

the question text (if present),

student-drawn diagram,

auxiliary lines and markings,

handwritten reasoning (if any).

Unclear or incomplete images may result in conservative (lower) scores.

Usage

Run the grading script:

python grade_homework.py


After execution:

A new file sample_graded.xlsx is generated.

Each row contains all original columns plus:

大模型评分: numeric score assigned by the LLM (typically 0 to 满分),

评分理由: concise reason for the score,

详细说明: detailed, auditable reasoning for the grading decision.

Grading Logic (Core Design)

For each row, the system performs the following steps:

1. Data extraction

Extracts and converts the HTML-formatted correct answer text to plain text.

Downloads the student answer image from the URL in the 切图 column.

2. Implicit rubric construction (from correct answer text)

The LLM analyzes the correct answer text and infers grading points, such as:

required constructions (e.g. specific auxiliary lines),

required geometric relations (parallel, perpendicular, equal length),

key intermediate conclusions,

final conclusions.

These inferred points form a temporary, question-specific rubric.

3. Visual comparison & partial credit

The LLM compares the student answer image against each inferred grading point and classifies it as:

Fully satisfied

Partially satisfied

Not satisfied

Unclear / not visible

Partial credit is awarded when:

the construction is correct but markings are missing,

reasoning is correct but incomplete,

diagram is correct but explanation is insufficient.

The system does not infer missing steps that are not visible in the student's image.

4. Output generation

For each row, the model outputs:

Final grade (大模型评分): numeric score (typically 0 to 满分),

Short reason (评分理由): one-sentence justification,

Detailed explanation (详细说明): step-by-step comparison suitable for human review.

Embedded LLM Prompt (Conceptual)

The grading behavior is driven by a fixed internal prompt that instructs the LLM to:

Treat the correct answer text as the ground truth reference.

Infer grading criteria directly from that text.

Compare the student image only using visible evidence.

Allow equivalent constructions and alternative valid reasoning paths.

Assign partial credit conservatively when evidence is incomplete or unclear.

Explicitly state uncertainty when an element cannot be judged from the image.

(This prompt logic is implemented in code and does not require manual rubric creation.)

Testing

Before running large batches, test your setup:

python test_setup.py


This verifies:

dependency installation,

Excel readability,

required columns,

correct answer text extraction,

accessibility of student answer links,

Google Gemini API connectivity.

Notes & Limitations

All rows in the Excel file are processed.

Only visual evidence from the student answer image is used; missing markings or reasoning may reduce scores.

The system is intended as an assistive grading tool, not a final authority.

Performance depends on image clarity and completeness.

The correct answer text is automatically extracted from HTML format; mathematical formulas in image format within the HTML may not be fully preserved in the plain text extraction.

Typical Use Cases

Geometry construction homework

Draw-and-prove questions

Handwritten math assignments

Internal grading automation and research pilots