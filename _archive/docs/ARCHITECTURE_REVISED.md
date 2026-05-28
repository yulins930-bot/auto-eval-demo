# 跑批平台架构修订 - 用户自带 API Key

> 修订时间：2026-05-19  
> 核心改动：**用户带 API Key 来，平台调用用户的模型**

---

## 🎯 核心变化

### 之前的理解（错误）
```
用户 → 平台（预配的模型 API Key）→ 模型 API
       ↑ 平台付费
```

### 正确的架构
```
用户 → 平台（无 Key）
       ↓ 用户提供 API Key
       用户的 Gemini API Key / GPT API Key / ...
       ↓
用户的模型 API（用户付费）
```

---

## 📋 改进的 API 设计

### 1. 任务理解时需要 API Key

原设计缺少 API Key 的传递。现在修订为：

```python
# POST /api/tasks/understand

class TaskRequest(BaseModel):
    # 任务配置部分（保持不变）
    task_name: str
    subject: str
    task_type: str
    description: str
    data: DataConfig
    reference: ReferenceConfig
    output: OutputConfig
    execution: ExecutionConfig
    
    # ✨ 新增：API Key 配置部分
    model_config: ModelConfigWithApiKey  # 改动这里
    
    # ✨ 新增：可选的小样本验证
    validate_with_sample: bool = True  # 用 5 行数据验证 API Key 和 Prompt


class ModelConfigWithApiKey(BaseModel):
    """改动：现在包含 API Key"""
    
    provider: Literal["google", "openai", "doubao", "glm"] = Field(...)
    model_name: str = Field(...)
    api_key: str = Field(..., description="用户的 API Key")  # ✨ 新增
    api_endpoint: Optional[str] = Field(None, description="自定义端点（可选）")
    temperature: float = Field(default=0)
    max_tokens: Optional[int] = Field(default=1024)
```

### 2. 响应中去掉"可用模型列表"

原设计有这一行：
```json
"available_models": [
  {"provider": "google", "name": "gemini-3.0-flash", ...}
]
```

**修订**：改为 **模型验证结果** + **小样本测试结果**

```json
{
  "status": "understood",
  "task_id": "T_xxx",
  
  "understood_config": {
    "adapter": "excel_embedded_image",
    "prompt_template": "classify_chinese_typo",
    "evaluator": "classification",
    "output_parser": "judge_abc"
  },
  
  "model_validation": {
    "provider": "google",
    "model_name": "gemini-3.0-flash",
    "api_key_valid": true,           // ✨ 验证 API Key 有效性
    "model_available": true,          // ✨ 验证模型可用
    "estimated_cost_per_1000_rows": "¥2.5"  // 预估成本
  },
  
  // ✨ 可选：小样本测试结果
  "sample_validation": {
    "rows_tested": 5,
    "success_rate": 1.0,
    "sample_outputs": [
      {
        "input": "标准答案：...",
        "output": {"judge": "a", "confidence": 0.98},
        "latency_ms": 2340
      }
    ],
    "warnings": []
  },
  
  "data_validation": {
    "rows": 150,
    "has_images": true,
    "image_coverage": 0.98,
    "missing_ground_truth": 2
  }
}
```

---

## 🔑 API Key 安全处理

### 原则

1. **不保存 API Key**
   - 内存中用完即弃
   - 数据库中绝不保存
   - 日志中不记录

2. **使用 HTTPS 传输**
   - 生产环境强制 HTTPS
   - 防止中间人攻击

3. **安全的错误信息**
   - 不在错误消息中泄露 API Key
   - 只返回"API Key 无效"，不返回具体错误

### 实现

```python
# backend/models/model_factory.py

class ModelFactory:
    """根据 provider 和 api_key 创建模型客户端"""
    
    @staticmethod
    def create_client(
        provider: str,
        model_name: str,
        api_key: str,
        api_endpoint: Optional[str] = None
    ) -> BaseModelClient:
        """
        创建模型客户端
        
        注意：API Key 不会被保存，只在此函数生命周期内使用
        """
        if provider == "google":
            return GeminiClient(api_key=api_key, model=model_name)
        elif provider == "openai":
            return OpenAIClient(api_key=api_key, model=model_name)
        elif provider == "doubao":
            return DoubaoClient(api_key=api_key, model=model_name, endpoint=api_endpoint)
        elif provider == "glm":
            return GLMClient(api_key=api_key, model=model_name)
        else:
            raise ValueError(f"Unsupported provider: {provider}")


class BaseModelClient:
    """所有模型客户端的基类"""
    
    def validate_api_key(self) -> bool:
        """验证 API Key 是否有效"""
        # 通过调用一个最小请求来验证
        pass
    
    def generate(self, prompt: str, **kwargs) -> dict:
        """调用模型生成响应"""
        pass
```

---

## 📝 完整的请求/响应流程

### 流程 1: 任务理解（包含 API Key 验证）

```
用户请求
{
  "task_name": "错别字识别",
  ...
  "model_config": {
    "provider": "google",
    "model_name": "gemini-3.0-flash",
    "api_key": "AIzaSy...",          // ← 用户的 API Key
    "temperature": 0
  },
  "validate_with_sample": true       // ← 验证 5 行样本
}

    ↓ POST /api/tasks/understand

[平台步骤]
1. 验证请求格式（Pydantic）
2. 创建模型客户端 → ModelFactory.create_client(...)
3. 验证 API Key → client.validate_api_key()
   ├─ 成功 → "api_key_valid": true
   └─ 失败 → "api_key_valid": false, 返回错误
4. 选择 Adapter / Prompt / Evaluator
5. （可选）小样本测试
   ├─ 从数据文件读 5 行
   ├─ 调用模型（用用户的 API Key）
   ├─ 解析输出
   └─ 返回样本结果
6. 返回理解结果 + 验证状态

    ↓ 返回响应

用户看到：
✓ API Key 有效
✓ 小样本测试：5/5 成功
✓ 预估成本：150 行 → ¥2.5
✓ 准备好提交任务
```

### 流程 2: 提交任务（再次传递 API Key）

```
用户请求
{
  "task_id": "T_xxx",
  "model_config": {
    "provider": "google",
    "api_key": "AIzaSy...",          // ← 再次提供 API Key
    "model_name": "gemini-3.0-flash"
  },
  "execute_now": true
}

    ↓ POST /api/tasks/submit

[平台步骤]
1. 创建 run_id
2. 保存配置（不保存 API Key！）
3. 启动后台任务
4. 后台任务内部：
   ├─ 使用 API Key 创建客户端
   ├─ 逐行处理数据
   └─ API Key 在任务完成后丢弃

    ↓ 返回响应

{
  "run_id": "run_xxx",
  "status": "running"
}
```

---

## 🏗️ 修订后的架构

### 文件结构改动

```
backend/
├── main.py
├── requirements.txt
│
├── api/
│   ├── routes.py              # 改动：支持 API Key
│   └── schemas.py             # 改动：新增 ModelConfigWithApiKey
│
├── models/                    # ✨ 新增：模型集成模块
│   ├── __init__.py
│   ├── base.py               # BaseModelClient 抽象类
│   ├── factory.py            # ModelFactory（创建客户端）
│   ├── gemini_client.py      # Gemini 客户端实现
│   ├── openai_client.py      # OpenAI 客户端实现
│   ├── doubao_client.py      # 豆包客户端实现
│   └── glm_client.py         # GLM 客户端实现
│
├── prompts/
│   ├── renderer.py
│   └── templates/
│
└── services/
    ├── task_service.py        # 任务理解 + API Key 验证
    ├── runner_service.py      # 执行跑批（用 API Key）
    └── adapter_service.py
```

### 数据流改动

```
用户请求（含 API Key）
    ↓
API 路由（routes.py）
    ├─ Pydantic 验证
    └─ 路由分发
    ↓
业务逻辑（services）
    ├─ TaskService（task_service.py）
    │  ├─ ModelFactory 创建客户端
    │  ├─ client.validate_api_key()  ← ✨ 验证 API Key
    │  ├─ PromptMapper 选择模板
    │  └─ 返回理解结果
    ├─ RunnerService（runner_service.py）【异步任务】
    │  ├─ ModelFactory 创建客户端
    │  ├─ 逐行处理数据
    │  ├─ client.generate(prompt)  ← ✨ 使用 API Key 调用
    │  ├─ 解析输出
    │  └─ 计算指标
    └─ 返回 JSON 结果

关键：API Key 流经内存，不持久化
```

---

## 🔐 安全实现细节

### 1. API Key 验证

```python
# models/base.py

class BaseModelClient(ABC):
    def __init__(self, api_key: str, model_name: str):
        self.api_key = api_key
        self.model_name = model_name
    
    @abstractmethod
    def validate_api_key(self) -> bool:
        """
        验证 API Key
        - 发送最小化请求
        - 捕获 401/403 错误
        - 返回 bool（不返回具体错误）
        """
        pass
```

### 2. 错误处理

```python
# services/task_service.py

def understand_task(request: TaskRequest) -> TaskResponse:
    try:
        # 创建客户端
        client = ModelFactory.create_client(
            provider=request.model_config.provider,
            model_name=request.model_config.model_name,
            api_key=request.model_config.api_key  # 从请求中读取
        )
        
        # 验证 API Key
        if not client.validate_api_key():
            return TaskResponse(
                status="error",
                message="API Key invalid or expired"  # 不泄露具体错误
            )
        
        # ... 继续处理
        
    except Exception as e:
        # 记录错误，但不返回敏感信息
        logger.error(f"Error validating API key: {e}")
        return TaskResponse(
            status="error",
            message="Failed to validate model configuration"
        )
    finally:
        # 确保 API Key 被清理（虽然 Python GC 会处理）
        if 'client' in locals():
            del client
```

### 3. 日志安全

```python
# 不安全 ❌
logger.info(f"API Key: {api_key}")

# 安全 ✅
logger.info(f"API Key validation: {'valid' if is_valid else 'invalid'}")
logger.info(f"Model call: provider={provider}, model={model_name}")
```

---

## 📊 改进的测试场景

### 场景 1: 有效的 API Key

```python
request = TaskRequest(
    task_name="错别字识别",
    subject="语文",
    ...
    model_config=ModelConfigWithApiKey(
        provider="google",
        model_name="gemini-3.0-flash",
        api_key="AIzaSy...",  # 有效的 Key
        temperature=0
    ),
    validate_with_sample=True
)

response = client.post("/api/tasks/understand", json=request.dict())

# 期望
assert response.status_code == 200
assert response.json()["model_validation"]["api_key_valid"] == True
assert response.json()["sample_validation"]["success_rate"] == 1.0
```

### 场景 2: 无效的 API Key

```python
request = TaskRequest(
    ...
    model_config=ModelConfigWithApiKey(
        provider="google",
        api_key="invalid_key_xxx",  # 无效
        ...
    )
)

response = client.post("/api/tasks/understand", json=request.dict())

# 期望
assert response.status_code == 400
assert "invalid" in response.json()["message"].lower()
```

### 场景 3: API Key 过期

```python
request = TaskRequest(
    ...
    model_config=ModelConfigWithApiKey(
        provider="google",
        api_key="AIzaSy...",  # 过期的 Key
        ...
    )
)

response = client.post("/api/tasks/understand", json=request.dict())

# 期望
assert response.status_code == 400
assert "expired" in response.json()["message"].lower()
```

---

## 🚀 改进的快速开始

### 用户工作流

```
[第一步] 获取自己的 API Key
- Google Gemini: https://aistudio.google.com/app/apikey
- OpenAI GPT: https://platform.openai.com/account/api-keys
- 豆包 Seed: https://console.volcengine.com/ark
- GLM: https://open.bigmodel.cn/

[第二步] 准备数据
- 创建 sample.xlsx（含图片、答案、标注）

[第三步] 调用 /api/tasks/understand
POST /api/tasks/understand
{
  "task_name": "错别字识别",
  "data": {...},
  "model_config": {
    "provider": "google",
    "model_name": "gemini-3.0-flash",
    "api_key": "AIzaSy..."  // ← 用户的 Key
  },
  "validate_with_sample": true
}

[第四步] 查看验证结果
如果 api_key_valid=true，进行第五步

[第五步] 调用 /api/tasks/submit
再次提供 API Key，开始跑批

[第六步] 查看结果
GET /api/runs/{run_id}/results
```

---

## 📈 改进的成本展示

现在用户能清楚地看到成本：

```json
{
  "model_validation": {
    "provider": "google",
    "model_name": "gemini-3.0-flash",
    "api_key_valid": true,
    "pricing": {
      "input_token_price": 0.075,      // 美元/100万 token
      "output_token_price": 0.3,
      "estimated_input_tokens": 50000,  // 预估
      "estimated_output_tokens": 10000,
      "estimated_total_cost_usd": 3.8,  // 150 行数据预估
      "estimated_total_cost_cny": 27.5
    }
  }
}
```

---

## ✅ 修订清单

- [ ] 更新 `schemas.py`
  - [ ] 新增 `ModelConfigWithApiKey`
  - [ ] 修改 `TaskRequest`（包含 API Key）
  - [ ] 新增 `ModelValidation` 响应模型
  
- [ ] 创建 `models/` 模块
  - [ ] `base.py` - 抽象基类
  - [ ] `factory.py` - 工厂模式
  - [ ] `gemini_client.py` - 实现
  - [ ] `openai_client.py` - 实现
  - [ ] `doubao_client.py` - 实现
  - [ ] `glm_client.py` - 实现

- [ ] 更新 `services/task_service.py`
  - [ ] API Key 验证逻辑
  - [ ] 小样本测试逻辑
  - [ ] 安全的错误处理

- [ ] 更新 `routes.py`
  - [ ] 接收并验证 API Key
  - [ ] 调用 TaskService

- [ ] 编写测试
  - [ ] 有效 API Key 测试
  - [ ] 无效 API Key 测试
  - [ ] 小样本测试
  - [ ] 安全性测试（API Key 不被保存）

---

## 💡 优势

✅ **成本透明** - 用户看得到预估成本  
✅ **安全可控** - API Key 不被平台保存  
✅ **快速验证** - 小样本测试能提前发现问题  
✅ **灵活切换** - 用户可以在跑批过程中换模型（用不同 Key）  
✅ **完全隔离** - 用户数据和 Key 完全隔离，互不干扰  

