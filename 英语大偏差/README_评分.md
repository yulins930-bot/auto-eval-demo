# 读后续写大模型评分

根据 **「2026年高考英语读后续写最新评分标准（Markdown版）」**，用 OpenAI 对「题面 + 学生作答」进行五档（0–25 分）评分。

## 数据说明

- **题面**：学生看到的题目（阅读材料 + 段首句等）
- **题型**：如「读后续写」
- **学生作答**：学生写的续写内容

默认读取 **上一级目录的 `sample.xlsx`**（与「英语大偏差」文件夹同层）。支持 `.xlsx` / `.csv`，需包含列：`题面`、`题型`、`学生作答`（其余列会原样保留并输出）。

## 环境与依赖

```bash
pip install -r requirements.txt
```

API Key 任选其一即可：
- 运行时会提示 **手动输入**（不显示字符，更安全）
- 或命令行传入：`python llm_score_continuation.py -k sk-...`
- 或设置环境变量 **OPENAI_API_KEY**

## 运行方式

```bash
# 默认：读上一级目录的 sample.xlsx，结果写同目录 sample_模型评分结果.xlsx
python llm_score_continuation.py

# 只跑前 2 条（试跑）
python llm_score_continuation.py -n 2

# 指定输入、输出
python llm_score_continuation.py -i ../sample.xlsx -o ../sample_模型评分结果.xlsx

# 使用 gpt-4o
python llm_score_continuation.py -m gpt-4o -n 1

# 命令行传入 API Key（不推荐在共享环境使用）
python llm_score_continuation.py -k sk-... -n 2
```

## 输出

输出 CSV 在原有列基础上增加：

- **模型评分**：0–25 整数
- **评分理由**：简短中文说明（档次与主要优缺点）
- **词数**：学生作答英文词数（供对照词数要求）

评分标准来自同目录下 `2026年高考英语读后续写最新评分标准（Markdown版）.md`，脚本会自动读取该文件。
