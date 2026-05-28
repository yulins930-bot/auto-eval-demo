"""
Prompt 渲染引擎 - 将模板 + 变量组合成最终 Prompt
"""

from jinja2 import Environment, FileSystemLoader, TemplateNotFound
from typing import Dict, Any, List
import os
import logging

logger = logging.getLogger(__name__)


class PromptRenderer:
    """Jinja2 Prompt 渲染器"""

    def __init__(self, templates_dir: str = None):
        if templates_dir is None:
            templates_dir = os.path.join(os.path.dirname(__file__), "templates")

        if not os.path.exists(templates_dir):
            raise ValueError(f"Templates directory not found: {templates_dir}")

        self.templates_dir = templates_dir
        self.env = Environment(
            loader=FileSystemLoader(templates_dir),
            trim_blocks=True,
            lstrip_blocks=True,
            keep_trailing_newline=True
        )

    def render(self, template_name: str, variables: Dict[str, Any]) -> str:
        """
        渲染Prompt

        Args:
            template_name: 模板文件名（如 'classify_chinese_typo.j2'）
            variables: 变量字典（如 {'correct_answer': '...'}）

        Returns:
            渲染后的Prompt文本

        Raises:
            TemplateNotFound: 模板文件不存在
            ValueError: 缺少必要的变量
        """
        try:
            template = self.env.get_template(template_name)
        except TemplateNotFound:
            raise TemplateNotFound(f"Template not found: {template_name}")

        try:
            rendered = template.render(**variables)
            return rendered
        except Exception as e:
            raise ValueError(f"Failed to render template {template_name}: {str(e)}")

    def list_templates(self) -> List[str]:
        """列出所有可用的模板"""
        templates = []
        for file in os.listdir(self.templates_dir):
            if file.endswith('.j2'):
                templates.append(file)
        return sorted(templates)


class PromptMapper:
    """
    将 task_type 和 output_format 映射到对应的 Prompt 模板
    """

    # 映射表：(task_type, output_format, data_type) -> template_name
    # data_type 为 None 表示默认匹配
    MAPPING = {
        ("verification", "judge_abc", "text_only"): "classify_chinese_typo_text.j2",
        ("verification", "judge_abc", None): "classify_chinese_typo.j2",
        ("grading", "score_4level", None): "score_drawing_math.j2",
        ("grading", "score_numeric", None): "score_geometry_proof.j2",
        ("verification", "per_point", None): "classify_english_fill.j2",
    }

    # 模板所需的变量
    REQUIRED_VARIABLES = {
        "classify_chinese_typo.j2": ["correct_answer"],
        "classify_chinese_typo_text.j2": ["correct_answer", "student_answer"],
        "score_drawing_math.j2": ["question", "correct_answer", "answer_image_url"],
        "score_geometry_proof.j2": ["question", "correct_answer", "scoring_rubric", "student_answer"],
        "classify_english_fill.j2": ["passage", "correct_answers", "student_answers"],
        "score_function_sketch.j2": ["function_expr", "domain", "range", "special_points", "asymptotes", "reference_image_url", "student_image_url"],
    }

    @staticmethod
    def get_template(task_type: str, output_format: str, data_type: str = None) -> str:
        """
        根据 task_type、output_format 和（可选）data_type 获取对应的模板名

        优先匹配带 data_type 的更具体规则，找不到再回落到默认。
        """
        # 优先用 data_type 精确匹配
        key_specific = (task_type, output_format, data_type)
        if key_specific in PromptMapper.MAPPING:
            return PromptMapper.MAPPING[key_specific]
        # 回落到默认（data_type=None）
        key_default = (task_type, output_format, None)
        if key_default in PromptMapper.MAPPING:
            return PromptMapper.MAPPING[key_default]
        available = list(PromptMapper.MAPPING.keys())
        raise KeyError(
            f"No template for ({task_type}, {output_format}, {data_type}). "
            f"Available: {available}"
        )

    @staticmethod
    def get_required_variables(template_name: str) -> List[str]:
        """
        获取模板需要的变量列表

        Args:
            template_name: 模板文件名

        Returns:
            必需变量列表
        """
        return PromptMapper.REQUIRED_VARIABLES.get(template_name, [])

    @staticmethod
    def validate_variables(template_name: str, variables: Dict[str, Any]) -> tuple:
        """
        验证提供的变量是否满足模板要求

        Args:
            template_name: 模板文件名
            variables: 提供的变量字典

        Returns:
            (is_valid, missing_vars, extra_vars)
        """
        required = set(PromptMapper.get_required_variables(template_name))
        provided = set(variables.keys())

        missing = required - provided
        extra = provided - required

        return (len(missing) == 0, list(missing), list(extra))

    @staticmethod
    def get_all_templates() -> Dict[str, Dict[str, Any]]:
        """获取所有可用的模板及其元信息"""
        result = {}
        for (task_type, output_format, _), template_name in PromptMapper.MAPPING.items():
            if template_name not in result:
                result[template_name] = {
                    "name": template_name,
                    "task_types": [],
                    "output_formats": [],
                    "required_variables": PromptMapper.get_required_variables(template_name)
                }
            result[template_name]["task_types"].append(task_type)
            result[template_name]["output_formats"].append(output_format)
        return result


# 使用示例
if __name__ == "__main__":
    # 初始化渲染器
    renderer = PromptRenderer()

    # 示例 1: 渲染中文错别字识别 Prompt
    variables_1 = {
        "correct_answer": "正确的字形"
    }
    prompt_1 = renderer.render("classify_chinese_typo.j2", variables_1)
    print("=== T001 中文错别字识别 ===")
    print(prompt_1[:200] + "...")
    print()

    # 示例 2: 使用映射器获取模板
    template = PromptMapper.get_template("verification", "judge_abc")
    print(f"Template for (verification, judge_abc): {template}")

    # 示例 3: 验证变量
    is_valid, missing, extra = PromptMapper.validate_variables(
        "classify_chinese_typo.j2",
        {"correct_answer": "test"}
    )
    print(f"Variables valid: {is_valid}, Missing: {missing}, Extra: {extra}")

    # 示例 4: 列出所有模板
    print("\nAvailable templates:")
    for tmpl in renderer.list_templates():
        print(f"  - {tmpl}")
