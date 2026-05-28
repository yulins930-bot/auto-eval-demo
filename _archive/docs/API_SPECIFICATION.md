# 跑批平台 API 接口规范 v1.0

> 一份统一的 REST API 和 Prompt 框架设计文档

## 目录

1. [快速开始](#快速开始)
2. [API 接口规范](#api-接口规范)
3. [Prompt 框架](#prompt-框架)
4. [测试用例](#测试用例)
5. [部署指南](#部署指南)

---

## 快速开始

### 环境要求

```bash
Python >= 3.8
fastapi >= 0.104
jinja2 >= 3.1.2
pydantic >= 2.0
uvicorn >= 0.24
```

### 安装依赖

```bash
cd backend
pip install -r requirements.txt
```

### 启动 API 服务

```bash
python main.py
```

服务启动后，访问以下地址：
- **API 文档**：http://localhost:8000/docs
- **ReDoc**：http://localhost:8000/redoc
- **健康检查**：http://localhost:8000/health

---

## API 接口规范

### 1. 任务理解端点

**端点**：`POST /api/tasks/understand`

**目标**：用户提交任务配置，平台分析并返回理解结果

#### 请求示例

```json
{
  "task_name": "错别字识别",
  "subject": "语文",
  "task_type": "verification",
  "description": "识别学生手写答案中的错字和别字",
  
  "data": {
    "file_path": "sample.xlsx",
    "file_format": "excel",
    "data_type": "excel_embedded_image",
    "columns": {
      "primary_content": "answer_img",
      "context": ["correct_answer"],
      "ground_truth": "judge_human"
    }
  },
  
  "reference": {
    "type": "plain",
    "column": "correct_answer"
  },
  
  "output": {
    "format": "judge_abc",
    "mode": "single"
  },
  
  "model_config": {
    "model_name": "gemini-3.0-flash",
    "temperature": 0,
    "max_tokens": 1024
  },
  
  "execution": {
    "max_rows": 30,
    "concurrency": 8,
    "skip_completed": true
  }
}
```

#### 响应示例

```json
{
  "status": "understood",
  "task_id": "T_a1b2c3d4_20260519",
  
  "understood_config": {
    "adapter": "excel_embedded_image",
    "prompt_template": "classify_chinese_typo",
    "evaluator": "classification",
    "output_parser": "judge_abc"
  },
  
  "available_models": [
    {
      "provider": "google",
      "name": "gemini-3.0-flash",
      "estimated_cost": "¥0.15",
      "estimated_time": "2分钟",
      "available": true
    },
    {
      "provider": "openai",
      "name": "gpt-5.2",
      "estimated_cost": "¥0.45",
      "estimated_time": "3分钟",
      "available": true
    }
  ],
  
  "data_validation": {
    "rows": 150,
    "has_images": true,
    "image_coverage": 0.98,
    "missing_ground_truth": 2,
    "warnings": []
  }
}
```

---

### 2. 提交任务端点

**端点**：`POST /api/tasks/submit`

**目标**：用户确认配置后，提交任务开始运行

#### 请求示例

```json
{
  "task_id": "T_a1b2c3d4_20260519",
  "model": "gemini-3.0-flash",
  "execute_now": true,
  "async_mode": false
}
```

#### 响应示例

```json
{
  "run_id": "run_20260519_152030_a1b2c3",
  "status": "running",
  "progress": {
    "total_rows": 150,
    "completed": 0,
    "in_progress": 8,
    "failed": 0,
    "percentage": 0.0
  },
  "websocket_url": "ws://localhost:8000/api/tasks/run_20260519_152030_a1b2c3/ws"
}
```

---

### 3. 查看结果端点

**端点**：`GET /api/runs/{run_id}/results`

**目标**：获取特定运行的结果和评估指标

#### 响应示例（运行中）

```json
{
  "run_id": "run_20260519_152030_a1b2c3",
  "status": "running",
  "output_file": "outputs/run_20260519_152030_a1b2c3/graded.xlsx",
  "metrics": null
}
```

#### 响应示例（运行完成）

```json
{
  "run_id": "run_20260519_152030_a1b2c3",
  "status": "completed",
  
  "metrics": {
    "accuracy": 0.95,
    "precision": 0.93,
    "recall": 0.97,
    "f1": null,
    "per_class": {
      "a": {
        "accuracy": 0.98,
        "precision": 0.99,
        "recall": 0.97,
        "f1": null,
        "count": 80
      },
      "b": {
        "accuracy": 0.92,
        "precision": 0.90,
        "recall": 0.94,
        "f1": null,
        "count": 50
      },
      "c": {
        "accuracy": 0.91,
        "precision": 0.88,
        "recall": 0.94,
        "f1": null,
        "count": 20
      }
    },
    "confusion_matrix": {
      "a": {"a": 78, "b": 1, "c": 1},
      "b": {"a": 2, "b": 46, "c": 2},
      "c": {"a": 0, "b": 2, "c": 18}
    }
  },
  
  "output_file": "outputs/run_20260519_152030_a1b2c3/graded.xlsx",
  "report_html": "outputs/run_20260519_152030_a1b2c3/report.html",
  "completed_at": "2026-05-19T15:35:22.123456"
}
```

---

## Prompt 框架

### 架构概览

```
prompts/
├── templates/                     # Jinja2 模板文件
│   ├── classify_chinese_typo.j2      # T001: 错别字识别
│   ├── score_drawing_math.j2         # T002: 作图题评分
│   ├── score_geometry_proof.j2       # T003: 几何证明评分
│   ├── classify_english_fill.j2      # T004: 英语填空
│   └── score_function_sketch.j2      # T005: 函数绘图
├── renderer.py                    # Jinja2 渲染引擎
└── __init__.py
```

### 模板库

#### T001：中文错别字识别

**模板文件**：`classify_chinese_typo.j2`

**任务类型**：`verification`  
**输出格式**：`judge_abc`  
**必需变量**：`correct_answer`

**使用示例**：

```python
from backend.prompts import PromptRenderer, PromptMapper

# 初始化渲染器
renderer = PromptRenderer()

# 准备变量
variables = {
    "correct_answer": "这是标准答案"
}

# 渲染 Prompt
prompt = renderer.render("classify_chinese_typo.j2", variables)

# 将 prompt 发送给模型
response = model.generate(prompt, image_data)

# 期望输出
# {
#   "judge": "a",  // a/b/c
#   "reason": "与标准答案完全相同",
#   "confidence": 0.98
# }
```

#### T002：数学作图题评分

**模板文件**：`score_drawing_math.j2`

**任务类型**：`grading`  
**输出格式**：`score_4level`  
**必需变量**：`question`, `correct_answer`, `answer_image_url`

**使用示例**：

```python
variables = {
    "question": "画出函数 y = x² + 2x + 1 的图像",
    "correct_answer": "标准图像描述",
    "answer_image_url": "https://example.com/student_answer.png"
}

prompt = renderer.render("score_drawing_math.j2", variables)

# 期望输出
# {
#   "score": 1.0,  // 1.0/0.5/0.0/-1.0
#   "reason": "线条准确，标注清晰",
#   "confidence": 0.95
# }
```

#### T003：几何证明评分

**模板文件**：`score_geometry_proof.j2`

**任务类型**：`grading`  
**输出格式**：`score_numeric`  
**必需变量**：`question`, `correct_answer`, `scoring_rubric`, `student_answer`

**使用示例**：

```python
variables = {
    "question": "证明三角形ABC是等腰三角形",
    "correct_answer": "标准证明过程",
    "scoring_rubric": "1. 识别等腰三角形\n2. 证明角相等",
    "student_answer": "学生的证明文本"
}

prompt = renderer.render("score_geometry_proof.j2", variables)

# 期望输出
# {
#   "total_score": 0.8,
#   "max_score": 1.0,
#   "per_point_scores": [
#     {"rubric_point": "识别等腰三角形", "score": 1.0, "comment": "正确"},
#     {"rubric_point": "证明角相等", "score": 0.5, "comment": "过程有跳跃"}
#   ]
# }
```

#### T004：英语完形填空

**模板文件**：`classify_english_fill.j2`

**任务类型**：`verification`  
**输出格式**：`per_point`  
**必需变量**：`passage`, `correct_answers`, `student_answers`

**使用示例**：

```python
variables = {
    "passage": "The [1] cat sat on the [2] mat",
    "correct_answers": ["black", "soft"],
    "student_answers": ["blue", "soft"]
}

prompt = renderer.render("classify_english_fill.j2", variables)

# 期望输出
# {
#   "total_questions": 2,
#   "correct_count": 1,
#   "judge": [
#     {"blank": 1, "student": "blue", "standard": "black", "status": "error"},
#     {"blank": 2, "student": "soft", "standard": "soft", "status": "correct"}
#   ],
#   "accuracy": 0.5
# }
```

#### T005：函数绘图评分

**模板文件**：`score_function_sketch.j2`

**任务类型**：`grading`  
**输出格式**：`score_numeric`  
**必需变量**：`function_expr`, `domain`, `range`, `special_points`, `asymptotes`, `reference_image_url`, `student_image_url`

**使用示例**：

```python
variables = {
    "function_expr": "y = 2x² - 4x + 1",
    "domain": "(-∞, +∞)",
    "range": "[-1, +∞)",
    "special_points": "顶点 (1, -1)，截距 (0, 1)",
    "asymptotes": "无",
    "reference_image_url": "https://example.com/ref.png",
    "student_image_url": "https://example.com/student.png"
}

prompt = renderer.render("score_function_sketch.j2", variables)

# 期望输出
# {
#   "score": 0.85,
#   "max_score": 1.0,
#   "errors": ["渐近线标注错误"],
#   "passed_points": ["正确经过顶点 (1, -1)"],
#   "suggestion": "检查二次项系数"
# }
```

### Prompt 映射器

PromptMapper 自动将 `task_type` + `output_format` 映射到对应的 Prompt 模板：

```python
from backend.prompts import PromptMapper

# 获取对应的模板
template = PromptMapper.get_template("verification", "judge_abc")
# 返回: "classify_chinese_typo.j2"

# 获取模板所需的变量
required_vars = PromptMapper.get_required_variables("classify_chinese_typo.j2")
# 返回: ["correct_answer"]

# 验证变量是否完整
is_valid, missing, extra = PromptMapper.validate_variables(
    "classify_chinese_typo.j2",
    {"correct_answer": "test"}
)
# is_valid=True, missing=[], extra=[]
```

---

## 测试用例

### 5个标准测试用例

| 用例ID | 任务名 | 科目 | 题型 | 数据形式 | 输出格式 |
|--------|--------|------|------|---------|---------|
| **T001** | 错别字识别 | 语文 | 选择题 | 图片(嵌入) | 分类(a/b/c) |
| **T002** | 作图题评分 | 数学 | 作图 | 图片URL | 评分(1.0-0.0) |
| **T003** | 几何证明评分 | 数学 | 证明 | HTML+图片 | 多档评分 |
| **T004** | 英语填空判断 | 英语 | 填空 | 纯文本 | 逐点判断 |
| **T005** | 函数绘图评分 | 数学 | 绘图 | 图片URL | 数值分 |

### 运行测试

```bash
# 测试 Prompt 框架
cd backend/prompts
python test_renderer.py

# 测试 API 接口
pytest tests/test_api.py

# 集成测试
pytest tests/test_integration.py
```

---

## 部署指南

### 开发环境

```bash
# 创建虚拟环境
python -m venv venv
source venv/bin/activate  # Linux/Mac
# 或
venv\Scripts\activate  # Windows

# 安装依赖
pip install -r requirements.txt

# 启动开发服务器
python main.py
```

### 生产环境

```bash
# 使用 gunicorn + uvicorn
gunicorn main:app --workers 4 --worker-class uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000

# 或使用 Docker
docker build -t batch-api .
docker run -p 8000:8000 batch-api
```

---

## 文件结构

```
backend/
├── __init__.py
├── main.py                    # FastAPI 应用入口
├── requirements.txt           # 依赖列表
│
├── api/
│   ├── __init__.py
│   ├── routes.py             # API 路由定义
│   └── schemas.py            # Pydantic 数据模型
│
├── prompts/
│   ├── __init__.py
│   ├── renderer.py           # Prompt 渲染引擎
│   ├── test_renderer.py      # 单元测试
│   └── templates/
│       ├── classify_chinese_typo.j2
│       ├── score_drawing_math.j2
│       ├── score_geometry_proof.j2
│       ├── classify_english_fill.j2
│       └── score_function_sketch.j2
│
├── services/                 # 待实现
│   ├── task_service.py
│   ├── runner_service.py
│   └── adapter_service.py
│
└── adapters/                 # 待实现
    ├── base.py
    ├── excel_embedded_image.py
    ├── excel_url.py
    └── text_only.py
```

---

## 下一步

- [ ] 实现数据 Adapter（读取不同格式的数据）
- [ ] 实现模型集成（Gemini, GPT, 豆包, GLM）
- [ ] 实现评估模块（计算准确率、精确率等）
- [ ] 完成单元测试和集成测试
- [ ] 前端 UI 开发
- [ ] 数据库集成（替换内存存储）
- [ ] 部署和文档完善

