# 目录治理说明（2026-05）

## 原则

- **平台代码**：`backend/`（FastAPI）、`demo/`（本地网页入口）、`prototype/`（前端 UI）  
- **原任务实验**：各业务文件夹保留；**不要**再新增 `- 副本` 目录  
- **试跑样本**：统一在 `原任务/T00x_*/data/` + `demo/task_registry.json` 登记  

## 任务与源码对应

| ID |  canonical 源码 | 备注 |
|----|-----------------|------|
| T001 | `test_chinese/`（主）、`错别字/` 可归档 | 样本：`*/sample.xlsx` 在模型子目录 |
| T002 | `答案卷_划题_错误识别/` | 勿用 `- 副本` |
| T003 | `3.5数学高优抛出/` | `test_cases.csv` + `*/sample_clean.xlsx` |
| T004 | `英语大偏差/` | `original_data/原始数据.csv` |
| T005 | `test_math/初中几何证明/` | `sample.xlsx` |
| T006 | **`数学作图题/`**（有规则与脚本；v0 仅参考） | `sample.xlsx` |
| T007 | `3.6英语高优抛出/` | `*/sample_clean.xlsx` |

## 可删除/忽略

- `答案卷_划题_错误识别 - 副本` → 与 T002 重复  
- `自动化跑批/` → 早期副本，逻辑已并入各任务 + 平台  
- `人工标注/` → 空  
- `划题_古诗词/` → 对话记录，任务归 T002  

## 模型目录约定

每个 `model_runs/<模型名>/` 或 `gemini-3-flash-preview/` 等目录：

- 输入：`sample.xlsx` 或 `sample_clean.xlsx`  
- 输出：`sample_graded.xlsx`、`result.csv`  
- 入口：`run_verify.py` / `grade_*.py`  

平台接入时以 **prepare 后的 CSV** + **用户确认的 Prompt** 为准，不再改各任务脚本。
