# T001 语文 · 错别字/别字识别

## 源码位置

- 主目录：`../test_chinese/`（多版本实验 v1–v4）
- 精简副本：`../错别字/`、`../自动化跑批/错别字/`

## 数据要求

| 列 | 说明 |
|----|------|
| `image` | Excel **内嵌**手写答案图 |
| `正确答案` | 标准汉字 |
| `judge` / `biezi_N` / `cuozi_N` | AI 输出或人工标注 |

完整说明见：`../test_chinese/v1/gemini_3.0_flash_v1_temp=0/SAMPLE_DATASET.md`

## 样本状态

当前仓库**未包含** `sample.xlsx`（可能在本机其他路径）。试跑请复制一份到 `data/sample.xlsx`（建议 ≤30 行）。

## 平台映射

- `task_type`: `verification`
- `output.format`: `judge_abc`（a=对，b=别字，c=错字）
- 模板：`backend/prompts/templates/classify_chinese_typo.j2`

## 参考 Prompt

见同目录 `prompt_reference.txt`（摘自历史 Cursor 重构说明，非最终生产 Prompt）。
