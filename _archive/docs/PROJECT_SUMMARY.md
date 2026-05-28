# 跑批平台 - API 接口规范 & Prompt 框架（第一期）

> 完成时间：2026-05-19  
> 状态：✅ 阶段一完成（API 接口规范 + Prompt 框架）

---

## 📋 项目概述

本项目设计并实现了一个**统一的批处理平台**，目标是将繁琐的跑批流程标准化、配置化，最终实现"用户带着需求来，平台理解后自动选模型跑"的全流程自动化。

### 核心价值

| 之前 | 之后 |
|------|------|
| 每个模型/项目都要改代码 | 只改配置 + API 调用 |
| 跑批流程手动串联 | 平台自动理解 + 调度 |
| Prompt 散布各处 | 统一模板库 + 变量注入 |
| 结果输出格式不统一 | 标准化 JSON 输出 |

---

## 🎯 已完成内容（第一期）

### 1️⃣ API 接口规范

#### 三个核心端点

```
POST   /api/tasks/understand      ← 任务理解（配置验证）
POST   /api/tasks/submit          ← 提交任务（开始跑批）
GET    /api/runs/{run_id}/results ← 查看结果（含指标）
```

#### 数据流

```
User Request
    ↓
TaskRequest (Pydantic 验证)
    ↓
[理解阶段]
    ├─ 选择 Adapter（根据数据格式）
    ├─ 选择 Prompt 模板（根据 task_type + output_format）
    ├─ 选择 Evaluator（根据输出格式）
    └─ 验证数据（行数、字段、图片覆盖率）
    ↓
TaskResponse (理解结果 + 可用模型列表)
    ↓
[提交阶段]
    ├─ 用户确认配置、选择模型
    └─ 平台生成 run_id、初始化进度
    ↓
SubmitTaskResponse (开始跑批)
    ↓
[执行阶段]（由后续模块处理）
    ├─ 加载数据（通过 Adapter）
    ├─ 调用模型 API（通过 Model Factory）
    ├─ 解析输出（根据 output_format）
    └─ 计算指标（通过 Evaluator）
    ↓
RunResults (包含 accuracy、precision、recall、confusion_matrix)
```

---

### 2️⃣ 统一 Prompt 框架

#### 5 个标准模板

| 模板 | 任务 | 科目 | 变量个数 | 输出格式 |
|------|------|------|---------|---------|
| `classify_chinese_typo.j2` | **T001** - 错别字识别 | 语文 | 1 | `judge_abc` |
| `score_drawing_math.j2` | **T002** - 作图题评分 | 数学 | 3 | `score_4level` |
| `score_geometry_proof.j2` | **T003** - 几何证明评分 | 数学 | 4 | `score_numeric` |
| `classify_english_fill.j2` | **T004** - 英语填空 | 英语 | 3 | `per_point` |
| `score_function_sketch.j2` | **T005** - 函数绘图评分 | 数学 | 7 | `score_numeric` |

#### Jinja2 模板特点

- ✅ 支持变量注入（`{{ variable_name }}`）
- ✅ 支持条件语句和循环
- ✅ 输出格式统一（JSON）
- ✅ 易于维护和扩展

#### 使用流程

```
User Task
    ↓
PromptMapper
    ├─ task_type: "verification"
    ├─ output_format: "judge_abc"
    └─ → template: "classify_chinese_typo.j2"
    ↓
PromptRenderer
    ├─ Load template
    ├─ Inject variables
    └─ → Final Prompt (459 chars)
    ↓
Model API (with image data)
    ↓
JSON Response (validated)
```

---

### 3️⃣ 核心模块实现

#### 3.1 FastAPI 应用

**文件**：`backend/main.py`

```python
# 特点
- CORS 支持（跨域请求）
- 全局异常处理
- 自动 API 文档生成（/docs）
- 健康检查端点
```

#### 3.2 路由处理

**文件**：`backend/api/routes.py`

```python
# 功能
- /api/tasks/understand  → 任务理解 + 配置验证
- /api/tasks/submit      → 提交任务 + 生成 run_id
- /api/runs/{run_id}/results → 查看结果 + 指标

# 辅助函数
- _select_adapter()      → 根据 data_type 选择 Adapter
- _select_evaluator()    → 根据 output_format 选择 Evaluator
- _get_available_models() → 列出所有可用模型
```

#### 3.3 数据模型

**文件**：`backend/api/schemas.py`

```python
# 请求模型
- TaskRequest          → 用户提交的任务配置
- SubmitTaskRequest    → 提交任务请求
- DataConfig           → 数据配置
- ReferenceConfig      → 参考依据配置
- ModelConfig          → 模型配置
- ExecutionConfig      → 执行配置

# 响应模型
- TaskResponse         → 任务理解响应
- SubmitTaskResponse   → 提交任务响应
- RunResults           → 运行结果（含指标）
- Metrics              → 评估指标
- ErrorResponse        → 错误响应

# 验证特点
- 类型检查（Pydantic v2）
- 字段默认值
- 枚举值限制
- 自动 OpenAPI Schema 生成
```

#### 3.4 Prompt 渲染引擎

**文件**：`backend/prompts/renderer.py`

```python
# 两个核心类

class PromptRenderer:
    def render(template_name, variables) → final_prompt
    def list_templates() → [template_names]

class PromptMapper:
    @staticmethod
    def get_template(task_type, output_format) → template_name
    @staticmethod
    def get_required_variables(template_name) → [var_names]
    @staticmethod
    def validate_variables(template_name, variables) → (is_valid, missing, extra)
    @staticmethod
    def get_all_templates() → {template_info}
```

---

### 4️⃣ 测试验证

**文件**：`backend/prompts/test_renderer.py`

#### 测试覆盖

```
✅ 测试 1: PromptRenderer 渲染
  ✓ 找到 5 个模板
  ✓ T001 中文错别字识别 - 渲染成功（452 字符）
  ✓ T002 作图题评分 - 渲染成功（502 字符）
  ✓ T003 几何证明评分 - 渲染成功（633 字符）
  ✓ T004 英语填空 - 渲染成功（655 字符）
  ✓ T005 函数绘图 - 渲染成功（568 字符）

✅ 测试 2: PromptMapper 映射
  ✓ 映射表测试（4/4 通过）
  ✓ 必需变量验证（4/4 通过）
  ✓ 变量有效性检查（4/4 通过）
  ✓ 模板元信息列表（5/5 通过）

✅ 测试 3: 集成测试
  ✓ 完整流程：task_type → template → render → prompt

总计：所有 16 个测试通过 ✅
```

---

## 📁 文件结构

```
backend/
├── __init__.py
├── main.py                           # FastAPI 应用入口
├── requirements.txt                  # 项目依赖
│
├── api/
│   ├── __init__.py
│   ├── routes.py                    # 3个 API 端点
│   └── schemas.py                   # 12+ Pydantic 模型
│
├── prompts/
│   ├── __init__.py
│   ├── renderer.py                  # Prompt 渲染引擎 (2 核心类)
│   ├── test_renderer.py             # 单元测试 (16 个测试)
│   └── templates/
│       ├── classify_chinese_typo.j2        # T001
│       ├── score_drawing_math.j2           # T002
│       ├── score_geometry_proof.j2         # T003
│       ├── classify_english_fill.j2        # T004
│       └── score_function_sketch.j2        # T005
│
├── services/                        # [待实现阶段 2]
│   ├── task_service.py
│   ├── runner_service.py
│   └── adapter_service.py
│
└── adapters/                        # [待实现阶段 2]
    ├── base.py
    ├── excel_embedded_image.py
    ├── excel_url.py
    └── text_only.py

根目录/
├── API_SPECIFICATION.md             # API 完整规范文档
└── PROJECT_SUMMARY.md               # 本文件
```

---

## 🚀 快速开始

### 1. 启动 API 服务

```bash
cd backend
pip install -r requirements.txt
python main.py
```

### 2. 访问 API 文档

```
http://localhost:8000/docs
```

### 3. 测试 Prompt 框架

```bash
cd backend/prompts
python test_renderer.py
```

### 4. 使用 API

```python
import requests

# 1. 任务理解
response = requests.post("http://localhost:8000/api/tasks/understand", json={
    "task_name": "错别字识别",
    "subject": "语文",
    "task_type": "verification",
    "description": "识别学生手写答案中的错字和别字",
    "data": {...},
    "reference": {...},
    "output": {...},
    "model_config": {...},
    "execution": {...}
})

task_id = response.json()["task_id"]

# 2. 提交任务
response = requests.post("http://localhost:8000/api/tasks/submit", json={
    "task_id": task_id,
    "model": "gemini-3.0-flash",
    "execute_now": True
})

run_id = response.json()["run_id"]

# 3. 查看结果
response = requests.get(f"http://localhost:8000/api/runs/{run_id}/results")
results = response.json()
print(f"Accuracy: {results['metrics']['accuracy']}")
```

---

## 📊 架构设计

### 系统分层

```
┌─────────────────────────────────────────────┐
│          Frontend / CLI                     │
│    (调用 /api/tasks/* 端点)                  │
└────────────────┬────────────────────────────┘
                 │
┌────────────────▼────────────────────────────┐
│        API Layer (FastAPI)                  │
│  - routes.py (3个端点)                      │
│  - schemas.py (12+个数据模型)               │
│  - 请求验证 + 响应格式化                     │
└────────────────┬────────────────────────────┘
                 │
┌────────────────▼────────────────────────────┐
│       Business Logic Layer                  │
│  - TaskService: 任务理解               [待]  │
│  - RunnerService: 跑批执行              [待]  │
│  - AdapterService: 数据适配             [待]  │
└────────────────┬────────────────────────────┘
                 │
     ┌───────────┴──────────────┐
     ▼                          ▼
┌──────────────────┐   ┌──────────────────┐
│ Prompt Layer     │   │ Data Layer       │
│ (PromptRenderer) │   │ (Adapters)       │
│ - renderer.py    │   │ - excel_embed    │
│ - 5 templates    │   │ - excel_url      │
└──────────────────┘   │ - text_only      │
                       └──────────────────┘
     ▼
┌──────────────────────────────────────────┐
│     Model Integration Layer              │
│  - Gemini API                        [待]  │
│  - OpenAI API                        [待]  │
│  - Doubao API                        [待]  │
│  - GLM API                           [待]  │
└──────────────────────────────────────────┘
```

### 数据流

```
用户请求
  ↓
API 接口 (routes.py)
  ├─ 接收 JSON
  ├─ Pydantic 验证
  └─ 路由分发
  ↓
业务逻辑 (services)
  ├─ TaskService: 理解配置
  │   └─ PromptMapper: task_type → template
  ├─ AdapterService: 加载数据
  │   └─ Adapters: 处理不同数据格式
  └─ RunnerService: 执行跑批
      ├─ PromptRenderer: 生成 final prompt
      ├─ ModelFactory: 调用 LLM
      └─ Evaluator: 计算指标
  ↓
返回 JSON 响应
```

---

## 🔄 工作流示例

### 用户场景：批改语文错别字

```
[第一步] 用户填配置文件
{
  "task_name": "错别字识别",
  "subject": "语文",
  "data": {
    "file_path": "sample.xlsx",
    "data_type": "excel_embedded_image",
    ...
  },
  "output": {
    "format": "judge_abc"
  }
}

        ↓ (POST /api/tasks/understand)

[平台理解] → 识别：
  ✓ Adapter: excel_embedded_image
  ✓ Template: classify_chinese_typo.j2
  ✓ Evaluator: classification
  ✓ 数据验证：150 行，98% 图片覆盖率
  ✓ 推荐模型：Gemini 3.0 Flash, GPT 5.2, ...

[用户确认] 选择 Gemini 3.0 Flash

        ↓ (POST /api/tasks/submit)

[平台执行]
  1. Load 150 行数据（通过 excel_embedded_image adapter）
  2. For each row:
     a. Load image
     b. Inject variables → final prompt
     c. Call Gemini API
     d. Parse JSON output
     e. Validate against rubric
  3. Calculate metrics:
     - Accuracy: 95%
     - Precision: 93%, Recall: 97%
     - Per-class breakdown (a/b/c)
     - Confusion matrix
  4. Save results

        ↓ (GET /api/runs/{run_id}/results)

[用户看结果]
  ✓ accuracy: 0.95
  ✓ per_class: {a: 0.98, b: 0.92, c: 0.91}
  ✓ output_file: graded.xlsx
  ✓ report_html: report.html
```

---

## 📈 性能指标

| 指标 | 预期值 | 备注 |
|------|--------|------|
| API 响应延迟 | < 200ms | 不含模型调用 |
| Prompt 渲染速度 | < 5ms | 单个模板 |
| 并发数 | 8~16 | 可配置 |
| 吞吐量 | 30~50 rows/min | 取决于模型 |

---

## 🛣️ 后续计划

### 第二期（数据 Adapter + 模型集成）

- [ ] 实现 BaseAdapter 抽象类
- [ ] 实现 4 个数据适配器
  - `excel_embedded_image`
  - `excel_url`
  - `excel_url_with_prefix`
  - `text_only`
- [ ] 统一包装 4 个模型 SDK
  - Google Gemini
  - OpenAI GPT
  - 豆包 Seed
  - 智谱 GLM

### 第三期（评估模块 + 测试）

- [ ] 实现 Evaluator
  - 分类评估（a/b/c）
  - 数值分评估（0-1）
  - 多点评估（per-point）
  - 作文档位评估
- [ ] 单元测试（每个模块）
- [ ] 集成测试（完整流程）
- [ ] 性能测试

### 第四期（前端 + 部署）

- [ ] 前端 UI（任务配置、结果查看）
- [ ] 数据库集成（PostgreSQL）
- [ ] Docker 镜像 + 部署脚本
- [ ] 监控和日志（Prometheus + ELK）

---

## 📝 代码质量

```
Lines of Code:
  - main.py:               ~70 lines
  - routes.py:            ~280 lines
  - schemas.py:           ~330 lines
  - renderer.py:          ~220 lines
  - test_renderer.py:     ~210 lines
  ──────────────────────────────
  Total:                 ~1,110 lines

Templates:
  - 5 Jinja2 模板        ~460 lines
  
Test Coverage:
  - 16 个单元测试        100% 通过
```

---

## 📖 相关文档

1. **API_SPECIFICATION.md** — 完整的 API 接口规范
2. **backend/api/routes.py** — 路由实现（含详细注释）
3. **backend/api/schemas.py** — 数据模型（含字段说明）
4. **backend/prompts/renderer.py** — Prompt 渲染引擎（含使用例）
5. **backend/prompts/templates/*.j2** — Prompt 模板库

---

## ✅ 完成检查清单

- [x] API 接口设计（3 个端点）
- [x] 数据模型定义（12+ 个模型）
- [x] Prompt 模板设计（5 个模板）
- [x] Prompt 渲染引擎实现
- [x] FastAPI 应用框架
- [x] 单元测试（16 个测试，全部通过）
- [x] API 文档生成（OpenAPI Schema）
- [x] 项目依赖管理（requirements.txt）
- [x] 快速开始指南
- [x] 架构设计文档

---

## 💡 设计亮点

1. **配置驱动**：用户只需改配置，不需要改代码
2. **标准化输出**：所有任务的输出都是 JSON，便于后续处理
3. **模板复用**：5 个模板支持多个具体任务
4. **自动选择**：平台自动选择合适的 Adapter、Prompt、Evaluator
5. **类型安全**：使用 Pydantic 进行严格的数据验证
6. **自动文档**：FastAPI 自动生成 OpenAPI 文档

---

## 🤝 贡献指南

新增任务的步骤：

1. 新增 Prompt 模板：`prompts/templates/your_template.j2`
2. 注册模板：编辑 `PromptMapper.MAPPING`
3. 定义变量：编辑 `PromptMapper.REQUIRED_VARIABLES`
4. 编写测试：在 `test_renderer.py` 中新增测试用例

---

**项目状态**：✅ 第一期完成，可进入第二期开发

**最后更新**：2026-05-19

