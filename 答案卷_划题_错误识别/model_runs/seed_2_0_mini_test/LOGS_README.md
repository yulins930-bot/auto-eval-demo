# Seed Mini 用量与成本日志说明

## 日常质检（run_verify.py）

每次 API 调用追加写入：

- `logs/usage_calls.jsonl` — 每行一次调用，含 **API 原样 `usage_raw`**
- `logs/usage_summary.json` — 当次运行汇总

配置项见 `run_verify.py`：`REASONING_EFFORT`、`USAGE_LOG_JSONL`。

## 专项成本评估（estimate_cost.py）

```bash
# 项目根目录
python model_runs/seed_2_0_mini_test/estimate_cost.py
python model_runs/seed_2_0_mini_test/estimate_cost.py --efforts medium,minimal
python model_runs/seed_2_0_mini_test/estimate_cost.py --efforts medium --repeat 3
```

输出：`cost_runs/<时间戳>/`

| 文件 | 内容 |
|------|------|
| `usage_<effort>.jsonl` | 全量调用日志 |
| `usage_<effort>_summary.json` | token / 费用 / 延迟汇总 |
| `result_<effort>.csv` | 质检结果 |
| `compare_report.json` | 多档位对比 |
| `run_manifest.json` | 运行参数快照 |

## JSONL 单条字段（schema: llm_usage_call_v1）

- **usage_raw**：方舟返回的 `usage` 对象（含 `completion_tokens_details.reasoning_tokens`）
- **usage_normalized**：解析后的整数 token
- **cost_cny**：按 `llm_usage_cost.SEED_2_0_MINI_TIERS` 估算（元）
- **stage**：`prefilter` / `main` / `main_group`
- **latency_ms**、**finish_reason**、**response_id**
- **reasoning_content_chars** / **content_chars**：响应长度（不存全文）

费用以控制台账单为准；本工具用于 **相对对比**（medium vs minimal）与 **单条 OCR 成本** 估算。
