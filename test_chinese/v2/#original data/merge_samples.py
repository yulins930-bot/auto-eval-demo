import pandas as pd
import numpy as np
import sys

sys.stdout.reconfigure(encoding='utf-8')

# ============================
# 读取源文件（不修改源文件）
# ============================
df_new = pd.read_excel('sample_new.xlsx')
df_old = pd.read_excel('sample.xlsx')

print(f'sample_new: {df_new.shape[0]} 行, {df_new.shape[1]} 列')
print(f'sample: {df_old.shape[0]} 行, {df_old.shape[1]} 列')

# ============================
# 确定最大字符数 → 决定列数
# ============================
def get_char_count(text):
    """提取去掉空格后的字符数"""
    if pd.isna(text):
        return 0
    return len(str(text).replace(' ', ''))

max_chars_new = df_new['正确答案'].apply(get_char_count).max()
max_chars_old = df_old['正确答案'].apply(get_char_count).max()
MAX_N = max(max_chars_new, max_chars_old)
print(f'sample_new 最大字数: {max_chars_new}, sample 最大字数: {max_chars_old}, 统一列数: {MAX_N}')

# ============================
# 工具函数
# ============================
def extract_chars(text):
    """从文本中提取字符列表（去掉空格）"""
    if pd.isna(text) or str(text).strip() == '':
        return []
    return list(str(text).replace(' ', ''))

def decode_binary_int(val, n_chars):
    """将整数编码（如 10000.0）或字符串编码（如 '0000 0010'）解码为长度n_chars的01列表
    例: 10000, n=5 → [1,0,0,0,0]
    例: '0000 0010', n=8 → [0,0,0,0,0,0,1,0]
    """
    if pd.isna(val):
        return [np.nan] * n_chars
    # 判断原始类型：如果是数字类型（int/float），按数字处理；如果是字符串，按二进制字符串处理
    if isinstance(val, (int, float)):
        # 数字类型：转换为字符串，每个数字字符代表0或1
        s = str(int(val)).zfill(n_chars)
    else:
        # 字符串类型：移除空格，直接作为二进制字符串处理
        s = str(val).replace(' ', '').replace('\t', '').zfill(n_chars)
    # 如果编码长度超过字符数，取右边n_chars位
    if len(s) > n_chars:
        s = s[-n_chars:]
    return [int(c) for c in s]

def compare_ocr_vs_answer(ocr_text, ans_text):
    """比对OCR识别结果 vs 正确答案，逐字生成 biezi_ocr 和 cuozi_ocr
    规则:
    - 相同字 → biezi_ocr=0, cuozi_ocr=0
    - 不同字 → biezi_ocr=1, cuozi_ocr=0 (别字)
    - 缺失(OCR没有对应字符) → biezi_ocr=0, cuozi_ocr=1 (错字)
    """
    ocr_chars = extract_chars(ocr_text)
    ans_chars = extract_chars(ans_text)
    n = len(ans_chars)
    biezi_ocr = []
    cuozi_ocr = []
    for i in range(n):
        if i >= len(ocr_chars):
            # OCR缺失该字符
            biezi_ocr.append(0)
            cuozi_ocr.append(1)
        elif ocr_chars[i] == ans_chars[i]:
            # 相同
            biezi_ocr.append(0)
            cuozi_ocr.append(0)
        else:
            # 不同字
            biezi_ocr.append(1)
            cuozi_ocr.append(0)
    return biezi_ocr, cuozi_ocr

# ============================
# 处理 sample_new
# ============================
print('\n处理 sample_new ...')
rows_new = []
for idx, row in df_new.iterrows():
    ans_text = row['正确答案']
    ocr_text = row['ocr识别结果']
    n_chars = get_char_count(ans_text)
    
    # 解码 ren_biezi / ren_cuozi → ground truth
    gt_biezi = decode_binary_int(row['ren_biezi'], n_chars)
    gt_cuozi = decode_binary_int(row['ren_cuozi'], n_chars)
    
    # 比对 ocr vs answer → ocr判断
    ocr_biezi, ocr_cuozi = compare_ocr_vs_answer(ocr_text, ans_text)
    
    # image: 只保留 image 列，不用 link
    image_val = row.get('image', np.nan)
    
    new_row = {
        'trace_id': row['trace_id'],
        'image': image_val,
        'ocr识别结果': ocr_text,
        '正确答案': ans_text,
    }
    
    # 填入 biezi_1..N, cuozi_1..N (ground truth), biezi_ocr_1..N, cuozi_ocr_1..N, biezi_ai_1..N, cuozi_ai_1..N
    for i in range(MAX_N):
        if i < n_chars:
            new_row[f'biezi_{i+1}'] = gt_biezi[i]
            new_row[f'cuozi_{i+1}'] = gt_cuozi[i]
            new_row[f'biezi_ocr_{i+1}'] = ocr_biezi[i]
            new_row[f'cuozi_ocr_{i+1}'] = ocr_cuozi[i]
        else:
            new_row[f'biezi_{i+1}'] = np.nan
            new_row[f'cuozi_{i+1}'] = np.nan
            new_row[f'biezi_ocr_{i+1}'] = np.nan
            new_row[f'cuozi_ocr_{i+1}'] = np.nan
        new_row[f'biezi_ai_{i+1}'] = np.nan
        new_row[f'cuozi_ai_{i+1}'] = np.nan
    
    new_row['judge'] = np.nan
    new_row['explanation'] = np.nan
    
    rows_new.append(new_row)

df_new_processed = pd.DataFrame(rows_new)
print(f'sample_new 处理后: {df_new_processed.shape}')

# ============================
# 处理 sample
# ============================
print('\n处理 sample ...')
rows_old = []
for idx, row in df_old.iterrows():
    ans_text = row['正确答案']
    ocr_text = row['ocr识别结果']
    n_chars = get_char_count(ans_text)
    
    # 比对 ocr vs answer → ocr判断
    ocr_biezi, ocr_cuozi = compare_ocr_vs_answer(ocr_text, ans_text)
    
    # image: 只保留 image 列，不用 link
    image_val = row.get('image', np.nan)
    
    new_row = {
        'trace_id': row['trace_id'],
        'image': image_val,
        'ocr识别结果': ocr_text,
        '正确答案': ans_text,
    }
    
    # ground truth: 若 sample 有 ren_biezi/ren_cuozi 则与 sample_new 同样逻辑分解，否则从 biezi_1/cuozi_1 等列读取
    if 'ren_biezi' in df_old.columns and 'ren_cuozi' in df_old.columns:
        gt_biezi = decode_binary_int(row['ren_biezi'], n_chars)
        gt_cuozi = decode_binary_int(row['ren_cuozi'], n_chars)
    else:
        gt_biezi = gt_cuozi = None
    
    for i in range(MAX_N):
        # biezi_1..N, cuozi_1..N
        if gt_biezi is not None and gt_cuozi is not None:
            if i < n_chars:
                new_row[f'biezi_{i+1}'] = gt_biezi[i]
                new_row[f'cuozi_{i+1}'] = gt_cuozi[i]
            else:
                new_row[f'biezi_{i+1}'] = np.nan
                new_row[f'cuozi_{i+1}'] = np.nan
        else:
            old_biezi_col = f'biezi_{i+1}'
            old_cuozi_col = f'cuozi_{i+1}'
            new_row[f'biezi_{i+1}'] = row[old_biezi_col] if old_biezi_col in df_old.columns else np.nan
            new_row[f'cuozi_{i+1}'] = row[old_cuozi_col] if old_cuozi_col in df_old.columns else np.nan
        
        old_biezi_ai_col = f'biezi_ai_{i+1}'
        old_cuozi_ai_col = f'cuozi_ai_{i+1}'
        if old_biezi_ai_col in df_old.columns:
            new_row[f'biezi_ai_{i+1}'] = row[old_biezi_ai_col]
        else:
            new_row[f'biezi_ai_{i+1}'] = np.nan
        
        if old_cuozi_ai_col in df_old.columns:
            new_row[f'cuozi_ai_{i+1}'] = row[old_cuozi_ai_col]
        else:
            new_row[f'cuozi_ai_{i+1}'] = np.nan
        
        # OCR比对结果
        if i < n_chars and i < len(ocr_biezi):
            new_row[f'biezi_ocr_{i+1}'] = ocr_biezi[i]
            new_row[f'cuozi_ocr_{i+1}'] = ocr_cuozi[i]
        else:
            new_row[f'biezi_ocr_{i+1}'] = np.nan
            new_row[f'cuozi_ocr_{i+1}'] = np.nan
    
    new_row['judge'] = row.get('judge', np.nan)
    new_row['explanation'] = row.get('explanation', np.nan)
    
    rows_old.append(new_row)

df_old_processed = pd.DataFrame(rows_old)
print(f'sample 处理后: {df_old_processed.shape}')

# ============================
# 合并（上下拼接）
# ============================
# 按 sample 中的变量结构排列列顺序
col_order = ['trace_id', 'image', 'ocr识别结果', '正确答案']
for i in range(1, MAX_N + 1):
    col_order.extend([f'biezi_{i}', f'biezi_ocr_{i}', f'biezi_ai_{i}',
                       f'cuozi_{i}', f'cuozi_ocr_{i}', f'cuozi_ai_{i}'])
col_order.extend(['judge', 'explanation'])

df_merged = pd.concat([df_old_processed[col_order], df_new_processed[col_order]], ignore_index=True)

print(f'\n合并后: {df_merged.shape[0]} 行, {df_merged.shape[1]} 列')
print(f'列顺序: {list(df_merged.columns)}')

# ============================
# 保存
# ============================
output_file = 'sample_merged.xlsx'
df_merged.to_excel(output_file, index=False)
print(f'\n已保存到: {output_file}')

# 验证几行数据
print('\n=== 验证: sample_new 前3行 (merged文件中的后39行) ===')
start_idx = df_old.shape[0]
for i in range(3):
    row = df_merged.iloc[start_idx + i]
    print(f'Row {start_idx+i}: trace_id={row["trace_id"]}, 答案={row["正确答案"]}, ocr={row["ocr识别结果"]}')
    chars_info = []
    for j in range(1, MAX_N + 1):
        b = row[f'biezi_{j}']
        c = row[f'cuozi_{j}']
        bo = row[f'biezi_ocr_{j}']
        co = row[f'cuozi_ocr_{j}']
        if pd.notna(b) or pd.notna(c):
            chars_info.append(f'  字{j}: biezi={b}, cuozi={c}, biezi_ocr={bo}, cuozi_ocr={co}')
    print('\n'.join(chars_info))

print('\n=== 验证: sample 前3行 ===')
for i in range(3):
    row = df_merged.iloc[i]
    print(f'Row {i}: trace_id={row["trace_id"]}, 答案={row["正确答案"]}, ocr={row["ocr识别结果"]}')
    chars_info = []
    for j in range(1, MAX_N + 1):
        b = row[f'biezi_{j}']
        c = row[f'cuozi_{j}']
        bo = row[f'biezi_ocr_{j}']
        co = row[f'cuozi_ocr_{j}']
        if pd.notna(b) or pd.notna(c):
            chars_info.append(f'  字{j}: biezi={b}, cuozi={c}, biezi_ocr={bo}, cuozi_ocr={co}')
    print('\n'.join(chars_info))

