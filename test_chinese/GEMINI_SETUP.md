# Gemini API 设置说明

## 1. 安装依赖

```bash
pip install google-generativeai>=0.3.0
```

或者使用 requirements.txt：
```bash
pip install -r requirements.txt
```

## 2. 设置 API Key

### 方法 1：环境变量（推荐）
Windows PowerShell:
```powershell
$env:GEMINI_API_KEY="your-api-key-here"
```

Windows CMD:
```cmd
set GEMINI_API_KEY=your-api-key-here
```

Linux/Mac:
```bash
export GEMINI_API_KEY=your-api-key-here
```

### 方法 2：直接修改代码
在 `grade_homework.py` 中修改：
```python
GEMINI_API_KEY = 'your-api-key-here'
```

## 3. 获取 API Key

1. 访问 [Google AI Studio](https://makersuite.google.com/app/apikey)
2. 登录 Google 账号
3. 创建新的 API Key
4. 复制 API Key 并设置到环境变量或代码中

## 4. 模型选择

当前使用的模型：`gemini-1.5-pro`

其他可用模型：
- `gemini-1.5-pro` - 功能最强的模型（推荐）
- `gemini-1.5-flash` - 更快的模型
- `gemini-pro-vision` - 旧版视觉模型

如需更换模型，在 `grade_homework.py` 中修改 `model_name` 参数。

## 5. 运行

```bash
python grade_homework.py
```


