# T003 数学 · 高优抛出批改

按 **标答 + 切图 URL** 自动打分，支持填空/选择/解答题。

## 源码位置

`../3.5数学高优抛出/`

- 全量用例：`test_cases.csv`（约 570 行）
- Prompt 说明：`../3.5数学高优抛出/用例/prompt_template.txt`（已复制到本目录）

## 本目录样本

`data/sample_10rows.csv` — 来自 `test_cases.csv` 前 10 行

## 评分档位

- 解答题：1 / 0.5 / 0 / -1（拒批）
- 客观题：1 / 0 / -1

## 平台待办

与 `classify_english_fill` / 数值分模板接近，但需支持 LaTeX 标答与 `题空号` 定位。
