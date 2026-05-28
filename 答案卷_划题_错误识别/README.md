# 古诗词答案卷 OCR 标答质检

从端到端日志中解析「老师答案卷」填空与 OCR 标答，再调用大模型判断 **OCR 标答** 是否与题干、语境一致（可区分 OCR 误识与老师标答问题）。本仓库包含：**数据抽取**、**先验集抽样**、**多模型质检** 三条链路。

---

## 目录结构

```
答案卷_划题_错误识别/
├── README.md                 # 本说明
├── docs/
│   └── 任务指导.txt        # 业务/数据格式说明（与 Spark 导出约定一致）
├── data/                     # 数据集目录（全量与抽样结果默认放这里）
│   ├── structured_blanks.csv      # 从日志解析出的「每空一行」全量或子集
│   ├── prior_test_100.csv         # 先验小样本（约 100 行级，可调）
│   └── prior_test_500_crop.csv    # 默认质检集：全切图小题抽样，目标约 500 行（整组不拆，可能略超）
├── e2e_logs/                 # 原始 Spark 分区日志（part=日期/part-00000-*）
│   └── part=.../
├── model_runs/               # 按模型分目录，各自产出 result.csv
│   ├── gemini_3.1_flash_lite_v0/
│   ├── gpt_5_4_mini_v0/       # OpenAI gpt-5.4-mini
│   ├── seed_2_0_lite_260228_v0/   # 火山方舟 Doubao Seed 2.0 Lite（模型 ID：doubao-seed-2-0-lite-260215）
│   ├── glm_4_flash_v0/            # 智谱 glm-4-flash
│   └── qwen_turbo_v0/             # 通义 qwen-turbo（DashScope 兼容模式）
├── extract.py                # 从 TSV 或 e2e_logs 解析结构化 CSV
├── prepare_dataset.py        # 仅目录模式：大目录流式写出（与 extract 目录逻辑一致）
├── extract_data.py           # 从 structured_blanks 随机/策略抽样先验测试集
├── llm_verify_core.py        # Gemini / OpenAI 调用、多空合并、写回 CSV（共享库）
└── test_api.py               # 命令行快速试 API（多 provider）
```

脚本入口保留在项目根目录，便于 `import llm_verify_core`；`model_runs/*/run_verify.py` 会把**项目根**加入 `sys.path` 后引用该模块。

---

## 数据流（建议顺序）

1. **原始日志 → 结构化填空表**  
   每条日志行为：`trace_id`、TAB、`request_body`、TAB、`response_body`（详见 `docs/任务指导.txt`）。  
   - 使用 **`extract.py`**：默认读当前目录下的 `e2e_logs/`，写出 **`data/structured_blanks.csv`**。  
   - 或使用 **`prepare_dataset.py e2e_logs -o data/e2e_structured_blanks.csv`**（仅目录输入，流式）。

2. **全量表 → 先验测试集**  
   使用 **`extract_data.py`**，从 `data/structured_blanks.csv` 抽样到 `data/prior_test_*.csv`。  
   - 常用模式 **`crop_subtopic`**：只保留「同一小题内每空都有切图」的题组；`--n` 为**目标行数**（按整组累加，末组可能略超）。  
   - 默认输入/输出路径已指向 **`data/`** 下文件。

3. **先验集 → 大模型质检**  
   使用 **`model_runs/<模型目录>/run_verify.py`**：默认读取 **`data/prior_test_500_crop.csv`**，`MAX_ROWS=None` 表示跑完该文件。结果写入**同模型目录**下的 `result.csv`。  
   质检时 **`verify_with_llm` 默认并发上限 24**（线程池，实际并发为 `min(上限, 组数或行数)`）。环境变量 **`LLM_MAX_WORKERS`** 可覆盖脚本里的 `MAX_WORKERS`（便于一次性加压而不用改多个文件）。安装 **`urllib3`**（见 `requirements.txt`）后启用连接池，减少重复 TLS 握手。遇 API 限流可把 `LLM_MAX_WORKERS` 调小或脚本中 `MAX_WORKERS=1` 串行。

---

## 脚本说明

| 脚本 | 作用 |
|------|------|
| `extract.py` | 解析 TSV 或 `e2e_logs`，生成每空一行的 CSV（含 `topic_title`、`sub_topic_stem`、`ocr_standard_answer`、`answer_img_url`、`blank_coord` 等）。 |
| `prepare_dataset.py` | 仅处理目录型输入，适合超大日志目录，默认输出 `data/e2e_structured_blanks.csv`。 |
| `extract_data.py` | 从 `structured_blanks` 抽样：`subtopic` / `blank` / `crop_subtopic` 等模式。 |
| `llm_verify_core.py` | 共享实现：按 `trace_id + topic_id + sub_topic_id` **合并同一小题多空**为一次请求（可配置）、解析 JSON、写 `llm_*` 列。 |
| `test_api.py` | 交互或参数方式调试 Gemini / GPT，指定 `--csv data/prior_test_100.csv` 等。 |
| `model_runs/*/run_verify.py` | 固定模型名与输出路径，适合批量复现实验。 |

---

## 环境变量

| 变量 | 用途 |
|------|------|
| `GEMINI_API_KEY` 或 `GOOGLE_API_KEY` | Google Gemini REST 调用 |
| `OPENAI_API_KEY` | OpenAI 官方 gpt-* |
| `ARK_API_KEY` / `VOLCENGINE_API_KEY` | 火山方舟（`seed_2_0_lite_260228_v0`） |
| `ZHIPU_API_KEY` | 智谱 BigModel（`glm_4_flash_v0`） |
| `DASHSCOPE_API_KEY` | 阿里云 DashScope 兼容模式（`qwen_turbo_v0`） |
| `LLM_MAX_WORKERS` | 质检并发上限（整数），覆盖各脚本内 `MAX_WORKERS`；限流时可改小 |

上述三方模型脚本均走 **OpenAI Chat Completions 兼容** 接口（`llm_verify_core.call_openai_chat`），仅 `OPENAI_BASE_URL` 与 `model` 不同。火山方舟须在控制台开通对应模型，`model` 填控制台给出的 **模型 ID**（如 `doubao-seed-2-0-lite-260215`）或 **接入点 ID**（`ep-…`），勿使用非官方缩写名。

建议在系统或 `.env`（自行加载）中配置，**不要把密钥写入仓库**。

---

## 常用命令（在项目根目录执行）

```bash
# 1) 从 e2e_logs 生成全量结构化表
python extract.py

# 2) 生成约 500 行全切图先验集（与默认 run_verify 输入一致）
python extract_data.py --mode crop_subtopic -o data/prior_test_500_crop.csv --n 500

# 3) Gemini 质检（默认 data/prior_test_500_crop.csv）
python model_runs/gemini_3.1_flash_lite_v0/run_verify.py

# 4) GPT-5.4 mini 质检
python model_runs/gpt_5_4_mini_v0/run_verify.py

# 5) 火山 Seed / 智谱 GLM-4-Flash / 通义 qwen-turbo（需先设置对应环境变量）
python model_runs/seed_2_0_lite_260228_v0/run_verify.py
python model_runs/glm_4_flash_v0/run_verify.py
python model_runs/qwen_turbo_v0/run_verify.py
```

所有路径均相对于**当前工作目录**；请先 `cd` 到项目根再执行上述命令。

---

## 输出列（质检后）

在输入 CSV 基础上增加模型相关列（具体字段以 `llm_verify_core.write_verified_csv` 为准），一般包括判定是否正确、`error_type`（如 `ocr_misread` / `teacher_error` / `ambiguous`）、`reason`、`confidence` 等。

---

## 依赖

- Python 3.10+（推荐）  
- `pip install -r requirements.txt`（推荐安装 **urllib3**，高并发下复用连接更快）  
- 调用 Gemini/OpenAI 使用 HTTP；无需 `google-genai` 包（以当前 `llm_verify_core` 实现为准）。

如有新环境，用 `python -c "import llm_verify_core"` 在项目根验证模块可加载即可。
