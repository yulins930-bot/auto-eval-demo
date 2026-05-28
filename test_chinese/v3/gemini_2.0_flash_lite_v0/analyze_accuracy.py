"""
分析 Gemini 3.1 Flash Lite（预览）批改结果的准确率
- 别字判对几率：人工标注为别字(biezi_*=1)的，AI判断为b的比例
- 错字判对几率：人工标注为错字(cuozi_*=1)的，AI判断为c的比例
- 正确字判对几率：人工标注为正确(biezi_*=0且cuozi_*=0)的，AI判断为a的比例
"""

import pandas as pd
import numpy as np
import sys

# 置信度区间（与控制台输出、accuracy_report.txt 共用）
CONFIDENCE_RANGES = [
    (0, 50, "0-50"),
    (50, 70, "50-70"),
    (70, 85, "70-85"),
    (85, 95, "85-95"),
    (95, 100, "95-100"),
]


def analyze_accuracy():
    """分析AI判断准确率"""
    print("="*80)
    print("AI判断准确率分析（Gemini 3.1 Flash Lite 批改输出）")
    print("="*80)
    
    # 读取graded文件
    try:
        df = pd.read_excel('sample_graded.xlsx')
        print(f"\n读取文件: sample_graded.xlsx")
        print(f"总行数: {len(df)} (不含表头)")
    except FileNotFoundError:
        print("错误: 找不到 sample_graded.xlsx 文件")
        print("请先运行 grade_homework_gemini31_flash_lite.py 生成结果文件")
        return []
    
    # 检查必需列
    required_cols = ['judge', 'biezi_1', 'cuozi_1', 'biezi_2', 'cuozi_2']
    missing_cols = [col for col in required_cols if col not in df.columns]
    if missing_cols:
        print(f"错误: 缺少必需列: {missing_cols}")
        return []
    
    # 检查OCR相关列是否存在
    has_ocr_columns = any(f'biezi_ocr_{i}' in df.columns or f'cuozi_ocr_{i}' in df.columns for i in range(1, 9))
    has_ocr_result = 'ocr识别结果' in df.columns or 'ocrʶ' in df.columns
    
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
    
    # OCR判别能力统计
    ocr_total_chars = 0
    # OCR正确识别的数量（与AI判断逻辑一致：人工标注为X，OCR判断为X的数量）
    ocr_correct_judged_as_biezi = 0  # 人工标注为别字，OCR判断为别字的数量
    ocr_correct_judged_as_cuozi = 0  # 人工标注为错字，OCR判断为错字的数量
    ocr_correct_judged_as_correct = 0  # 人工标注为正确，OCR判断为正确的数量
    # OCR判断的数量（用于显示OCR的判断分布）
    ocr_biezi_chars = 0  # OCR判断为别字的字符数
    ocr_cuozi_chars = 0  # OCR判断为错字的字符数
    ocr_correct_chars = 0  # OCR判断为正确的字符数
    # 人工标注的数量（在OCR统计范围内，用于计算准确率）
    ocr_human_correct_chars = 0  # 人工标注为正确的字符数（有OCR数据的）
    ocr_human_biezi_chars = 0  # 人工标注为别字的字符数（有OCR数据的）
    ocr_human_cuozi_chars = 0  # 人工标注为错字的字符数（有OCR数据的）
    ocr_accuracy_data = []  # OCR准确率数据
    ocr_cuozi_correct_cases = []  # OCR错字判对的案例
    ocr_cuozi_correct_rows = set()  # 已记录的OCR错字判对行号（用于去重，同一行只算一次）
    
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
            biezi_ocr_col = f'biezi_ocr_{i}'
            cuozi_ocr_col = f'cuozi_ocr_{i}'
            
            if biezi_col not in df.columns or cuozi_col not in df.columns:
                continue
            
            biezi_val = row.get(biezi_col)
            cuozi_val = row.get(cuozi_col)
            
            # 跳过没有人工标注的行
            if pd.isna(biezi_val) and pd.isna(cuozi_val):
                continue
            
            biezi_val = 0 if pd.isna(biezi_val) else int(biezi_val)
            cuozi_val = 0 if pd.isna(cuozi_val) else int(cuozi_val)
            
            # 获取OCR判断（如果存在）
            ocr_biezi_val = None
            ocr_cuozi_val = None
            # 检查是否有OCR列存在（使用全局变量，不在循环内重新定义）
            if biezi_ocr_col in df.columns or cuozi_ocr_col in df.columns:
                if biezi_ocr_col in df.columns:
                    ocr_biezi_val_raw = row.get(biezi_ocr_col)
                    ocr_biezi_val = 0 if pd.isna(ocr_biezi_val_raw) else int(ocr_biezi_val_raw)
                else:
                    ocr_biezi_val = 0
                if cuozi_ocr_col in df.columns:
                    ocr_cuozi_val_raw = row.get(cuozi_ocr_col)
                    ocr_cuozi_val = 0 if pd.isna(ocr_cuozi_val_raw) else int(ocr_cuozi_val_raw)
                else:
                    ocr_cuozi_val = 0
            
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
            
            # OCR判别能力统计（如果有OCR列或OCR识别结果列）
            # 检查当前字符位置是否有OCR列，或者有OCR识别结果列
            has_ocr_columns = biezi_ocr_col in df.columns or cuozi_ocr_col in df.columns
            has_ocr_result_col = 'ocr识别结果' in df.columns
            
            # 如果存在OCR列或OCR识别结果列，进行OCR分析
            if has_ocr_columns or has_ocr_result_col:
                # 获取OCR识别结果（如果存在）
                ocr_result_str = None
                correct_answer_str = None
                if has_ocr_result_col:
                    ocr_result_raw = row.get('ocr识别结果')
                    correct_answer_raw = row.get('正确答案')
                    if pd.notna(correct_answer_raw):
                        correct_answer_str = str(correct_answer_raw)
                        # 清理数据：去掉空格和其他空白字符
                        if correct_answer_str == 'nan':
                            correct_answer_str = None
                        else:
                            # 去掉所有空格和空白字符
                            correct_answer_str = ''.join(correct_answer_str.split())
                        
                        # 处理OCR识别结果：可能为空或NaN
                        if pd.isna(ocr_result_raw) or str(ocr_result_raw) == 'nan':
                            ocr_result_str = ''  # OCR识别为空
                        else:
                            ocr_result_str = str(ocr_result_raw)
                            # 去掉所有空格和空白字符
                            ocr_result_str = ''.join(ocr_result_str.split())
                    else:
                        correct_answer_str = None
                        ocr_result_str = None
                
                # 判断OCR是否识别出错字（基于OCR识别结果和正确答案的对比）
                ocr_detected_cuozi = False
                ocr_detected_biezi = False
                
                # 方法1: 检查OCR列标记（cuozi_ocr_* 或 biezi_ocr_*）
                if ocr_cuozi_val == 1:
                    ocr_detected_cuozi = True
                elif ocr_biezi_val == 1:
                    ocr_detected_biezi = True
                
                # 方法2: 基于OCR识别结果和正确答案的字符位置对比
                # 逻辑：
                # - 如果OCR识别结果中该位置缺失，则OCR判断为错字
                # - 如果OCR识别出的字符和正确答案的字符不同但都是有效汉字，则OCR判断为别字
                # 例如1：正确答案"大山"（2个字），OCR识别为"山"（1个字），则第1个位置缺失，OCR判断为错字
                # 例如2：正确答案"两"，OCR识别为"石"，字符不同但都是有效汉字，OCR判断为别字
                # 例如3：正确答案"子"（1个字），OCR识别为"夹子"（2个字），第1个位置"夹"是额外的字符，OCR判断为错字
                # 处理OCR识别结果：ocr_result_str可能为空字符串（OCR识别为空）
                if correct_answer_str:
                    # 情况1: OCR识别结果为空（ocr_result_str为空字符串）
                    # 错字：OCR没识别出来，没有输出任何字符
                    # 例如：正确答案"炫"，OCR识别为空，OCR判断为错字
                    if not ocr_result_str or len(ocr_result_str) == 0:
                        if i <= len(correct_answer_str):
                            ocr_detected_cuozi = True
                    # 情况2: 当前字符位置i在正确答案范围内
                    elif i <= len(correct_answer_str):
                        # 检查OCR识别结果中该位置是否存在
                        if i > len(ocr_result_str):
                            # OCR识别结果中该位置缺失（OCR识别结果长度 < 正确答案长度）
                            # 错字：OCR没识别出来，没有输出任何字符
                            # 例如：正确答案"什 么"，OCR识别为"么"，第1个位置缺失，OCR判断为错字
                            # 例如：正确答案"大山"，OCR识别为"山"，第1个位置缺失，OCR判断为错字
                            ocr_detected_cuozi = True
                        else:
                            # 两个字符串都有该位置，比较字符
                            if ocr_result_str[i-1] != correct_answer_str[i-1]:
                                # 如果OCR识别结果比正确答案长，且当前字符位置在OCR识别结果的前面部分
                                # 说明OCR识别出了额外的字符，这些字符是错字
                                # 例如：正确答案"子"（1个字），OCR识别为"夹子"（2个字），第1个位置"夹"是错字
                                if len(ocr_result_str) > len(correct_answer_str):
                                    ocr_detected_cuozi = True
                                elif len(ocr_result_str) < len(correct_answer_str):
                                    # 如果OCR识别结果比正确答案短，且当前字符位置在OCR识别结果中
                                    # 但字符不同，说明OCR识别出了错误的字符
                                    # 由于OCR识别结果不完整，优先判断为错字（位置缺失）
                                    # 例如：正确答案"什 么"，OCR识别为"么"，第1个位置应该是"什"但OCR识别为"么"，这是错字
                                    ocr_detected_cuozi = True
                                else:
                                    # 长度相同但字符不同，OCR识别出了另一个字，判断为别字
                                    # 别字：OCR识别出了字符，但字符不对
                                    # 例如：正确答案"两"，OCR识别为"石"，字符不同但都是有效汉字，OCR判断为别字
                                    ocr_detected_biezi = True
                    # 情况3: OCR识别结果比正确答案长，且当前字符位置在OCR识别结果中但不在正确答案中
                    # 说明OCR识别出了额外的字符，这些字符是错字
                    elif i <= len(ocr_result_str) and i > len(correct_answer_str):
                        # OCR识别结果比正确答案长，多出的部分都是错字
                        # 例如：正确答案"子"（1个字），OCR识别为"夹子"（2个字），第1个位置"夹"是错字
                        ocr_detected_cuozi = True
                
                # 统计人工标注类型（用于计算准确率的分母，与AI判断逻辑一致）
                if biezi_val == 1:
                    ocr_human_biezi_chars += 1
                elif cuozi_val == 1:
                    ocr_human_cuozi_chars += 1
                else:
                    ocr_human_correct_chars += 1
                
                # 判断OCR标注类型（基于检测结果）
                if ocr_detected_cuozi:
                    ocr_cuozi_chars += 1
                    ocr_label = '错字'
                    # 检查OCR判断是否正确（人工标注为错字，OCR判断为错字）
                    if cuozi_val == 1:
                        # 同一行的多个错字位置只算一次判对
                        row_num = idx + 2
                        if row_num not in ocr_cuozi_correct_rows:
                            ocr_correct_judged_as_cuozi += 1
                            ocr_cuozi_correct_rows.add(row_num)
                        ocr_is_correct = True
                        # 记录OCR错字判对的案例（每个位置都记录，但统计时只算一次）
                        trace_id = row.get('trace_id', '')
                        correct_answer_str_for_case = None
                        ocr_result_str_for_case = None
                        if has_ocr_result_col:
                            correct_answer_raw = row.get('正确答案')
                            ocr_result_raw = row.get('ocr识别结果')
                            if pd.notna(correct_answer_raw):
                                correct_answer_str_for_case = str(correct_answer_raw)
                            # OCR识别结果可能为空或NaN
                            if pd.notna(ocr_result_raw) and str(ocr_result_raw) != 'nan':
                                ocr_result_str_for_case = str(ocr_result_raw)
                            else:
                                ocr_result_str_for_case = ''  # OCR识别为空
                        ocr_cuozi_correct_cases.append({
                            'row': row_num,
                            'trace_id': trace_id,
                            'char_pos': i,
                            'correct_answer': correct_answer_str_for_case,
                            'ocr_result': ocr_result_str_for_case,
                            'correct_char': correct_answer_str[i-1] if correct_answer_str and i <= len(correct_answer_str) else None,
                            'ocr_char': ocr_result_str[i-1] if ocr_result_str and i <= len(ocr_result_str) else None
                        })
                    else:
                        ocr_is_correct = False
                elif ocr_detected_biezi:
                    ocr_biezi_chars += 1
                    ocr_label = '别字'
                    # 检查OCR判断是否正确（人工标注为别字，OCR判断为别字）
                    if biezi_val == 1:
                        ocr_correct_judged_as_biezi += 1
                        ocr_is_correct = True
                    else:
                        ocr_is_correct = False
                else:
                    ocr_correct_chars += 1
                    ocr_label = '正确'
                    # 检查OCR判断是否正确（人工标注为正确，OCR判断为正确）
                    if biezi_val == 0 and cuozi_val == 0:
                        ocr_correct_judged_as_correct += 1
                        ocr_is_correct = True
                    else:
                        ocr_is_correct = False
                
                ocr_total_chars += 1
                ocr_accuracy_data.append({
                    'human_label': human_label,
                    'ocr_label': ocr_label,
                    'is_correct': ocr_is_correct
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
        
        # 4. 不同置信度区间的准确率（混合三类人工标注的「整体判对」比例）
        print("\n不同置信度区间的准确率（混合：正确/别字/错字统一计入 is_correct）:")
        for low, high, label in CONFIDENCE_RANGES:
            range_data = conf_df_with_conf[
                (conf_df_with_conf['confidence'] >= low) & 
                (conf_df_with_conf['confidence'] < high)
            ]
            if len(range_data) > 0:
                accuracy = range_data['is_correct'].sum() / len(range_data) * 100
                print(f"  {label}: {range_data['is_correct'].sum()}/{len(range_data)} = {accuracy:.2f}%")
        
        # 4b. 各区间内按人工标注拆开：可直观看到「95-100」里错字/别字是否仍大量判错
        print("\n各置信度区间内按人工标注类型的判对率（分母=该类型在该区间内的字数）:")
        for low, high, label in CONFIDENCE_RANGES:
            range_data = conf_df_with_conf[
                (conf_df_with_conf['confidence'] >= low) & 
                (conf_df_with_conf['confidence'] < high)
            ]
            if len(range_data) == 0:
                continue
            parts = []
            for hl in ['正确', '别字', '错字']:
                sub = range_data[range_data['human_label'] == hl]
                if len(sub) == 0:
                    parts.append(f"{hl} 0字")
                else:
                    ok = int(sub['is_correct'].sum())
                    acc = ok / len(sub) * 100
                    parts.append(f"{hl} {ok}/{len(sub)}={acc:.1f}%")
            print(f"  {label}: " + " | ".join(parts))
        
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
        
        # 7. 别字误判的置信度分析（与错字对照）
        print("\n别字误判的置信度分析:")
        biezi_wrong = conf_df_with_conf[
            (conf_df_with_conf['human_label'] == '别字') & 
            (conf_df_with_conf['is_correct'] == False)
        ]
        if len(biezi_wrong) > 0:
            print(f"  别字误判数量: {len(biezi_wrong)}")
            print(f"  平均置信度: {biezi_wrong['confidence'].mean():.2f}")
            print(f"  中位数置信度: {biezi_wrong['confidence'].median():.2f}")
            print(f"  误判为a的数量: {len(biezi_wrong[biezi_wrong['ai_judgment'] == 'a'])}")
            print(f"  误判为b的数量: {len(biezi_wrong[biezi_wrong['ai_judgment'] == 'b'])}")
            print(f"  误判为c的数量: {len(biezi_wrong[biezi_wrong['ai_judgment'] == 'c'])}")
        else:
            print("  无别字误判数据")
    else:
        print("\n警告: 没有找到置信度数据")
    
    # OCR判别能力分析
    if has_ocr_columns and ocr_total_chars > 0:
        print("\n" + "="*80)
        print("OCR判别能力分析")
        print("="*80)
        print(f"\nOCR判断的字符数: {ocr_total_chars}")
        print(f"  - OCR判断为正确: {ocr_correct_chars}")
        print(f"  - OCR判断为别字: {ocr_biezi_chars}")
        print(f"  - OCR判断为错字: {ocr_cuozi_chars}")
        
        print("\nOCR判断准确率（与AI判断逻辑一致，分母为人工标注数量）:")
        if ocr_human_correct_chars > 0:
            ocr_correct_accuracy = ocr_correct_judged_as_correct / ocr_human_correct_chars * 100
            print(f"  正确字判对几率: {ocr_correct_judged_as_correct}/{ocr_human_correct_chars} = {ocr_correct_accuracy:.2f}%")
        else:
            ocr_correct_accuracy = 0
            print("  正确字判对几率: 无数据")
        
        if ocr_human_biezi_chars > 0:
            ocr_biezi_accuracy = ocr_correct_judged_as_biezi / ocr_human_biezi_chars * 100
            print(f"  别字判对几率: {ocr_correct_judged_as_biezi}/{ocr_human_biezi_chars} = {ocr_biezi_accuracy:.2f}%")
        else:
            ocr_biezi_accuracy = 0
            print("  别字判对几率: 无数据")
        
        if ocr_human_cuozi_chars > 0:
            ocr_cuozi_accuracy = ocr_correct_judged_as_cuozi / ocr_human_cuozi_chars * 100
            print(f"  错字判对几率: {ocr_correct_judged_as_cuozi}/{ocr_human_cuozi_chars} = {ocr_cuozi_accuracy:.2f}%")
        else:
            ocr_cuozi_accuracy = 0
            print("  错字判对几率: 无数据")
        
        # OCR总体准确率（分母为所有有OCR数据的人工标注字符数）
        ocr_total_correct = ocr_correct_judged_as_correct + ocr_correct_judged_as_biezi + ocr_correct_judged_as_cuozi
        if ocr_total_chars > 0:
            ocr_total_accuracy = ocr_total_correct / ocr_total_chars * 100
            print(f"\nOCR总体准确率: {ocr_total_correct}/{ocr_total_chars} = {ocr_total_accuracy:.2f}%")
        
        # 输出OCR错字判对的案例（去重：同一行只显示一次）
        if ocr_cuozi_correct_cases:
            # 按行号去重，只保留每行的第一个案例
            seen_rows = set()
            unique_cases = []
            for case in ocr_cuozi_correct_cases:
                if case['row'] not in seen_rows:
                    unique_cases.append(case)
                    seen_rows.add(case['row'])
            
            print(f"\nOCR错字判对案例（共{len(unique_cases)}个案例，{len(ocr_cuozi_correct_cases)}个位置，显示前20个）:")
            print("="*80)
            for case in unique_cases[:20]:
                print(f"Row {case['row']}, Trace ID: {case['trace_id']}, 位置{case['char_pos']}:")
                if case['correct_answer']:
                    print(f"  正确答案: '{case['correct_answer']}'")
                if case['ocr_result']:
                    print(f"  OCR识别: '{case['ocr_result']}'")
                else:
                    print(f"  OCR识别: (空)")
                if case['correct_char']:
                    print(f"  位置{case['char_pos']} - 正确答案字符: '{case['correct_char']}'")
                if case['ocr_char']:
                    print(f"  位置{case['char_pos']} - OCR识别字符: '{case['ocr_char']}'")
                print()
            if len(unique_cases) > 20:
                print(f"  ... 还有 {len(unique_cases) - 20} 个案例未显示")
        
        # OCR混淆矩阵
        print("\nOCR混淆矩阵（OCR判断 vs 人工标注）:")
        ocr_confusion = {
            ('正确', '正确'): 0,
            ('正确', '别字'): 0,
            ('正确', '错字'): 0,
            ('别字', '正确'): 0,
            ('别字', '别字'): 0,
            ('别字', '错字'): 0,
            ('错字', '正确'): 0,
            ('错字', '别字'): 0,
            ('错字', '错字'): 0,
        }
        
        for data in ocr_accuracy_data:
            key = (data['ocr_label'], data['human_label'])
            if key in ocr_confusion:
                ocr_confusion[key] += 1
        
        print("\n           人工标注")
        print("OCR判断     正确    别字    错字")
        print("-" * 35)
        for ocr in ['正确', '别字', '错字']:
            row_str = f"{ocr:8s}  "
            for human in ['正确', '别字', '错字']:
                count = ocr_confusion.get((ocr, human), 0)
                row_str += f"{count:7d}  "
            print(row_str)
        
        # OCR漏判分析
        print("\nOCR漏判分析:")
        # 人工标注为错字，但OCR判断为正确或别字的数量
        ocr_missed_cuozi = ocr_confusion.get(('正确', '错字'), 0) + ocr_confusion.get(('别字', '错字'), 0)
        total_human_cuozi = sum([ocr_confusion.get((ocr, '错字'), 0) for ocr in ['正确', '别字', '错字']])
        if total_human_cuozi > 0:
            ocr_miss_rate = ocr_missed_cuozi / total_human_cuozi * 100
            print(f"  人工标注错字总数: {total_human_cuozi}")
            print(f"  OCR漏判错字数量: {ocr_missed_cuozi} (OCR判断为正确或别字)")
            print(f"  OCR错字漏判率: {ocr_missed_cuozi}/{total_human_cuozi} = {ocr_miss_rate:.2f}%")
            print(f"  OCR正确识别错字: {ocr_confusion.get(('错字', '错字'), 0)}")
        
        # 人工标注为别字，但OCR判断为正确或错字的数量
        ocr_missed_biezi = ocr_confusion.get(('正确', '别字'), 0) + ocr_confusion.get(('错字', '别字'), 0)
        total_human_biezi = sum([ocr_confusion.get((ocr, '别字'), 0) for ocr in ['正确', '别字', '错字']])
        if total_human_biezi > 0:
            ocr_biezi_miss_rate = ocr_missed_biezi / total_human_biezi * 100
            print(f"\n  人工标注别字总数: {total_human_biezi}")
            print(f"  OCR漏判别字数量: {ocr_missed_biezi} (OCR判断为正确或错字)")
            print(f"  OCR别字漏判率: {ocr_missed_biezi}/{total_human_biezi} = {ocr_biezi_miss_rate:.2f}%")
            print(f"  OCR正确识别别字: {ocr_confusion.get(('别字', '别字'), 0)}")
    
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
            
            f.write(f"\n不同置信度区间的准确率（混合：正确/别字/错字统一计入 is_correct）:\n")
            for low, high, label in CONFIDENCE_RANGES:
                range_data = conf_df_with_conf[
                    (conf_df_with_conf['confidence'] >= low) & 
                    (conf_df_with_conf['confidence'] < high)
                ]
                if len(range_data) > 0:
                    accuracy = range_data['is_correct'].sum() / len(range_data) * 100
                    f.write(f"  {label}: {range_data['is_correct'].sum()}/{len(range_data)} = {accuracy:.2f}%\n")
            f.write("\n各置信度区间内按人工标注类型的判对率（分母=该类型在该区间内的字数）:\n")
            for low, high, label in CONFIDENCE_RANGES:
                range_data = conf_df_with_conf[
                    (conf_df_with_conf['confidence'] >= low) & 
                    (conf_df_with_conf['confidence'] < high)
                ]
                if len(range_data) == 0:
                    continue
                parts = []
                for hl in ['正确', '别字', '错字']:
                    sub = range_data[range_data['human_label'] == hl]
                    if len(sub) == 0:
                        parts.append(f"{hl} 0字")
                    else:
                        ok = int(sub['is_correct'].sum())
                        acc = ok / len(sub) * 100
                        parts.append(f"{hl} {ok}/{len(sub)}={acc:.1f}%")
                f.write(f"  {label}: " + " | ".join(parts) + "\n")
            
            cuozi_wrong_r = conf_df_with_conf[
                (conf_df_with_conf['human_label'] == '错字') &
                (conf_df_with_conf['is_correct'] == False)
            ]
            f.write("\n错字误判的置信度分析:\n")
            if len(cuozi_wrong_r) > 0:
                f.write(f"  错字误判数量: {len(cuozi_wrong_r)}\n")
                f.write(f"  平均置信度: {cuozi_wrong_r['confidence'].mean():.2f}\n")
                f.write(f"  中位数置信度: {cuozi_wrong_r['confidence'].median():.2f}\n")
                f.write(f"  误判为a的数量: {len(cuozi_wrong_r[cuozi_wrong_r['ai_judgment'] == 'a'])}\n")
                f.write(f"  误判为b的数量: {len(cuozi_wrong_r[cuozi_wrong_r['ai_judgment'] == 'b'])}\n")
                f.write(f"  误判为c的数量: {len(cuozi_wrong_r[cuozi_wrong_r['ai_judgment'] == 'c'])}\n")
            else:
                f.write("  无错字误判数据\n")
            biezi_wrong_r = conf_df_with_conf[
                (conf_df_with_conf['human_label'] == '别字') &
                (conf_df_with_conf['is_correct'] == False)
            ]
            f.write("\n别字误判的置信度分析:\n")
            if len(biezi_wrong_r) > 0:
                f.write(f"  别字误判数量: {len(biezi_wrong_r)}\n")
                f.write(f"  平均置信度: {biezi_wrong_r['confidence'].mean():.2f}\n")
                f.write(f"  中位数置信度: {biezi_wrong_r['confidence'].median():.2f}\n")
                f.write(f"  误判为a的数量: {len(biezi_wrong_r[biezi_wrong_r['ai_judgment'] == 'a'])}\n")
                f.write(f"  误判为b的数量: {len(biezi_wrong_r[biezi_wrong_r['ai_judgment'] == 'b'])}\n")
                f.write(f"  误判为c的数量: {len(biezi_wrong_r[biezi_wrong_r['ai_judgment'] == 'c'])}\n")
            else:
                f.write("  无别字误判数据\n")
        
        # 写入OCR分析
        if has_ocr_columns and ocr_total_chars > 0:
            f.write("\n" + "="*80 + "\n")
            f.write("OCR判别能力分析\n")
            f.write("="*80 + "\n")
            f.write(f"\nOCR判断的字符数: {ocr_total_chars}\n")
            f.write(f"  - OCR判断为正确: {ocr_correct_chars}\n")
            f.write(f"  - OCR判断为别字: {ocr_biezi_chars}\n")
            f.write(f"  - OCR判断为错字: {ocr_cuozi_chars}\n\n")
            
            f.write("OCR判断准确率（与AI判断逻辑一致，分母为人工标注数量）:\n")
            if ocr_human_correct_chars > 0:
                f.write(f"  正确字判对几率: {ocr_correct_judged_as_correct}/{ocr_human_correct_chars} = {ocr_correct_accuracy:.2f}%\n")
            if ocr_human_biezi_chars > 0:
                f.write(f"  别字判对几率: {ocr_correct_judged_as_biezi}/{ocr_human_biezi_chars} = {ocr_biezi_accuracy:.2f}%\n")
            if ocr_human_cuozi_chars > 0:
                f.write(f"  错字判对几率: {ocr_correct_judged_as_cuozi}/{ocr_human_cuozi_chars} = {ocr_cuozi_accuracy:.2f}%\n")
            if ocr_total_chars > 0:
                ocr_total_correct = ocr_correct_judged_as_correct + ocr_correct_judged_as_biezi + ocr_correct_judged_as_cuozi
                ocr_total_accuracy = ocr_total_correct / ocr_total_chars * 100
                f.write(f"\nOCR总体准确率: {ocr_total_correct}/{ocr_total_chars} = {ocr_total_accuracy:.2f}%\n")
            
            f.write("\nOCR混淆矩阵（OCR判断 vs 人工标注）:\n")
            f.write("\n           人工标注\n")
            f.write("OCR判断     正确    别字    错字\n")
            f.write("-" * 35 + "\n")
            for ocr in ['正确', '别字', '错字']:
                row_str = f"{ocr:8s}  "
                for human in ['正确', '别字', '错字']:
                    count = ocr_confusion.get((ocr, human), 0)
                    row_str += f"{count:7d}  "
                f.write(row_str + "\n")
            
            # 写入OCR漏判分析
            ocr_missed_cuozi = ocr_confusion.get(('正确', '错字'), 0) + ocr_confusion.get(('别字', '错字'), 0)
            total_human_cuozi = sum([ocr_confusion.get((ocr, '错字'), 0) for ocr in ['正确', '别字', '错字']])
            if total_human_cuozi > 0:
                ocr_miss_rate = ocr_missed_cuozi / total_human_cuozi * 100
                f.write(f"\nOCR漏判分析:\n")
                f.write(f"  人工标注错字总数: {total_human_cuozi}\n")
                f.write(f"  OCR漏判错字数量: {ocr_missed_cuozi} (OCR判断为正确或别字)\n")
                f.write(f"  OCR错字漏判率: {ocr_missed_cuozi}/{total_human_cuozi} = {ocr_miss_rate:.2f}%\n")
                f.write(f"  OCR正确识别错字: {ocr_confusion.get(('错字', '错字'), 0)}\n")
            
            ocr_missed_biezi = ocr_confusion.get(('正确', '别字'), 0) + ocr_confusion.get(('错字', '别字'), 0)
            total_human_biezi = sum([ocr_confusion.get((ocr, '别字'), 0) for ocr in ['正确', '别字', '错字']])
            if total_human_biezi > 0:
                ocr_biezi_miss_rate = ocr_missed_biezi / total_human_biezi * 100
                f.write(f"\n  人工标注别字总数: {total_human_biezi}\n")
                f.write(f"  OCR漏判别字数量: {ocr_missed_biezi} (OCR判断为正确或错字)\n")
                f.write(f"  OCR别字漏判率: {ocr_missed_biezi}/{total_human_biezi} = {ocr_biezi_miss_rate:.2f}%\n")
                f.write(f"  OCR正确识别别字: {ocr_confusion.get(('别字', '别字'), 0)}\n")
    
    print(f"\n详细报告已保存到: {report_file}")

if __name__ == "__main__":
    cases = analyze_accuracy()
    
    # 如果提供了trace_id参数，输出对应的案例
    if len(sys.argv) > 1:
        trace_ids = sys.argv[1:]
        print(f"\n查找Trace ID: {trace_ids}")
        print("="*80)
        # 使用部分匹配：如果trace_id包含任何一个提供的trace_id片段，就匹配
        # 去重：同一行只显示一次
        found_cases = []
        seen_rows = set()
        for case in (cases or []):
            case_trace_id = str(case.get('trace_id', ''))
            for trace_id in trace_ids:
                if trace_id in case_trace_id or case_trace_id in trace_id:
                    row_num = case.get('row')
                    if row_num not in seen_rows:
                        found_cases.append(case)
                        seen_rows.add(row_num)
                    break
        if found_cases:
            print(f"找到 {len(found_cases)} 个匹配的OCR错字判对案例:")
            for case in found_cases:
                print(f"\nRow {case['row']}, Trace ID: {case['trace_id']}, 位置{case['char_pos']}:")
                if case['correct_answer']:
                    print(f"  正确答案: '{case['correct_answer']}'")
                if case['ocr_result']:
                    print(f"  OCR识别: '{case['ocr_result']}'")
                if case['correct_char']:
                    print(f"  位置{case['char_pos']} - 正确答案字符: '{case['correct_char']}'")
                if case['ocr_char']:
                    print(f"  位置{case['char_pos']} - OCR识别字符: '{case['ocr_char']}'")
        else:
            print("未找到匹配的案例")

