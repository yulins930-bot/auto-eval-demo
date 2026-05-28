"""
Google Gemini 模型客户端
"""

import logging
from typing import Optional

from .base import BaseModelClient

try:
    import google.generativeai as genai
except ImportError:
    genai = None

logger = logging.getLogger(__name__)


class GeminiClient(BaseModelClient):
    """Google Gemini 模型客户端"""

    def __init__(self, api_key: str, api_endpoint: Optional[str] = None):
        """
        初始化 Gemini 客户端

        Args:
            api_key: Google Gemini API 密钥
            api_endpoint: 不使用（Gemini 使用默认端点）
        """
        super().__init__(api_key, api_endpoint)
        if genai is None:
            raise ImportError("google-generativeai package is required for Gemini")

        genai.configure(api_key=api_key)
        self.model = None

    async def validate_api_key(self) -> bool:
        """
        验证 API Key 是否有效

        Returns:
            bool: API Key 是否有效
        """
        try:
            # 尝试列出可用模型来验证 API Key
            models = genai.list_models()
            return len(list(models)) > 0
        except Exception as e:
            logger.error(f"Gemini API Key validation failed: {e}")
            return False

    async def generate(
        self,
        prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 1024,
        **kwargs
    ) -> str:
        """
        调用 Gemini 生成文本

        Args:
            prompt: 输入提示
            temperature: 温度参数 (0.0-2.0)
            max_tokens: 最大令牌数
            **kwargs: 其他参数（如 model_name）

        Returns:
            str: 生成的文本
        """
        try:
            model_name = kwargs.get("model_name", "gemini-3.0-flash")

            model = genai.GenerativeModel(model_name)

            generation_config = genai.types.GenerationConfig(
                temperature=temperature,
                max_output_tokens=max_tokens,
            )

            response = model.generate_content(
                prompt,
                generation_config=generation_config,
            )

            return response.text

        except Exception as e:
            logger.error(f"Gemini generation failed: {e}")
            raise
