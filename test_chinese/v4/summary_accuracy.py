"""
汇总所有模型的批阅效果，生成带可视化图表的 HTML 报告。
自动扫描各模型目录下的 accuracy_report.txt 或 accuracy_report.html，提取准确率数据并对比展示。
"""

import os
import re
import json

# 模型目录名 -> 显示名称
MODEL_DISPLAY_NAMES = {
    'gemini_3.0_flash_v0': 'Gemini 3.0 Flash',
    'gemini_3.1_pro_v0': 'Gemini 3.1 Pro',
    'gpt_5.5_v0': 'GPT-5.5 (gpt-5.5-2026-04-23)',
    'gpt_5.2_v0': 'GPT 5.2',
    'seed_1.6': 'Seed 1.6',
    'seed_2.0_pro_v0': 'Seed 2.0 Pro',
    'glm_4.6v_flash_v0': 'GLM-4.6V-Flash',
}


def parse_txt_report(filepath):
    """从 accuracy_report.txt 解析 AI 准确率（仅 AI 部分，不含 OCR）。"""
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()
    # 只取 OCR 之前的内容，避免解析到 OCR 的准确率
    ocr_pos = content.find('OCR判别能力分析')
    if ocr_pos > 0:
        content = content[:ocr_pos]
    result = {}
    patterns = [
        (r'总字符数:\s*(\d+)', 'total_chars', 1),
        (r'正确字判对几率:\s*(\d+)/(\d+)\s*=\s*([\d.]+)%', 'correct_accuracy', 3),
        (r'别字判对几率:\s*(\d+)/(\d+)\s*=\s*([\d.]+)%', 'biezi_accuracy', 3),
        (r'错字判对几率:\s*(\d+)/(\d+)\s*=\s*([\d.]+)%', 'cuozi_accuracy', 3),
        (r'总体准确率:\s*(\d+)/(\d+)\s*=\s*([\d.]+)%', 'total_accuracy', 3),
    ]
    for pattern, key, group_idx in patterns:
        m = re.search(pattern, content)
        if m:
            val = m.group(group_idx)
            result[key] = int(val) if key == 'total_chars' else float(val)
    return result if all(k in result for k in ['correct_accuracy', 'biezi_accuracy', 'cuozi_accuracy', 'total_accuracy']) else None


def parse_ocr_txt_report(filepath):
    """从 accuracy_report.txt 解析 OCR 准确率（仅 OCR 部分）。用于现状基准。"""
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()
    ocr_start = content.find('OCR判别能力分析')
    if ocr_start < 0:
        return None
    content = content[ocr_start:]
    result = {}
    patterns = [
        (r'OCR判断的字符数:\s*(\d+)', 'total_chars', 1),
        (r'正确字判对几率:\s*(\d+)/(\d+)\s*=\s*([\d.]+)%', 'correct_accuracy', 3),
        (r'别字判对几率:\s*(\d+)/(\d+)\s*=\s*([\d.]+)%', 'biezi_accuracy', 3),
        (r'错字判对几率:\s*(\d+)/(\d+)\s*=\s*([\d.]+)%', 'cuozi_accuracy', 3),
        (r'OCR总体准确率:\s*(\d+)/(\d+)\s*=\s*([\d.]+)%', 'total_accuracy', 3),
    ]
    for pattern, key, group_idx in patterns:
        m = re.search(pattern, content)
        if m:
            val = m.group(group_idx)
            result[key] = int(val) if key == 'total_chars' else float(val)
    return result if all(k in result for k in ['correct_accuracy', 'biezi_accuracy', 'cuozi_accuracy', 'total_accuracy']) else None


def parse_html_report(filepath):
    """从 accuracy_report.html 提取嵌入的 JSON 数据。"""
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()
    m = re.search(r'const data = (\{.*?\});', content, re.DOTALL)
    if not m:
        return None
    try:
        data = json.loads(m.group(1))
        return {
            'correct_accuracy': data.get('correct_accuracy'),
            'biezi_accuracy': data.get('biezi_accuracy'),
            'cuozi_accuracy': data.get('cuozi_accuracy'),
            'total_accuracy': data.get('total_accuracy'),
            'total_chars': data.get('total_chars'),
        }
    except json.JSONDecodeError:
        return None


# 现状基准：以 gemini_3.0_flash_v0 的 OCR 结果为准
XIANZHUANG_FOLDER = 'gemini_3.0_flash_v0'


def collect_all_reports(root_dir):
    """扫描根目录下所有模型子目录，收集准确率数据。现状以 gemini_3.0_flash_v0 的 OCR 结果为准。"""
    results = []
    xianzhuang_data = None

    for name in os.listdir(root_dir):
        subdir = os.path.join(root_dir, name)
        if not os.path.isdir(subdir):
            continue
        txt_path = os.path.join(subdir, 'accuracy_report.txt')
        html_path = os.path.join(subdir, 'accuracy_report.html')
        data = None
        if os.path.isfile(txt_path):
            data = parse_txt_report(txt_path)
        if data is None and os.path.isfile(html_path):
            data = parse_html_report(html_path)
        if data and all(k in data and data[k] is not None for k in ['correct_accuracy', 'biezi_accuracy', 'cuozi_accuracy', 'total_accuracy']):
            display_name = MODEL_DISPLAY_NAMES.get(name, name)
            results.append({'model': display_name, 'folder': name, **data})

    # 现状 = gemini_3.0_flash_v0 的 OCR 结果
    xianzhuang_txt = os.path.join(root_dir, XIANZHUANG_FOLDER, 'accuracy_report.txt')
    if os.path.isfile(xianzhuang_txt):
        xianzhuang_data = parse_ocr_txt_report(xianzhuang_txt)

    # 现状放在最前，作为基准参考；其余模型（含 Gemini 3.0 Flash）按总体准确率排序
    sorted_models = sorted(results, key=lambda x: -x['total_accuracy'])
    if xianzhuang_data:
        xianzhuang_row = {'model': '现状', 'folder': XIANZHUANG_FOLDER, 'is_xianzhuang': True, **xianzhuang_data}
        return [xianzhuang_row] + sorted_models
    return sorted_models


def generate_macro_analysis(results):
    """基于数据生成宏观分析结论。"""
    models_only = [r for r in results if r.get('model') != '现状']
    if not models_only:
        return []
    xianzhuang = next((r for r in results if r.get('model') == '现状'), None)
    best_total_m = max(models_only, key=lambda x: x['total_accuracy'])
    worst_total_m = min(models_only, key=lambda x: x['total_accuracy'])
    best_cuozi_m = max(models_only, key=lambda x: x['cuozi_accuracy'])
    worst_cuozi_m = min(models_only, key=lambda x: x['cuozi_accuracy'])
    avg_total = sum(r['total_accuracy'] for r in models_only) / len(models_only)
    avg_cuozi = sum(r['cuozi_accuracy'] for r in models_only) / len(models_only)
    avg_biezi = sum(r['biezi_accuracy'] for r in models_only) / len(models_only)
    avg_correct = sum(r['correct_accuracy'] for r in models_only) / len(models_only)
    total_chars_list = [r.get('total_chars') for r in results if r.get('total_chars')]
    sample_range = f"{min(total_chars_list):,}～{max(total_chars_list):,} 字符" if total_chars_list else "—"

    insights = []
    insights.append(f"<strong>1. 样本概况</strong>：本次评测覆盖 {len(models_only)} 个 AI 模型，各模型样本量 {sample_range}，以 OCR 识别结果作为现状基准进行对比。")
    insights.append(f"<strong>2. 总体表现</strong>：AI 模型总体准确率区间为 {worst_total_m['total_accuracy']:.1f}%～{best_total_m['total_accuracy']:.1f}%，均值 {avg_total:.1f}%。{best_total_m['model']} 以 {best_total_m['total_accuracy']:.1f}% 领先。")
    insights.append(f"<strong>3. 正确字识别</strong>：各模型正确字判对率普遍较高（{avg_correct:.1f}% 均值），说明对「无错误」字符的识别较为稳定。")
    insights.append(f"<strong>4. 错字识别短板</strong>：错字判对率整体偏低（均值 {avg_cuozi:.1f}%），是制约总体准确率的核心瓶颈；{worst_cuozi_m['model']} 仅 {worst_cuozi_m['cuozi_accuracy']:.1f}%，{best_cuozi_m['model']} 达 {best_cuozi_m['cuozi_accuracy']:.1f}%。")
    insights.append(f"<strong>5. 别字识别</strong>：别字判对率均值 {avg_biezi:.1f}%，介于正确字与错字之间，部分模型（如 {max(models_only, key=lambda x: x['biezi_accuracy'])['model']}）在别字识别上表现突出。")
    if xianzhuang:
        diff = best_total_m['total_accuracy'] - xianzhuang['total_accuracy']
        if diff > 0:
            insights.append(f"<strong>6. 与现状对比</strong>：最优 AI 模型总体准确率较 OCR 现状基准高 {diff:.1f} 个百分点，说明 AI 语义理解在错别字判别上具有提升空间。")
        else:
            insights.append(f"<strong>6. 与现状对比</strong>：OCR 现状基准总体准确率 {xianzhuang['total_accuracy']:.1f}%，AI 模型在错字识别等维度仍有优化空间。")
    insights.append(f"<strong>7. 建议</strong>：建议针对错字场景加强 prompt 设计与样本训练，重点提升错字判对率；同时可结合别字、错字的混淆模式进行定向优化。")
    return insights


def build_summary_html(results, output_path):
    """生成带图表的汇总 HTML。"""
    if not results:
        html = '''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"><title>语文错别字评测</title></head>
<body><p style="padding:24px;font-family:sans-serif;">未找到任何模型的 accuracy_report.txt 或 accuracy_report.html。</p></body></html>'''
    else:
        labels = [r['model'] for r in results]
        correct_vals = [r['correct_accuracy'] for r in results]
        biezi_vals = [r['biezi_accuracy'] for r in results]
        cuozi_vals = [r['cuozi_accuracy'] for r in results]
        total_vals = [r['total_accuracy'] for r in results]
        colors = ['#4ecca3', '#5d8bf4', '#e94560', '#0f3460', '#f39c12', '#9b59b6']
        total_chars_list = [r.get('total_chars') for r in results if r.get('total_chars')]
        sample_note = f"样本量：各模型 {min(total_chars_list):,}～{max(total_chars_list):,} 字符" if total_chars_list else ""

        analysis_html = "".join(f"<p>{p}</p>" for p in generate_macro_analysis(results))

        html = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>语文错别字评测</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
  <style>
    :root {{ font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; padding: 24px; background: #f5f6fa; color: #1a1a2e; }}
    .container {{ max-width: 1100px; margin: 0 auto; }}
    h1 {{ font-size: 1.75rem; margin-bottom: 8px; color: #16213e; }}
    .subtitle {{ color: #666; margin-bottom: 4px; }}
    .sample-note {{ color: #888; font-size: 0.9rem; margin-bottom: 24px; }}
    section {{ background: #fff; border-radius: 12px; padding: 20px; margin-bottom: 20px; box-shadow: 0 2px 8px rgba(0,0,0,0.06); }}
    section h2 {{ font-size: 1.15rem; margin: 0 0 16px 0; color: #0f3460; border-bottom: 2px solid #e94560; padding-bottom: 8px; }}
    .chart-wrap {{ position: relative; height: 360px; margin: 16px 0; }}
    table {{ width: 100%; border-collapse: collapse; }}
    th, td {{ border: 1px solid #ddd; padding: 10px 12px; text-align: center; }}
    th {{ background: #0f3460; color: #fff; }}
    tr:nth-child(even) {{ background: #f8f9fa; }}
    .rank-1 {{ background: #e8f5e9 !important; font-weight: 600; }}
    .xianzhuang {{ background: #fff8e1 !important; font-weight: 600; border-left: 4px solid #ff9800; }}
    .analysis {{ line-height: 1.8; color: #333; }}
    .analysis p {{ margin: 0 0 12px 0; }}
    footer {{ text-align: center; color: #888; font-size: 0.85rem; margin-top: 24px; }}
  </style>
</head>
<body>
  <div class="container">
    <h1>语文错别字评测</h1>
    <p class="subtitle">AI 模型批阅效果汇总 · 现状基准：OCR（gemini_3.0_flash_v0）</p>
    <p class="sample-note">{sample_note}</p>

    <section>
      <h2>宏观分析</h2>
      <div class="analysis">{analysis_html}</div>
    </section>

    <section>
      <h2>总体准确率对比</h2>
      <div class="chart-wrap"><canvas id="chartTotal"></canvas></div>
    </section>

    <section>
      <h2>分项准确率对比（正确字 / 别字 / 错字）</h2>
      <div class="chart-wrap"><canvas id="chartBreakdown"></canvas></div>
    </section>

    <section>
      <h2>数据明细表</h2>
      <table>
        <thead>
          <tr>
            <th>模型</th>
            <th>样本量</th>
            <th>正确字判对率</th>
            <th>别字判对率</th>
            <th>错字判对率</th>
            <th>总体准确率</th>
          </tr>
        </thead>
        <tbody>
'''
        models_only = [r for r in results if r.get('model') != '现状']
        best_total = max(r['total_accuracy'] for r in models_only) if models_only else 0
        for r in results:
            if r.get('model') == '现状':
                row_class = ' class="xianzhuang"'
            elif r['total_accuracy'] == best_total:
                row_class = ' class="rank-1"'
            else:
                row_class = ''
            sample_cell = f"{r.get('total_chars', 0):,}" if r.get('total_chars') else "—"
            html += f'          <tr{row_class}><td>{r["model"]}</td><td>{sample_cell}</td><td>{r["correct_accuracy"]:.2f}%</td><td>{r["biezi_accuracy"]:.2f}%</td><td>{r["cuozi_accuracy"]:.2f}%</td><td>{r["total_accuracy"]:.2f}%</td></tr>\n'
        html += '''        </tbody>
      </table>
    </section>

    <footer>由 summary_accuracy.py 生成</footer>
  </div>

  <script>
'''
        html += f'    const labels = {json.dumps(labels)};\n'
        html += f'    const correctVals = {json.dumps(correct_vals)};\n'
        html += f'    const bieziVals = {json.dumps(biezi_vals)};\n'
        html += f'    const cuoziVals = {json.dumps(cuozi_vals)};\n'
        html += f'    const totalVals = {json.dumps(total_vals)};\n'
        html += '''    const colors = ['#4ecca3', '#5d8bf4', '#e94560', '#0f3460', '#f39c12', '#9b59b6'];

    new Chart(document.getElementById('chartTotal'), {
      type: 'bar',
      data: {
        labels: labels,
        datasets: [{
          label: '总体准确率 (%)',
          data: totalVals,
          backgroundColor: labels.map((l, i) => l === '现状' ? '#ff9800' : colors[i % colors.length]),
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { afterLabel: (ctx) => totalVals[ctx.dataIndex].toFixed(2) + '%' } }
        },
        scales: {
          y: { min: 0, max: 100, title: { display: true, text: '准确率 (%)' } },
          x: { title: { display: true, text: '模型' } }
        }
      }
    });

    new Chart(document.getElementById('chartBreakdown'), {
      type: 'bar',
      data: {
        labels: labels,
        datasets: [
          { label: '正确字判对率', data: correctVals, backgroundColor: '#4caf50' },
          { label: '别字判对率', data: bieziVals, backgroundColor: '#ff9800' },
          { label: '错字判对率', data: cuoziVals, backgroundColor: '#d32f2f' },
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { position: 'top' },
          tooltip: { callbacks: { afterLabel: (ctx) => ctx.raw.toFixed(2) + '%' } }
        },
        scales: {
          y: { min: 0, max: 100, title: { display: true, text: '准确率 (%)' } },
          x: { title: { display: true, text: '模型' } }
        }
      }
    });
  </script>
</body>
</html>
'''
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(html)
    return output_path


def main():
    root_dir = os.path.dirname(os.path.abspath(__file__))
    output_path = os.path.join(root_dir, 'accuracy_summary.html')
    results = collect_all_reports(root_dir)
    build_summary_html(results, output_path)
    print(f"已汇总 {len(results)} 个模型: {[r['model'] for r in results]}")
    print(f"报告已生成: {os.path.abspath(output_path)}")


if __name__ == '__main__':
    main()
