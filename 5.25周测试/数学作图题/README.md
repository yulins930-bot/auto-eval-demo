# 数学作图题 · 模型评测（5.25 周测试）

本目录存放 **数学作图题** 的样本数据、跑批结果与评测报告。

## 快速入口

| 你想看什么 | 打开 |
|-----------|------|
| **GPT 5.5 完整报告（推荐）** | [`评测报告_GPT5.5.html`](评测报告_GPT5.5.html) |
| 指标含义（外行 + 专业） | [`评测说明.md`](评测说明.md) |
| Gemini vs GPT 对比数据 | [`stats_g35_gpt55.json`](stats_g35_gpt55.json) |
| 原始跑批 CSV | [`sample_作图题_g3.5flash+GPT5.5.csv`](sample_作图题_g3.5flash+GPT5.5.csv) |

## 目录结构

```
数学作图题/
├── README.md                          ← 本文件（索引）
├── 评测说明.md                         ← 指标 glossary
├── 需求 - 数学作图题.txt               ← 业务需求说明
│
├── sample_作图题_g3.5flash+GPT5.5.csv  ← 主数据：人工标注 + 多模型输出
├── sample_数学作图题_g3.5flash.csv     ← 仅 Gemini 的样本（历史）
├── sample_数学作图题_结果.csv          ← 早期结果表（历史）
│
├── analyze_g35_gpt55.py               ← 双模型统计 → stats_g35_gpt55.json
├── report_gpt55.py                    ← GPT5.5 HTML 报告
├── analyze_eval.py                    ← 单模型报告流水线（旧，豆包等）
│
├── 评测报告_GPT5.5.html                ← ★ GPT 5.5 报告（含差异化说明）
├── 评测报告.html                       ← 旧版单模型报告（勿与上混淆）
├── stats_g35_gpt55.json               ← Gemini + GPT 数值结果
├── gpt55_report_data.json             ← GPT 报告用结构化数据
├── stats_by_point.json / model_outputs.json  ← analyze_eval 中间产物
```

## 如何重新生成报告

在项目目录下执行：

```bash
# 1. 双模型对比统计（终端输出 + JSON）
python analyze_g35_gpt55.py

# 2. GPT 5.5 HTML 报告（含差异化章节）
python report_gpt55.py
```

依赖：`pandas`；评分规则读取上级目录 `数学作图题/数学评分规则.txt`。

## 评测范围

- **科目**：数学作图题（`topic_id` 在数学评分规则内）
- **样本**：CSV 按 `topic_id + 学生作答原图` 去重
- **对照标准**：表格中人工列 `采分点1`～`采分点5`（及原因列）
- **题目**：当前 3 道（5 点 + 3 点 + 3 点）

## 模型列说明（CSV）

| 列前缀 | 模型 |
|--------|------|
| `Gemini_3_5_Flash_*` | Gemini 3.5 Flash |
| `GPT_5_5_*` | GPT 5.5 |
| `豆包_Seed_Pro_*` | 豆包 Seed Pro（本批未单独出报告） |

## 关于「GPT 是否全给满分」

详见 HTML 报告 **第二章·差异化验证**，核心外行指标：

- **满分率对比**：模型 vs 人工是否接近
- **扣分识别率**：人工判 0 分时，模型是否也判 0
- **乱给满分率**：人工 0 分、模型仍给满分的比例

专业补充指标见 `评测说明.md`（Cohen's κ 等）。
