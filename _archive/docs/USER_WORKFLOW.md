# 用户使用工作流 - 自带 API Key

> 本文档说明用户如何使用跑批平台，核心特点：用户带着自己的 API Key 来

---

## 🎯 总览

### 核心原则

```
用户的 API Key + 用户的数据 + 平台的理解力 = 用户的结果
```

用户只需：
1. 准备自己的 API Key（Google/OpenAI/豆包/GLM）
2. 准备自己的数据文件（Excel + 图片）
3. 描述需求（任务名称、数据格式、输出形式）
4. 平台：理解需求 + 验证 Key + 小样本测试 + 跑批 + 输出结果

---

## 📋 第一步：获取 API Key

用户需要从相应的平台申请 API Key：

### Google Gemini
```
1. 访问 https://aistudio.google.com/app/apikey
2. 点击 "Create API Key"
3. 复制 Key：AIzaSy...
```

### OpenAI GPT
```
1. 访问 https://platform.openai.com/account/api-keys
2. 点击 "Create new secret key"
3. 复制 Key：sk-...
```

### 豆包 Seed
```
1. 访问 https://console.volcengine.com/ark
2. 创建项目 + API Key
3. 复制 Key：ark-xxxxxx
```

### 智谱 GLM
```
1. 访问 https://open.bigmodel.cn/
2. 申请 API Key
3. 复制 Key：glm-xxxxxx
```

---

## 📊 第二步：准备数据文件

### 文件格式：Excel (.xlsx)

**例子 1：语文错别字识别（T001）**

| 题目ID | answer_img | correct_answer | judge_human |
|--------|------------|----------------|------------|
| 1 | [图片:学生答案] | 这是正确答案 | a |
| 2 | [图片:学生答案] | 标准答案文本 | c |
| 3 | [图片:学生答案] | 另一个答案 | b |

**说明：**
- `answer_img` — Excel 单元格中嵌入的图片（学生的答案）
- `correct_answer` — 标准答案（文本）
- `judge_human` — 人工标注（a/b/c）
  - a = 正确
  - b = 别字（用错了字）
  - c = 错字（笔画/结构错误）

**例子 2：数学作图题评分（T002）**

| 题目ID | question | correct_answer | answer_url | ground_truth |
|--------|----------|----------------|------------|--------------|
| 1 | 画出 y=x²+2x+1 | 标准图像描述 | https://... | 1.0 |
| 2 | 画出抛物线 | 标准图像描述 | https://... | 0.5 |

**说明：**
- `question` — 题目文本
- `correct_answer` — 标准答案
- `answer_url` — 学生答案图片的 URL
- `ground_truth` — 人工评分

---

## 🚀 第三步：调用 API（理解需求）

### 请求地址

```
POST http://localhost:8000/api/tasks/understand
```

### 请求示例

```json
{
  "task_name": "错别字识别",
  "subject": "语文",
  "task_type": "verification",
  "description": "识别学生手写答案中的错字和别字",
  
  "data": {
    "file_path": "C:/Users/ylsong10/Desktop/自动化/test_chinese/v2/sample.xlsx",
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
    "provider": "google",
    "model_name": "gemini-3.0-flash",
    "api_key": "AIzaSy...",  // ← 用户的 API Key
    "temperature": 0,
    "max_tokens": 1024
  },
  
  "execution": {
    "max_rows": 30,
    "concurrency": 8,
    "skip_completed": true
  },
  
  "validate_with_sample": true  // ← 用 5 行数据验证
}
```

### 响应示例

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
  
  "model_validation": {
    "provider": "google",
    "model_name": "gemini-3.0-flash",
    "api_key_valid": true,           // ✅ API Key 有效
    "model_available": true,
    "estimated_cost_per_1000_rows": "¥2.5"
  },
  
  "sample_validation": {
    "rows_tested": 5,
    "success_count": 5,
    "success_rate": 1.0,             // ✅ 5/5 成功
    "sample_outputs": [
      {
        "input": "{'correct_answer': 'sample_0_correct_answer'}",
        "output": {"judge": "a", "confidence": 0.86},
        "latency_ms": 1500
      },
      // ... 更多样本
    ],
    "warnings": []
  },
  
  "data_validation": {
    "rows": 150,
    "has_images": true,
    "image_coverage": 0.98,
    "missing_ground_truth": 2,
    "warnings": []
  },
  
  "message": "Task configuration understood and validated"
}
```

### 响应说明

| 字段 | 含义 | 用户需要关注 |
|------|------|------------|
| `status` | 理解状态 | ✅ "understood" = 成功 |
| `task_id` | 任务ID | 后续提交任务时需要用 |
| `api_key_valid` | API Key 是否有效 | ✅ true = 可以继续 |
| `success_rate` | 小样本成功率 | ✅ 1.0 = 100% 成功 |
| `estimated_cost` | 预估成本 | 参考信息 |

---

## ✅ 第四步：提交任务（开始跑批）

### 请求地址

```
POST http://localhost:8000/api/tasks/submit
```

### 请求示例

```json
{
  "task_id": "T_a1b2c3d4_20260519",
  
  "model_config": {
    "provider": "google",
    "model_name": "gemini-3.0-flash",
    "api_key": "AIzaSy...",  // ← 需要再次提供 API Key
    "temperature": 0,
    "max_tokens": 1024
  },
  
  "execute_now": true,
  "async_mode": false
}
```

### 响应示例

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

### 响应说明

- `run_id` — 运行 ID（用来查看结果）
- `status` — 当前状态（"running" 表示正在处理）
- `websocket_url` — WebSocket 地址（用于实时进度更新）

---

## 📈 第五步：查看结果

### 请求地址

```
GET http://localhost:8000/api/runs/{run_id}/results
```

### 响应示例（运行中）

```json
{
  "run_id": "run_20260519_152030_a1b2c3",
  "status": "running",
  "output_file": "outputs/run_20260519_152030_a1b2c3/graded.xlsx"
}
```

### 响应示例（运行完成）

```json
{
  "run_id": "run_20260519_152030_a1b2c3",
  "status": "completed",
  
  "metrics": {
    "accuracy": 0.95,                // ✅ 总体准确率 95%
    "precision": 0.93,
    "recall": 0.97,
    "per_class": {
      "a": {
        "accuracy": 0.98,
        "precision": 0.99,
        "recall": 0.97,
        "count": 80
      },
      "b": {
        "accuracy": 0.92,
        "precision": 0.90,
        "recall": 0.94,
        "count": 50
      },
      "c": {
        "accuracy": 0.91,
        "precision": 0.88,
        "recall": 0.94,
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

### 结果文件

1. **graded.xlsx** — 带 AI 结果的 Excel 文件
   - 原始列 + AI 输出列
   - 例：原有 `answer_img`, `correct_answer`，新增 `ai_judge`, `ai_confidence`, `ai_reason`

2. **report.html** — 可视化报告
   - 准确率折线图
   - 混淆矩阵热力图
   - 错误样例展示

---

## 🔐 安全提示

### API Key 处理

✅ **安全做法**
```
用户 → 提供 API Key → 平台内存使用 → 用完即弃
```

❌ **不安全做法**
```
平台保存 API Key → 数据库存储 → 可能泄露
```

### 本平台的安全保证

1. **不保存 API Key**
   - 内存中用完即弃
   - 数据库中绝不保存
   - 日志中不记录

2. **使用 HTTPS 传输**
   - 生产环境强制 HTTPS
   - 防止中间人攻击

3. **错误信息安全**
   - 不在错误消息中泄露 API Key
   - 只返回"API Key 无效"，不返回具体错误

---

## 🐍 Python 代码示例

### 完整的使用流程

```python
import requests
import time

API_BASE = "http://localhost:8000"

# 第一步：准备 API Key
API_KEY = "AIzaSy..."  # 用户自己的 API Key

# 第二步：调用 understand 端点
understand_request = {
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
        "provider": "google",
        "model_name": "gemini-3.0-flash",
        "api_key": API_KEY,  # ← 用户的 API Key
        "temperature": 0
    },
    
    "execution": {
        "max_rows": 30,
        "concurrency": 8
    },
    
    "validate_with_sample": True
}

# 理解需求
response = requests.post(f"{API_BASE}/api/tasks/understand", json=understand_request)
understanding = response.json()

if understanding["status"] != "understood":
    print(f"[ERROR] {understanding['message']}")
    exit(1)

print(f"[SUCCESS] Task understood: {understanding['task_id']}")
print(f"[INFO] API Key valid: {understanding['model_validation']['api_key_valid']}")
print(f"[INFO] Sample success rate: {understanding['sample_validation']['success_rate']}")

task_id = understanding["task_id"]

# 第三步：提交任务
submit_request = {
    "task_id": task_id,
    "model_config": {
        "provider": "google",
        "model_name": "gemini-3.0-flash",
        "api_key": API_KEY,  # ← 再次提供
        "temperature": 0
    },
    "execute_now": True
}

response = requests.post(f"{API_BASE}/api/tasks/submit", json=submit_request)
submission = response.json()

print(f"[SUCCESS] Task submitted: {submission['run_id']}")

run_id = submission["run_id"]

# 第四步：等待完成并查看结果
print("[INFO] Waiting for task completion...")
while True:
    response = requests.get(f"{API_BASE}/api/runs/{run_id}/results")
    results = response.json()
    
    if results["status"] == "completed":
        print(f"[SUCCESS] Task completed!")
        print(f"[RESULT] Accuracy: {results['metrics']['accuracy']:.2%}")
        print(f"[RESULT] Output: {results['output_file']}")
        break
    elif results["status"] == "failed":
        print(f"[ERROR] Task failed: {results.get('error_message')}")
        break
    else:
        print(f"[INFO] Status: {results['status']}")
        time.sleep(5)
```

---

## 📱 前端使用（如果有 UI）

### 用户操作流程

```
[UI] 用户输入
  ↓
┌─────────────────────────────┐
│ 1. 粘贴 API Key              │
│ 2. 选择模型（Gemini/GPT...）  │
│ 3. 选择数据文件               │
│ 4. 描述任务                  │
│ 5. 点击"理解需求"            │
└─────────────────────────────┘
  ↓ POST /api/tasks/understand
[API] 验证 API Key
  ↓
┌─────────────────────────────┐
│ 显示：                       │
│ ✅ API Key 有效              │
│ ✅ 5/5 样本成功              │
│ 📊 预估成本：¥2.5            │
│ 🚀 [开始跑批] 按钮           │
└─────────────────────────────┘
  ↓ 用户点击 [开始跑批]
  ↓ POST /api/tasks/submit
[API] 启动后台任务
  ↓
┌─────────────────────────────┐
│ 显示进度条：                 │
│ ▓▓▓▓░░░░░░░░░░ 30/150 (20%) │
│ 📈 实时更新                  │
└─────────────────────────────┘
  ↓ 任务完成
┌─────────────────────────────┐
│ 显示结果：                   │
│ ✅ 准确率：95%               │
│ 📊 混淆矩阵                  │
│ 📥 [下载 Excel] 按钮        │
│ 📄 [查看报告] 按钮          │
└─────────────────────────────┘
```

---

## 🎓 常见问题

### Q1: 平台会保存我的 API Key 吗？
**A:** 不会。API Key 只在内存中使用，用完立即丢弃。

### Q2: 我的数据会被保存吗？
**A:** 数据会在运行期间被处理，但输出文件（Excel + 报告）保存在 `outputs/` 文件夹中，用户可以随时删除。

### Q3: 支持哪些模型？
**A:** 目前支持：
- Google Gemini（gemini-3.0-flash, gemini-3.0-pro）
- OpenAI GPT（gpt-5.2, gpt-5.4-mini）
- 豆包 Seed（doubao-seed-2-0-pro, doubao-seed-2-0-lite）
- 智谱 GLM（glm-4-flash）

### Q4: 能在中途换模型吗？
**A:** 可以。只需提交新任务，使用不同的 API Key 和模型即可。

### Q5: 预估成本准不准？
**A:** 预估基于模型价格和样本数据，可能与实际有偏差。具体费用由模型提供商决定。

---

## 💡 最佳实践

1. **先验证小样本**
   - 始终设置 `validate_with_sample: true`
   - 确保 Prompt 和 API Key 都正确

2. **从小数据量开始**
   - 先用 `max_rows: 30` 测试
   - 确认效果后再跑全量

3. **保存 API Key**
   - 不要在代码中硬编码 API Key
   - 使用环境变量：`os.getenv("GOOGLE_API_KEY")`

4. **监控成本**
   - 查看预估成本
   - 定期检查模型提供商的账单

---

**更多帮助**：查看 API_SPECIFICATION.md 的完整文档

