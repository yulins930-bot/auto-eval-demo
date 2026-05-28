"""
OpenAI GPT 模型客户端
"""

import logging
from typing import Optional

from .base import BaseModelClient

try:
    from openai import OpenAI, APIError
except ImportError:
    OpenAI = None
    APIError = Exception

logger = logging.getLogger(__name__)


class OpenAIClient(BaseModelClient):
    """OpenAI GPT 模型客户端"""

    def __init__(self, api_key: str, api_endpoint: Optional[str] = None):
        """
        初始化 OpenAI 客户端

        Args:
            api_key: OpenAI API 密钥
            api_endpoint: (可选) API 端点 URL，默认为 OpenAI 官方端点
        """
        super().__init__(api_key, api_endpoint)
        if OpenAI is None:
            raise ImportError("openai package is required for OpenAI models")

        if api_endpoint:
            self.client = OpenAI(api_key=api_key, base_url=api_endpoint)
        else:
            self.client = OpenAI(api_key=api_key)

    async def validate_api_key(self) -> bool:
        """
        验证 API Key 是否有效

        Returns:
            bool: API Key 是否有效
        """
        try:
            # 尝试列出模型来验证 API Key
            models = self.client.models.list()
            return len(models.data) > 0
        except Exception as e:
            logger.error(f"OpenAI API Key validation failed: {e}")
            return False

    async def generate(
        self,
        prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 1024,
        **kwargs
    ) -> str:
        """
        调用 OpenAI 生成文本

        Args:
            prompt: 输入提示
            temperature: 温度参数 (0.0-2.0)
            max_tokens: 最大令牌数
            **kwargs: 其他参数（如 model_name）

        Returns:
            str: 生成的文本
        """
        try:
            model_name = kwargs.get("model_name", "gpt-5.2")

            response = self.client.chat.completions.create(
                model=model_name,
                messages=[
                    {"role": "user", "content": prompt}
                ],
                temperature=temperature,
                max_tokens=max_tokens,
            )

            return response.choices[0].message.content

        except Exception as e:
            logger.error(f"OpenAI generation failed: {e}")
            raise
