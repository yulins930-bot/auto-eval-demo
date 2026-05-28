"""
将 analyze_accuracy 中的准确率分析数据可视化为 HTML 报告。
读取与 analyze_accuracy.py 相同的数据源 (sample_graded.xlsx)，生成带图表的 HTML。
（与 Gemini 3.0 Flash 批改流程配套：先运行 grade_homework_gemini30_flash.py。）
"""

import pandas as pd
import json
import os

# 与 analyze_accuracy 一致
EXCEL_FILE = 'sample_graded.xlsx'
OUTPUT_HTML = 'accuracy_report.html'


def load_and_analyze():
    """读取 Excel 并计算与 analyze_accuracy 一致的指标，返回可序列化字典。"""
    try:
        df = pd.read_excel(EXCEL_FILE)
    except FileNotFoundError:
        return None, "找不到 sample_graded.xlsx，请先运行批改脚本生成结果。"
    except Exception as e:
        return None, str(e)

    required = ['judge', 'biezi_1', 'cuozi_1', 'biezi_2', 'cuozi_2']
    missing = [c for c in required if c not in df.columns]
    if missing:
        return None, f"缺少必需列: {missing}"

    total_chars = 0
    correct_chars = 0
    biezi_chars = 0
    cuozi_chars = 0
    correct_judged_as_a = 0
    biezi_judged_as_b = 0
    cuozi_judged_as_c = 0
    correct_judged_wrong = 0
    biezi_judged_wrong = 0
    cuozi_judged_wrong = 0
    error_details = []
    confidence_data = []
    confusion = {
        ('正确', 'a'): 0, ('正确', 'b'): 0, ('正确', 'c'): 0,
        ('别字', 'a'): 0, ('别字', 'b'): 0, ('别字', 'c'): 0,
        ('错字', 'a'): 0, ('错字', 'b'): 0, ('错字', 'c'): 0,
    }

    for idx, row in df.iterrows():
        judge_str = str(row.get('judge', ''))
        if pd.isna(judge_str) or judge_str == '' or judge_str == 'ERROR':
            continue
        num_chars = len(judge_str)
        if num_chars == 0:
            continue

        for i in range(1, min(num_chars + 1, 9)):
            biezi_col = f'biezi_{i}'
            cuozi_col = f'cuozi_{i}'
            confidence_col = f'confidence{i}'
            if biezi_col not in df.columns or cuozi_col not in df.columns:
                continue

            biezi_val = row.get(biezi_col)
            cuozi_val = row.get(cuozi_col)
            if pd.isna(biezi_val) and pd.isna(cuozi_val):
                continue
            biezi_val = 0 if pd.isna(biezi_val) else int(biezi_val)
            cuozi_val = 0 if pd.isna(cuozi_val) else int(cuozi_val)

            if i > len(judge_str):
                continue
            ai_judgment = judge_str[i - 1]

            conf_val = row.get(confidence_col)
            if pd.isna(conf_val):
                conf_val = None
            else:
                try:
                    conf_val = float(conf_val)
                    if conf_val < 0 or conf_val > 100:
                        conf_val = None
                except (ValueError, TypeError):
                    conf_val = None

            total_chars += 1
            human_label = None
            if biezi_val == 1:
                biezi_chars += 1
                human_label = '别字'
                if ai_judgment == 'b':
                    biezi_judged_as_b += 1
                else:
                    biezi_judged_wrong += 1
                    error_details.append({
                        'row': idx + 2, 'char_pos': i, 'human': '别字',
                        'ai': ai_judgment, 'expected': 'b', 'confidence': conf_val
                    })
            elif cuozi_val == 1:
                cuozi_chars += 1
                human_label = '错字'
                if ai_judgment == 'c':
                    cuozi_judged_as_c += 1
                else:
                    cuozi_judged_wrong += 1
                    error_details.append({
                        'row': idx + 2, 'char_pos': i, 'human': '错字',
                        'ai': ai_judgment, 'expected': 'c', 'confidence': conf_val
                    })
            else:
                correct_chars += 1
                human_label = '正确'
                if ai_judgment == 'a':
                    correct_judged_as_a += 1
                else:
                    correct_judged_wrong += 1
                    error_details.append({
                        'row': idx + 2, 'char_pos': i, 'human': '正确',
                        'ai': ai_judgment, 'expected': 'a', 'confidence': conf_val
                    })

            confusion[(human_label, ai_judgment)] = confusion.get((human_label, ai_judgment), 0) + 1
            is_correct = (human_label == '正确' and ai_judgment == 'a') or \
                        (human_label == '别字' and ai_judgment == 'b') or \
                        (human_label == '错字' and ai_judgment == 'c')
            confidence_data.append({
                'human_label': human_label,
                'ai_judgment': ai_judgment,
                'is_correct': is_correct,
                'confidence': conf_val
            })

    # 准确率
    correct_accuracy = (correct_judged_as_a / correct_chars * 100) if correct_chars > 0 else 0
    biezi_accuracy = (biezi_judged_as_b / biezi_chars * 100) if biezi_chars > 0 else 0
    cuozi_accuracy = (cuozi_judged_as_c / cuozi_chars * 100) if cuozi_chars > 0 else 0
    total_correct = correct_judged_as_a + biezi_judged_as_b + cuozi_judged_as_c
    total_accuracy = (total_correct / total_chars * 100) if total_chars > 0 else 0

    # 置信度区间准确率
    conf_df = pd.DataFrame(confidence_data)
    conf_with = conf_df[conf_df['confidence'].notna()].copy()
    confidence_ranges = [
        (0, 50, "0-50"), (50, 70, "50-70"), (70, 85, "70-85"),
        (85, 95, "85-95"), (95, 101, "95-100")
    ]
    range_stats = []
    if len(conf_with) > 0:
        for low, high, label in confidence_ranges:
            r = conf_with[(conf_with['confidence'] >= low) & (conf_with['confidence'] < high)]
            if len(r) > 0:
                acc = r['is_correct'].sum() / len(r) * 100
                range_stats.append({'label': label, 'count': len(r), 'correct': int(r['is_correct'].sum()), 'accuracy': round(acc, 2)})

    # 混淆矩阵 3x3 数组（行=人工：正确/别字/错字，列=AI：a/b/c）
    human_order = ['正确', '别字', '错字']
    ai_order = ['a', 'b', 'c']
    confusion_matrix = [[confusion.get((h, a), 0) for a in ai_order] for h in human_order]

    # 置信度分布：按区间计数（用于直方图）
    conf_hist_bins = [0, 25, 50, 75, 100]
    conf_hist = []
    for j in range(len(conf_hist_bins) - 1):
        low, high = conf_hist_bins[j], conf_hist_bins[j + 1]
        n = conf_with[(conf_with['confidence'] >= low) & (conf_with['confidence'] < high)].shape[0] if len(conf_with) > 0 else 0
        conf_hist.append({'label': f'{low}-{high}', 'count': n})

    data = {
        'total_chars': total_chars,
        'correct_chars': correct_chars,
        'biezi_chars': biezi_chars,
        'cuozi_chars': cuozi_chars,
        'correct_judged_as_a': correct_judged_as_a,
        'biezi_judged_as_b': biezi_judged_as_b,
        'cuozi_judged_as_c': cuozi_judged_as_c,
        'total_correct': total_correct,
        'correct_accuracy': round(correct_accuracy, 2),
        'biezi_accuracy': round(biezi_accuracy, 2),
        'cuozi_accuracy': round(cuozi_accuracy, 2),
        'total_accuracy': round(total_accuracy, 2),
        'correct_judged_wrong': correct_judged_wrong,
        'biezi_judged_wrong': biezi_judged_wrong,
        'cuozi_judged_wrong': cuozi_judged_wrong,
        'confusion_matrix': confusion_matrix,
        'human_labels': human_order,
        'ai_labels': ai_order,
        'accuracy_bars': [
            {'name': '正确字判对率', 'value': correct_accuracy, 'detail': f'{correct_judged_as_a}/{correct_chars}'},
            {'name': '别字判对率', 'value': biezi_accuracy, 'detail': f'{biezi_judged_as_b}/{biezi_chars}'},
            {'name': '错字判对率', 'value': cuozi_accuracy, 'detail': f'{cuozi_judged_as_c}/{cuozi_chars}'},
            {'name': '总体准确率', 'value': total_accuracy, 'detail': f'{total_correct}/{total_chars}'},
        ],
        'confidence_range_stats': range_stats,
        'confidence_histogram': conf_hist,
        'has_confidence': len(conf_with) > 0,
        'confidence_mean': round(conf_with['confidence'].mean(), 2) if len(conf_with) > 0 else None,
        'confidence_std': round(conf_with['confidence'].std(), 2) if len(conf_with) > 0 else None,
        'error_details_preview': error_details[:30],
        'error_counts': [
            {'name': '正确字被误判', 'value': correct_judged_wrong},
            {'name': '别字被误判', 'value': biezi_judged_wrong},
            {'name': '错字被误判', 'value': cuozi_judged_wrong},
        ],
    }
    return data, None


def build_html(data):
    """根据 data 字典生成完整 HTML 字符串。"""
    json_str = json.dumps(data, ensure_ascii=False)

    return f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>AI 判断准确率分析报告</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
  <style>
    :root {{ font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; padding: 24px; background: #f5f6fa; color: #1a1a2e; }}
    .container {{ max-width: 960px; margin: 0 auto; }}
    h1 {{ font-size: 1.75rem; margin-bottom: 8px; color: #16213e; }}
    .subtitle {{ color: #666; margin-bottom: 24px; }}
    section {{ background: #fff; border-radius: 12px; padding: 20px; margin-bottom: 20px; box-shadow: 0 2px 8px rgba(0,0,0,0.06); }}
    section h2 {{ font-size: 1.15rem; margin: 0 0 16px 0; color: #0f3460; border-bottom: 2px solid #e94560; padding-bottom: 8px; }}
    .stats-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 12px; margin-bottom: 16px; }}
    .stat-card {{ background: linear-gradient(135deg, #0f3460 0%, #16213e 100%); color: #fff; padding: 16px; border-radius: 10px; text-align: center; }}
    .stat-card .value {{ font-size: 1.75rem; font-weight: 700; }}
    .stat-card .label {{ font-size: 0.85rem; opacity: 0.9; margin-top: 4px; }}
    .chart-wrap {{ position: relative; height: 280px; margin: 16px 0; }}
    table {{ width: 100%; border-collapse: collapse; }}
    th, td {{ border: 1px solid #ddd; padding: 10px 12px; text-align: center; }}
    th {{ background: #0f3460; color: #fff; }}
    tr:nth-child(even) {{ background: #f8f9fa; }}
    .confusion-cell {{ font-weight: 600; }}
    .confusion-cell.diag {{ background: #d4edda; color: #155724; }}
    .confusion-cell.off {{ background: #f8d7da; color: #721c24; }}
    .error-msg {{ padding: 24px; text-align: center; color: #721c24; background: #f8d7da; border-radius: 12px; }}
    .preview-table {{ font-size: 0.9rem; }}
    .preview-table td {{ padding: 6px 10px; }}
    footer {{ text-align: center; color: #888; font-size: 0.85rem; margin-top: 24px; }}
  </style>
</head>
<body>
  <div class="container">
    <h1>AI 判断准确率分析报告</h1>
    <p class="subtitle">数据来源: {EXCEL_FILE} · 与 analyze_accuracy 一致</p>
    <div id="content"></div>
    <footer>由 visualize_accuracy.py 生成</footer>
  </div>
  <script>
    const data = {json_str};
    const content = document.getElementById('content');

    function el(tag, attrs, children) {{
      const e = document.createElement(tag);
      if (attrs) for (const k in attrs) {{
        if (k === 'className') e.className = attrs[k];
        else if (k === 'innerHTML') e.innerHTML = attrs[k];
        else if (k.startsWith('on')) e[k] = attrs[k];
        else if (k !== 'style' && typeof attrs[k] === 'object') e.setAttribute(k, JSON.stringify(attrs[k]));
        else e.setAttribute(k, attrs[k]);
      }}
      if (attrs && attrs.style) for (const k in attrs.style) e.style[k] = attrs.style[k];
      if (children) children.forEach(c => {{ if (typeof c === 'string') e.appendChild(document.createTextNode(c)); else if (c) e.appendChild(c); }});
      return e;
    }}

    // 概览
    const s = document.createElement('section');
    s.innerHTML = '<h2>概览</h2>';
    const grid = el('div', {{ className: 'stats-grid' }});
    grid.appendChild(el('div', {{ className: 'stat-card' }}, [el('div', {{ className: 'value' }}, [String(data.total_chars)]), el('div', {{ className: 'label' }}, ['总字符数'])]));
    grid.appendChild(el('div', {{ className: 'stat-card' }}, [el('div', {{ className: 'value' }}, [String(data.correct_chars)]), el('div', {{ className: 'label' }}, ['人工标注正确'])]));
    grid.appendChild(el('div', {{ className: 'stat-card' }}, [el('div', {{ className: 'value' }}, [String(data.biezi_chars)]), el('div', {{ className: 'label' }}, ['人工标注别字'])]));
    grid.appendChild(el('div', {{ className: 'stat-card' }}, [el('div', {{ className: 'value' }}, [String(data.cuozi_chars)]), el('div', {{ className: 'label' }}, ['人工标注错字'])]));
    s.appendChild(grid);
    content.appendChild(s);

    // 准确率条形图
    const sec2 = document.createElement('section');
    sec2.innerHTML = '<h2>准确率</h2><div class="chart-wrap"><canvas id="chartAccuracy"></canvas></div>';
    content.appendChild(sec2);
    new Chart(document.getElementById('chartAccuracy'), {{
      type: 'bar',
      data: {{
        labels: data.accuracy_bars.map(x => x.name),
        datasets: [{{
          label: '准确率 (%)',
          data: data.accuracy_bars.map(x => x.value),
          backgroundColor: ['#4ecca3', '#5d8bf4', '#e94560', '#0f3460'],
        }}]
      }},
      options: {{
        indexAxis: 'y',
        responsive: true,
        maintainAspectRatio: false,
        plugins: {{ legend: {{ display: false }}, tooltip: {{ callbacks: {{ afterLabel: (ctx) => data.accuracy_bars[ctx.dataIndex].detail }} }} }},
        scales: {{ x: {{ max: 100, title: {{ display: true, text: '准确率 (%)' }} }} }}
      }}
    }});

    // 混淆矩阵
    const sec3 = document.createElement('section');
    sec3.innerHTML = '<h2>混淆矩阵（人工标注 vs AI 判断）</h2>';
    const tbl = document.createElement('table');
    let tr = document.createElement('tr');
    tr.appendChild(document.createElement('th'));
    data.ai_labels.forEach(a => {{ const th = document.createElement('th'); th.textContent = 'AI=' + a; tr.appendChild(th); }});
    tbl.appendChild(tr);
    data.confusion_matrix.forEach((row, i) => {{
      tr = document.createElement('tr');
      const th = document.createElement('th');
      th.textContent = data.human_labels[i];
      tr.appendChild(th);
      row.forEach((cell, j) => {{
        const td = document.createElement('td');
        td.textContent = cell;
        td.className = 'confusion-cell ' + (i === j ? 'diag' : 'off');
        tr.appendChild(td);
      }});
      tbl.appendChild(tr);
    }});
    sec3.appendChild(tbl);
    content.appendChild(sec3);

    // 误判次数
    const sec4 = document.createElement('section');
    sec4.innerHTML = '<h2>误判分析</h2><div class="chart-wrap"><canvas id="chartErrors"></canvas></div>';
    content.appendChild(sec4);
    new Chart(document.getElementById('chartErrors'), {{
      type: 'bar',
      data: {{
        labels: data.error_counts.map(x => x.name),
        datasets: [{{
          label: '次数',
          data: data.error_counts.map(x => x.value),
          backgroundColor: ['#ff6b6b', '#feca57', '#ff9ff3'],
        }}]
      }},
      options: {{
        responsive: true,
        maintainAspectRatio: false,
        plugins: {{ legend: {{ display: false }} }},
        scales: {{ y: {{ beginAtZero: true }} }}
      }}
    }});

    // 置信度
    if (data.has_confidence && data.confidence_range_stats.length > 0) {{
      const sec5 = document.createElement('section');
      sec5.innerHTML = '<h2>置信度分析</h2>';
      const p = document.createElement('p');
      p.textContent = '平均置信度: ' + data.confidence_mean + (data.confidence_std != null ? '，标准差: ' + data.confidence_std : '');
      p.style.marginBottom = '12px';
      sec5.appendChild(p);
      sec5.appendChild(el('div', {{ className: 'chart-wrap' }}, [el('canvas', {{ id: 'chartConfRange' }})]));
      content.appendChild(sec5);
      new Chart(document.getElementById('chartConfRange'), {{
        type: 'bar',
        data: {{
          labels: data.confidence_range_stats.map(x => x.label),
          datasets: [{{
            label: '准确率 (%)',
            data: data.confidence_range_stats.map(x => x.accuracy),
            backgroundColor: '#5d8bf4',
          }}]
          }},
        options: {{
          responsive: true,
          maintainAspectRatio: false,
          plugins: {{ legend: {{ display: false }}, tooltip: {{ callbacks: {{ afterLabel: (t) => {{
            const r = data.confidence_range_stats[t.dataIndex];
            return r.correct + '/' + r.count + ' = ' + r.accuracy + '%';
          }} }} }} }},
          scales: {{ y: {{ max: 100, title: {{ display: true, text: '准确率 (%)' }} }} }}
        }}
      }});
    }}

    // 错误示例
    if (data.error_details_preview && data.error_details_preview.length > 0) {{
      const sec6 = document.createElement('section');
      sec6.innerHTML = '<h2>错误示例（前 ' + data.error_details_preview.length + ' 条）</h2>';
      const t = document.createElement('table');
      t.className = 'preview-table';
      t.innerHTML = '<thead><tr><th>行</th><th>字位</th><th>人工</th><th>AI</th><th>期望</th><th>置信度</th></tr></thead><tbody></tbody>';
      const tbody = t.querySelector('tbody');
      data.error_details_preview.forEach(err => {{
        const tr = document.createElement('tr');
        tr.innerHTML = '<td>' + err.row + '</td><td>' + err.char_pos + '</td><td>' + err.human + '</td><td>' + err.ai + '</td><td>' + err.expected + '</td><td>' + (err.confidence != null ? err.confidence : '-') + '</td>';
        tbody.appendChild(tr);
      }});
      sec6.appendChild(t);
      content.appendChild(sec6);
    }}
  </script>
</body>
</html>
'''


def main():
    data, err = load_and_analyze()
    if err:
        html = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"><title>准确率报告</title></head>
<body><div class="error-msg" style="font-family:sans-serif;padding:24px;">{err}</div></body>
</html>'''
    else:
        html = build_html(data)
    with open(OUTPUT_HTML, 'w', encoding='utf-8') as f:
        f.write(html)
    print(f"已生成: {os.path.abspath(OUTPUT_HTML)}")


if __name__ == '__main__':
    main()
