# T002 语文 · 答案卷 OCR 标答质检

判断 **OCR 标答** 是否与题干、语境一致（区分 OCR 误识 vs 老师标答问题）。

## 源码位置

`../答案卷_划题_错误识别/`（勿用 `- 副本` 目录试跑）

详细流程见该目录 `README.md`。

## 本目录样本

| 文件 | 行数 | 来源 |
|------|------|------|
| `data/sample_10rows.csv` | 10 | `data/prior_test_100.csv` 前 10 行 |

## 关键字段

- `sub_topic_stem` — 小题题干
- `ocr_standard_answer` — OCR 标答
- `answer_img_url` — 学生作答切图 URL
- `blank_coord` — 题空坐标 JSON

## 跑批脚本入口

`llm_verify_core.py` + `model_runs/*/run_verify.py`

## 平台待办

需新增 Adapter：`csv_url_image`；输出为 JSON（`error_type` / `reason`），尚无对应 Jinja 模板。
