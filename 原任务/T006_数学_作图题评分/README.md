# T006 数学 · 作图题按采分点评分

## 源码位置

- `../数学作图题/`（当前版）
- `../数学作图题_v0/`（旧版，结构相同）

## 依赖

- `sample.xlsx` — 学生作答 + 题目信息（仓库内未见，需自备）
- `rules/数学评分规则.txt` — 采分点规则（已从源码复制）
- `std_images/image1..6.png` — 标答图（若有）

## 入口脚本

`run_eval.py` → `gemini_eval.py`

## 平台映射

- 模板：`score_drawing_math.j2`
- `output.format`: `per_point`
