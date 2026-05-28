"""
分析AI判断的准确率
- 别字判对几率：人工标注为别字(biezi_*=1)的，AI判断为b的比例
- 错字判对几率：人工标注为错字(cuozi_*=1)的，AI判断为c的比例
- 正确字判对几率：人工标注为正确(biezi_*=0且cuozi_*=0)的，AI判断为a的比例
"""

import pandas as pd
import numpy as np

def analyze_accuracy():
    """分析AI判断准确率"""
    print("="*80)
    print("AI判断准确率分析")
    print("="*80)
    
    # 读取graded文件
    try:
        df = pd.read_excel('sample_graded.xlsx')
        print(f"\n读取文件: sample_graded.xlsx")
        print(f"总行数: {len(df)} (不含表头)")
    except FileNotFoundError:
        print("错误: 找不到 sample_graded.xlsx 文件")
        print("请先运行 grade_homework.py 生成结果文件")
        return
    
    # 检查必需列
    required_cols = ['judge', 'biezi_1', 'cuozi_1', 'biezi_2', 'cuozi_2']
    missing_cols = [col for col in required_cols if col not in df.columns]
    if missing_cols:
        print(f"错误: 缺少必需列: {missing_cols}")
        return
    
    # 统计数据
    total_chars = 0
    correct_chars = 0  # 人工标注为正确的字
    biezi_chars = 0    # 人工标注为别字的字
    cuozi_chars = 0    # 人工标注为错字的字
    
    correct_judged_as_a = 0  # 正确字被判断为a
    biezi_judged_as_b = 0    # 别字被判断为b
    cuozi_judged_as_c = 0    # 错字被判断为c
    
    correct_judged_wrong = 0  # 正确字被误判
    biezi_judged_wrong = 0    # 别字被误判
    cuozi_judged_wrong = 0    # 错字被误判
    
    # 详细错误分析
    error_details = []
    
    # 置信度相关统计
    confidence_data = []  # 存储所有字符的置信度数据
    
    # 遍历每一行
    for idx, row in df.iterrows():
        judge_str = str(row.get('judge', ''))
        if pd.isna(judge_str) or judge_str == '' or judge_str == 'ERROR':
            continue
        
        # 判断字符数量（从judge字符串长度）
        num_chars = len(judge_str)
        if num_chars == 0:
            continue
        
        # 检查每个字符
        for i in range(1, min(num_chars + 1, 9)):  # 最多8个字
            biezi_col = f'biezi_{i}'
            cuozi_col = f'cuozi_{i}'
            confidence_col = f'confidence{i}'
            
            if biezi_col not in df.columns or cuozi_col not in df.columns:
                continue
            
            biezi_val = row.get(biezi_col)
            cuozi_val = row.get(cuozi_col)
            
            # 跳过没有人工标注的行
            if pd.isna(biezi_val) and pd.isna(cuozi_val):
                continue
            
            biezi_val = 0 if pd.isna(biezi_val) else int(biezi_val)
            cuozi_val = 0 if pd.isna(cuozi_val) else int(cuozi_val)
            
            # 获取AI判断
            if i <= len(judge_str):
                ai_judgment = judge_str[i-1]
            else:
                continue
            
            # 获取置信度
            confidence_val = row.get(confidence_col)
            if pd.isna(confidence_val):
                confidence_val = None
            else:
                try:
                    confidence_val = float(confidence_val)
                    if confidence_val < 0 or confidence_val > 100:
                        confidence_val = None
                except (ValueError, TypeError):
                    confidence_val = None
            
            total_chars += 1
            
            # 判断人工标注类型
            is_correct = False
            if biezi_val == 1:
                # 人工标注为别字
                biezi_chars += 1
                human_label = '别字'
                if ai_judgment == 'b':
                    biezi_judged_as_b += 1
                    is_correct = True
                else:
                    biezi_judged_wrong += 1
                    error_details.append({
                        'row': idx + 2,  # Excel行号（+1 for header, +1 for 0-index）
                        'char_pos': i,
                        'human': '别字',
                        'ai': ai_judgment,
                        'expected': 'b',
                        'confidence': confidence_val
                    })
            elif cuozi_val == 1:
                # 人工标注为错字
                cuozi_chars += 1
                human_label = '错字'
                if ai_judgment == 'c':
                    cuozi_judged_as_c += 1
                    is_correct = True
                else:
                    cuozi_judged_wrong += 1
                    error_details.append({
                        'row': idx + 2,
                        'char_pos': i,
                        'human': '错字',
                        'ai': ai_judgment,
                        'expected': 'c',
                        'confidence': confidence_val
                    })
            else:
                # 人工标注为正确（biezi=0且cuozi=0）
                correct_chars += 1
                human_label = '正确'
                if ai_judgment == 'a':
                    correct_judged_as_a += 1
                    is_correct = True
                else:
                    correct_judged_wrong += 1
                    error_details.append({
                        'row': idx + 2,
                        'char_pos': i,
                        'human': '正确',
                        'ai': ai_judgment,
                        'expected': 'a',
                        'confidence': confidence_val
                    })
            
            # 记录置信度数据
            confidence_data.append({
                'human_label': human_label,
                'ai_judgment': ai_judgment,
                'is_correct': is_correct,
                'confidence': confidence_val
            })
    
    # 计算准确率
    print("\n" + "="*80)
    print("统计结果")
    print("="*80)
    print(f"总字符数: {total_chars}")
    print(f"  - 人工标注为正确: {correct_chars}")
    print(f"  - 人工标注为别字: {biezi_chars}")
    print(f"  - 人工标注为错字: {cuozi_chars}")
    
    print("\n" + "="*80)
    print("准确率分析")
    print("="*80)
    
    # 正确字判对几率
    if correct_chars > 0:
        correct_accuracy = correct_judged_as_a / correct_chars * 100
        print(f"正确字判对几率: {correct_judged_as_a}/{correct_chars} = {correct_accuracy:.2f}%")
    else:
        print("正确字判对几率: 无数据")
        correct_accuracy = 0
    
    # 别字判对几率
    if biezi_chars > 0:
        biezi_accuracy = biezi_judged_as_b / biezi_chars * 100
        print(f"别字判对几率: {biezi_judged_as_b}/{biezi_chars} = {biezi_accuracy:.2f}%")
    else:
        print("别字判对几率: 无数据")
        biezi_accuracy = 0
    
    # 错字判对几率
    if cuozi_chars > 0:
        cuozi_accuracy = cuozi_judged_as_c / cuozi_chars * 100
        print(f"错字判对几率: {cuozi_judged_as_c}/{cuozi_chars} = {cuozi_accuracy:.2f}%")
    else:
        print("错字判对几率: 无数据")
        cuozi_accuracy = 0
    
    # 总体准确率
    if total_chars > 0:
        total_correct = correct_judged_as_a + biezi_judged_as_b + cuozi_judged_as_c
        total_accuracy = total_correct / total_chars * 100
        print(f"\n总体准确率: {total_correct}/{total_chars} = {total_accuracy:.2f}%")
    
    # 错误分析
    print("\n" + "="*80)
    print("错误分析")
    print("="*80)
    print(f"正确字被误判: {correct_judged_wrong} 次")
    print(f"别字被误判: {biezi_judged_wrong} 次")
    print(f"错字被误判: {cuozi_judged_wrong} 次")
    
    if error_details:
        print(f"\n前20个错误示例:")
        for i, err in enumerate(error_details[:20], 1):
            print(f"  {i}. 行{err['row']} 第{err['char_pos']}字: 人工={err['human']}, AI={err['ai']}, 期望={err['expected']}")
    
    # 混淆矩阵
    print("\n" + "="*80)
    print("混淆矩阵（AI判断 vs 人工标注）")
    print("="*80)
    
    # 统计各种组合
    confusion = {
        ('正确', 'a'): 0,
        ('正确', 'b'): 0,
        ('正确', 'c'): 0,
        ('别字', 'a'): 0,
        ('别字', 'b'): 0,
        ('别字', 'c'): 0,
        ('错字', 'a'): 0,
        ('错字', 'b'): 0,
        ('错字', 'c'): 0,
    }
    
    for idx, row in df.iterrows():
        judge_str = str(row.get('judge', ''))
        if pd.isna(judge_str) or judge_str == '' or judge_str == 'ERROR':
            continue
        
        num_chars = len(judge_str)
        for i in range(1, min(num_chars + 1, 9)):  # 最多8个字
            biezi_col = f'biezi_{i}'
            cuozi_col = f'cuozi_{i}'
            
            if biezi_col not in df.columns or cuozi_col not in df.columns:
                continue
            
            biezi_val = row.get(biezi_col)
            cuozi_val = row.get(cuozi_col)
            
            if pd.isna(biezi_val) and pd.isna(cuozi_val):
                continue
            
            biezi_val = 0 if pd.isna(biezi_val) else int(biezi_val)
            cuozi_val = 0 if pd.isna(cuozi_val) else int(cuozi_val)
            
            if i <= len(judge_str):
                ai_judgment = judge_str[i-1]
            else:
                continue
            
            # 确定人工标注类型
            if biezi_val == 1:
                human_label = '别字'
            elif cuozi_val == 1:
                human_label = '错字'
            else:
                human_label = '正确'
            
            key = (human_label, ai_judgment)
            if key in confusion:
                confusion[key] += 1
    
    # 打印混淆矩阵
    print("\n            AI判断")
    print("人工标注    a      b      c")
    print("-" * 30)
    for human in ['正确', '别字', '错字']:
        row_str = f"{human:8s}  "
        for ai in ['a', 'b', 'c']:
            count = confusion.get((human, ai), 0)
            row_str += f"{count:6d}  "
        print(row_str)
    
    # 置信度分析
    print("\n" + "="*80)
    print("置信度分析")
    print("="*80)
    
    # 转换为DataFrame便于分析
    conf_df = pd.DataFrame(confidence_data)
    
    # 过滤掉没有置信度的数据
    conf_df_with_conf = conf_df[conf_df['confidence'].notna()].copy()
    
    if len(conf_df_with_conf) > 0:
        print(f"\n有置信度的字符数: {len(conf_df_with_conf)}/{len(conf_df)}")
        
        # 1. 整体置信度统计
        print("\n整体置信度统计:")
        print(f"  平均置信度: {conf_df_with_conf['confidence'].mean():.2f}")
        print(f"  中位数置信度: {conf_df_with_conf['confidence'].median():.2f}")
        print(f"  最低置信度: {conf_df_with_conf['confidence'].min():.2f}")
        print(f"  最高置信度: {conf_df_with_conf['confidence'].max():.2f}")
        print(f"  标准差: {conf_df_with_conf['confidence'].std():.2f}")
        
        # 2. 正确判断 vs 错误判断的置信度对比
        correct_conf = conf_df_with_conf[conf_df_with_conf['is_correct'] == True]['confidence']
        wrong_conf = conf_df_with_conf[conf_df_with_conf['is_correct'] == False]['confidence']
        
        print("\n正确判断 vs 错误判断的置信度对比:")
        if len(correct_conf) > 0:
            print(f"  正确判断 - 平均: {correct_conf.mean():.2f}, 中位数: {correct_conf.median():.2f}, 数量: {len(correct_conf)}")
        if len(wrong_conf) > 0:
            print(f"  错误判断 - 平均: {wrong_conf.mean():.2f}, 中位数: {wrong_conf.median():.2f}, 数量: {len(wrong_conf)}")
        
        # 3. 不同人工标注类型的置信度分布
        print("\n不同人工标注类型的置信度分布:")
        for label in ['正确', '别字', '错字']:
            label_conf = conf_df_with_conf[conf_df_with_conf['human_label'] == label]['confidence']
            if len(label_conf) > 0:
                print(f"  {label}: 平均={label_conf.mean():.2f}, 中位数={label_conf.median():.2f}, 数量={len(label_conf)}")
        
        # 4. 不同置信度区间的准确率
        print("\n不同置信度区间的准确率:")
        confidence_ranges = [
            (0, 50, "0-50"),
            (50, 70, "50-70"),
            (70, 85, "70-85"),
            (85, 95, "85-95"),
            (95, 100, "95-100")
        ]
        
        for low, high, label in confidence_ranges:
            range_data = conf_df_with_conf[
                (conf_df_with_conf['confidence'] >= low) & 
                (conf_df_with_conf['confidence'] < high)
            ]
            if len(range_data) > 0:
                accuracy = range_data['is_correct'].sum() / len(range_data) * 100
                print(f"  {label}: {range_data['is_correct'].sum()}/{len(range_data)} = {accuracy:.2f}%")
        
        # 5. AI判断为a/b/c时的置信度分布
        print("\nAI判断为a/b/c时的置信度分布:")
        for judgment in ['a', 'b', 'c']:
            judgment_conf = conf_df_with_conf[conf_df_with_conf['ai_judgment'] == judgment]['confidence']
            if len(judgment_conf) > 0:
                print(f"  判断为{judgment}: 平均={judgment_conf.mean():.2f}, 中位数={judgment_conf.median():.2f}, 数量={len(judgment_conf)}")
        
        # 6. 错字误判的置信度分析（重点关注）
        print("\n错字误判的置信度分析:")
        cuozi_wrong = conf_df_with_conf[
            (conf_df_with_conf['human_label'] == '错字') & 
            (conf_df_with_conf['is_correct'] == False)
        ]
        if len(cuozi_wrong) > 0:
            print(f"  错字误判数量: {len(cuozi_wrong)}")
            print(f"  平均置信度: {cuozi_wrong['confidence'].mean():.2f}")
            print(f"  中位数置信度: {cuozi_wrong['confidence'].median():.2f}")
            print(f"  误判为a的数量: {len(cuozi_wrong[cuozi_wrong['ai_judgment'] == 'a'])}")
            print(f"  误判为b的数量: {len(cuozi_wrong[cuozi_wrong['ai_judgment'] == 'b'])}")
            print(f"  误判为c的数量: {len(cuozi_wrong[cuozi_wrong['ai_judgment'] == 'c'])}")
        else:
            print("  无错字误判数据")
    else:
        print("\n警告: 没有找到置信度数据")
    
    print("\n" + "="*80)
    print("分析完成")
    print("="*80)
    
    # 保存详细报告到文件
    report_file = 'accuracy_report.txt'
    with open(report_file, 'w', encoding='utf-8') as f:
        f.write("="*80 + "\n")
        f.write("AI判断准确率分析报告\n")
        f.write("="*80 + "\n\n")
        
        f.write("统计结果\n")
        f.write("="*80 + "\n")
        f.write(f"总字符数: {total_chars}\n")
        f.write(f"  - 人工标注为正确: {correct_chars}\n")
        f.write(f"  - 人工标注为别字: {biezi_chars}\n")
        f.write(f"  - 人工标注为错字: {cuozi_chars}\n\n")
        
        f.write("准确率分析\n")
        f.write("="*80 + "\n")
        if correct_chars > 0:
            f.write(f"正确字判对几率: {correct_judged_as_a}/{correct_chars} = {correct_accuracy:.2f}%\n")
        if biezi_chars > 0:
            f.write(f"别字判对几率: {biezi_judged_as_b}/{biezi_chars} = {biezi_accuracy:.2f}%\n")
        if cuozi_chars > 0:
            f.write(f"错字判对几率: {cuozi_judged_as_c}/{cuozi_chars} = {cuozi_accuracy:.2f}%\n")
        if total_chars > 0:
            f.write(f"\n总体准确率: {total_correct}/{total_chars} = {total_accuracy:.2f}%\n")
        
        f.write("\n混淆矩阵（AI判断 vs 人工标注）\n")
        f.write("="*80 + "\n")
        f.write("\n            AI判断\n")
        f.write("人工标注    a      b      c\n")
        f.write("-" * 30 + "\n")
        for human in ['正确', '别字', '错字']:
            row_str = f"{human:8s}  "
            for ai in ['a', 'b', 'c']:
                count = confusion.get((human, ai), 0)
                row_str += f"{count:6d}  "
            f.write(row_str + "\n")
        
        if error_details:
            f.write(f"\n错误详情（共{len(error_details)}个）\n")
            f.write("="*80 + "\n")
            for i, err in enumerate(error_details, 1):
                conf_str = f", 置信度={err.get('confidence', 'N/A')}" if err.get('confidence') is not None else ", 置信度=N/A"
                f.write(f"{i}. 行{err['row']} 第{err['char_pos']}字: 人工={err['human']}, AI={err['ai']}, 期望={err['expected']}{conf_str}\n")
        
        # 写入置信度分析
        if len(conf_df_with_conf) > 0:
            f.write("\n" + "="*80 + "\n")
            f.write("置信度分析\n")
            f.write("="*80 + "\n")
            f.write(f"\n有置信度的字符数: {len(conf_df_with_conf)}/{len(conf_df)}\n")
            f.write(f"\n整体置信度统计:\n")
            f.write(f"  平均置信度: {conf_df_with_conf['confidence'].mean():.2f}\n")
            f.write(f"  中位数置信度: {conf_df_with_conf['confidence'].median():.2f}\n")
            f.write(f"  最低置信度: {conf_df_with_conf['confidence'].min():.2f}\n")
            f.write(f"  最高置信度: {conf_df_with_conf['confidence'].max():.2f}\n")
            f.write(f"  标准差: {conf_df_with_conf['confidence'].std():.2f}\n")
            
            correct_conf = conf_df_with_conf[conf_df_with_conf['is_correct'] == True]['confidence']
            wrong_conf = conf_df_with_conf[conf_df_with_conf['is_correct'] == False]['confidence']
            
            f.write(f"\n正确判断 vs 错误判断的置信度对比:\n")
            if len(correct_conf) > 0:
                f.write(f"  正确判断 - 平均: {correct_conf.mean():.2f}, 中位数: {correct_conf.median():.2f}, 数量: {len(correct_conf)}\n")
            if len(wrong_conf) > 0:
                f.write(f"  错误判断 - 平均: {wrong_conf.mean():.2f}, 中位数: {wrong_conf.median():.2f}, 数量: {len(wrong_conf)}\n")
            
            f.write(f"\n不同置信度区间的准确率:\n")
            for low, high, label in confidence_ranges:
                range_data = conf_df_with_conf[
                    (conf_df_with_conf['confidence'] >= low) & 
                    (conf_df_with_conf['confidence'] < high)
                ]
                if len(range_data) > 0:
                    accuracy = range_data['is_correct'].sum() / len(range_data) * 100
                    f.write(f"  {label}: {range_data['is_correct'].sum()}/{len(range_data)} = {accuracy:.2f}%\n")
    
    print(f"\n详细报告已保存到: {report_file}")

if __name__ == "__main__":
    analyze_accuracy()

