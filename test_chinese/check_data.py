import pandas as pd
import numpy as np

df = pd.read_excel('sample_graded.xlsx')

print("="*80)
print("查看有 biezi_ai 或 cuozi_ai 数据的行")
print("="*80)

# 找到有 AI 数据的行
mask = False
for i in range(1, 5):
    biezi_ai_col = f'biezi_ai_{i}'
    cuozi_ai_col = f'cuozi_ai_{i}'
    if biezi_ai_col in df.columns:
        mask = mask | (df[biezi_ai_col].notna() & (df[biezi_ai_col] != 0))
    if cuozi_ai_col in df.columns:
        mask = mask | (df[cuozi_ai_col].notna() & (df[cuozi_ai_col] != 0))

filtered = df[mask]
print(f'\n找到 {len(filtered)} 行有AI数据\n')

# 查看前10行
print("前10行详细数据:")
print("-"*80)
for idx in filtered.index[:10]:
    row = filtered.loc[idx]
    print(f'\n行 {idx+2} (Excel行号):')
    print(f'  judge: {row.get("judge", "N/A")}')
    
    for i in range(1, 5):
        biezi_col = f'biezi_{i}'
        biezi_ai_col = f'biezi_ai_{i}'
        cuozi_col = f'cuozi_{i}'
        cuozi_ai_col = f'cuozi_ai_{i}'
        
        biezi = row.get(biezi_col, np.nan)
        biezi_ai = row.get(biezi_ai_col, np.nan)
        cuozi = row.get(cuozi_col, np.nan)
        cuozi_ai = row.get(cuozi_ai_col, np.nan)
        
        # 只显示有数据的字符
        if pd.notna(biezi) or pd.notna(biezi_ai) or pd.notna(cuozi) or pd.notna(cuozi_ai):
            print(f'  字{i}: biezi={biezi}, biezi_ai={biezi_ai}, cuozi={cuozi}, cuozi_ai={cuozi_ai}')

print("\n" + "="*80)
print("统计信息")
print("="*80)
print(f"总行数: {len(df)}")
print(f"有AI数据的行数: {len(filtered)}")
print(f"有judge数据的行数: {df['judge'].notna().sum()}")

print("\n" + "="*80)
print("检查 biezi_ai 和 cuozi_ai 的组合情况")
print("="*80)
for i in range(1, 5):
    biezi_ai_col = f'biezi_ai_{i}'
    cuozi_ai_col = f'cuozi_ai_{i}'
    
    if biezi_ai_col in df.columns and cuozi_ai_col in df.columns:
        print(f"\n字{i}:")
        both_one = ((df[biezi_ai_col] == 1) & (df[cuozi_ai_col] == 1)).sum()
        both_zero = ((df[biezi_ai_col] == 0) & (df[cuozi_ai_col] == 0)).sum()
        biezi_only = ((df[biezi_ai_col] == 1) & (df[cuozi_ai_col] == 0)).sum()
        cuozi_only = ((df[biezi_ai_col] == 0) & (df[cuozi_ai_col] == 1)).sum()
        
        print(f"  biezi_ai=1 且 cuozi_ai=1 (异常): {both_one}")
        print(f"  biezi_ai=0 且 cuozi_ai=0 (正确a): {both_zero}")
        print(f"  biezi_ai=1 且 cuozi_ai=0 (别字b): {biezi_only}")
        print(f"  biezi_ai=0 且 cuozi_ai=1 (错字c): {cuozi_only}")
        
        # 检查异常情况
        if both_one > 0:
            print(f"  警告: 发现 {both_one} 行异常数据（biezi_ai=1 且 cuozi_ai=1）")
            abnormal = df[(df[biezi_ai_col] == 1) & (df[cuozi_ai_col] == 1)]
            for idx in abnormal.index[:5]:
                print(f"    行 {idx+2}: biezi_ai={abnormal.loc[idx, biezi_ai_col]}, cuozi_ai={abnormal.loc[idx, cuozi_ai_col]}")

print("\n" + "="*80)
print("检查字符数量推断")
print("="*80)
# 检查每行的字符数量（通过人工标注列推断）
for idx in range(min(20, len(df))):
    row = df.iloc[idx]
    num_chars = 0
    for i in range(1, 5):
        biezi_col = f'biezi_{i}'
        cuozi_col = f'cuozi_{i}'
        if biezi_col in df.columns and cuozi_col in df.columns:
            biezi = row.get(biezi_col)
            cuozi = row.get(cuozi_col)
            if pd.notna(biezi) or pd.notna(cuozi):
                num_chars = i
    if num_chars > 0:
        print(f"行 {idx+2}: 推断字符数={num_chars}")
        for i in range(1, num_chars + 1):
            biezi = row.get(f'biezi_{i}', 'N/A')
            cuozi = row.get(f'cuozi_{i}', 'N/A')
            biezi_ai = row.get(f'biezi_ai_{i}', 'N/A')
            cuozi_ai = row.get(f'cuozi_ai_{i}', 'N/A')
            print(f"  字{i}: biezi={biezi}, cuozi={cuozi}, biezi_ai={biezi_ai}, cuozi_ai={cuozi_ai}")

