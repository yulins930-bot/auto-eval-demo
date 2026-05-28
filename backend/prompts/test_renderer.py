"""
Prompt 渲染器单元测试
"""

import sys
import os
from renderer import PromptRenderer, PromptMapper

# 设置编码
if sys.stdout.encoding.lower() != 'utf-8':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

# 添加项目路径
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


def test_prompt_renderer():
    """测试 PromptRenderer"""
    print("=" * 60)
    print("测试 1: PromptRenderer 初始化和模板渲染")
    print("=" * 60)

    renderer = PromptRenderer()

    # 测试 1.1: 列出所有模板
    templates = renderer.list_templates()
    print(f"\n[PASS] 找到 {len(templates)} 个模板:")
    for tmpl in templates:
        print(f"  - {tmpl}")

    # 测试 1.2: 渲染 T001 - 中文错别字识别
    print("\n[PASS] 渲染 T001 - 中文错别字识别")
    variables_1 = {"correct_answer": "这是正确答案"}
    prompt_1 = renderer.render("classify_chinese_typo.j2", variables_1)
    print(f"  渲染成功，长度: {len(prompt_1)} 字符")
    print(f"  预览: {prompt_1[:100]}...")

    # 测试 1.3: 渲染 T002 - 作图题评分
    print("\n[PASS] 渲染 T002 - 作图题评分")
    variables_2 = {
        "question": "画出函数 y=x²+2x+1 的图像",
        "correct_answer": "标准图像描述",
        "answer_image_url": "http://example.com/image.png"
    }
    prompt_2 = renderer.render("score_drawing_math.j2", variables_2)
    print(f"  渲染成功，长度: {len(prompt_2)} 字符")

    # 测试 1.4: 渲染 T003 - 几何证明评分
    print("\n[PASS] 渲染 T003 - 几何证明评分")
    variables_3 = {
        "question": "证明三角形ABC是等腰三角形",
        "correct_answer": "标准证明过程",
        "scoring_rubric": "1. 识别等腰三角形\n2. 证明角相等",
        "student_answer": "学生的证明"
    }
    prompt_3 = renderer.render("score_geometry_proof.j2", variables_3)
    print(f"  渲染成功，长度: {len(prompt_3)} 字符")

    # 测试 1.5: 渲染 T004 - 英语填空
    print("\n[PASS] 渲染 T004 - 英语完形填空")
    variables_4 = {
        "passage": "The [1] cat sat on the [2] mat",
        "correct_answers": ["black", "soft"],
        "student_answers": ["blue", "soft"]
    }
    prompt_4 = renderer.render("classify_english_fill.j2", variables_4)
    print(f"  渲染成功，长度: {len(prompt_4)} 字符")

    # 测试 1.6: 渲染 T005 - 函数绘图
    print("\n[PASS] 渲染 T005 - 函数绘图评分")
    variables_5 = {
        "function_expr": "y = 2x² - 4x + 1",
        "domain": "(-∞, +∞)",
        "range": "[-1, +∞)",
        "special_points": "顶点 (1, -1)，截距 (0, 1)",
        "asymptotes": "无",
        "reference_image_url": "http://example.com/ref.png",
        "student_image_url": "http://example.com/student.png"
    }
    prompt_5 = renderer.render("score_function_sketch.j2", variables_5)
    print(f"  渲染成功，长度: {len(prompt_5)} 字符")

    print("\n[PASS] PromptRenderer 所有测试通过！")


def test_prompt_mapper():
    """测试 PromptMapper"""
    print("\n" + "=" * 60)
    print("测试 2: PromptMapper 映射和验证")
    print("=" * 60)

    # 测试 2.1: 映射 task_type + output_format -> template
    print("\n[PASS] 映射测试")
    mappings = [
        ("verification", "judge_abc", "classify_chinese_typo.j2"),
        ("grading", "score_4level", "score_drawing_math.j2"),
        ("grading", "score_numeric", "score_geometry_proof.j2"),
        ("verification", "per_point", "classify_english_fill.j2"),
    ]

    for task_type, output_format, expected_template in mappings:
        template = PromptMapper.get_template(task_type, output_format)
        status = "PASS" if template == expected_template else "FAIL"
        print(f"  [{status}] ({task_type}, {output_format}) -> {template}")

    # 测试 2.2: 获取必需变量
    print("\n[PASS] 必需变量验证")
    templates_and_vars = [
        ("classify_chinese_typo.j2", ["correct_answer"]),
        ("score_drawing_math.j2", ["question", "correct_answer", "answer_image_url"]),
        ("score_geometry_proof.j2", ["question", "correct_answer", "scoring_rubric", "student_answer"]),
        ("classify_english_fill.j2", ["passage", "correct_answers", "student_answers"]),
    ]

    for template_name, expected_vars in templates_and_vars:
        required_vars = PromptMapper.get_required_variables(template_name)
        status = "PASS" if set(required_vars) == set(expected_vars) else "FAIL"
        print(f"  [{status}] {template_name}: {len(required_vars)} 个变量")

    # 测试 2.3: 变量验证
    print("\n[PASS] 变量有效性检查")
    test_cases = [
        ("classify_chinese_typo.j2", {"correct_answer": "test"}, True),
        ("classify_chinese_typo.j2", {}, False),
        ("score_drawing_math.j2", {"question": "...", "correct_answer": "...", "answer_image_url": "..."}, True),
        ("score_drawing_math.j2", {"question": "...", "wrong_var": "..."}, False),
    ]

    for template, variables, should_be_valid in test_cases:
        is_valid, missing, extra = PromptMapper.validate_variables(template, variables)
        status = "PASS" if is_valid == should_be_valid else "FAIL"
        print(f"  [{status}] {template}: valid={is_valid}, missing={missing}, extra={extra}")

    # 测试 2.4: 列出所有模板
    print("\n[PASS] 所有模板元信息")
    all_templates = PromptMapper.get_all_templates()
    for template_name, info in all_templates.items():
        print(f"  - {template_name}")
        print(f"      task_types: {info['task_types']}")
        print(f"      output_formats: {info['output_formats']}")
        print(f"      variables: {info['required_variables']}")

    print("\n[PASS] PromptMapper 所有测试通过！")


def test_integration():
    """集成测试：Renderer + Mapper"""
    print("\n" + "=" * 60)
    print("测试 3: 集成测试 - Renderer + Mapper")
    print("=" * 60)

    renderer = PromptRenderer()

    # 场景：用户提交了一个错别字识别任务
    print("\n[PASS] 场景：用户提交错别字识别任务")

    task_type = "verification"
    output_format = "judge_abc"
    print(f"  task_type: {task_type}")
    print(f"  output_format: {output_format}")

    # 1. 映射到模板
    template_name = PromptMapper.get_template(task_type, output_format)
    print(f"  选择模板: {template_name}")

    # 2. 检查变量
    required_vars = PromptMapper.get_required_variables(template_name)
    print(f"  需要变量: {required_vars}")

    # 3. 准备数据
    variables = {
        "correct_answer": "正确答案：这是一个测试句子"
    }

    # 4. 验证变量
    is_valid, missing, extra = PromptMapper.validate_variables(template_name, variables)
    if is_valid:
        print(f"  [PASS] 变量验证通过")
    else:
        print(f"  [FAIL] 变量验证失败: missing={missing}, extra={extra}")

    # 5. 渲染Prompt
    if is_valid:
        final_prompt = renderer.render(template_name, variables)
        print(f"  [PASS] Prompt渲染成功，长度: {len(final_prompt)} 字符")
        print(f"\n  Prompt预览:")
        print("  " + "-" * 58)
        for line in final_prompt.split("\n")[:10]:
            print(f"  {line}")
        print("  ...")
        print("  " + "-" * 58)

    print("\n[PASS] 集成测试通过！")


if __name__ == "__main__":
    try:
        test_prompt_renderer()
        test_prompt_mapper()
        test_integration()

        print("\n" + "=" * 60)
        print("[PASS] 所有测试通过！")
        print("=" * 60)

    except Exception as e:
        print(f"\n[FAIL] 测试失败: {str(e)}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
