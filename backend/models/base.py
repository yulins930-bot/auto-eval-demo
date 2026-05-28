"""
模型客户端基类
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
import logging

logger = logging.getLogger(__name__)


class BaseModelClient(ABC):
    """所有模型客户端的基类"""

    def __init__(self, api_key: str, api_endpoint: Optional[str] = None):
        """
        初始化模型客户端

        Args:
            api_key: API 密钥
            api_endpoint: (可选) API 端点 URL
        """
        self.api_key = api_key
        self.api_endpoint = api_endpoint

    @abstractmethod
    async def validate_api_key(self) -> bool:
        """
        验证 API Key 是否有效

        Returns:
            bool: API Key 是否有效
        """
        pass

    @abstractmethod
    async def generate(
        self,
        prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 1024,
        **kwargs
    ) -> str:
        """
        调用模型生成文本

        Args:
            prompt: 输入提示
            temperature: 温度参数
            max_tokens: 最大令牌数
            **kwargs: 其他参数

        Returns:
            str: 模型生成的文本
        """
        pass

    async def generate_json(
        self,
        prompt: str,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        **kwargs
    ) -> Dict[str, Any]:
        """
        调用模型生成 JSON 格式的文本

        Args:
            prompt: 输入提示
            temperature: 温度参数
            max_tokens: 最大令牌数
            **kwargs: 其他参数

        Returns:
            Dict[str, Any]: 解析后的 JSON 对象
        """
        import json

        text = await self.generate(prompt, temperature, max_tokens, **kwargs)
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse JSON response: {e}")
            # 尝试提取 JSON 部分
            try:
                start = text.find('{')
                end = text.rfind('}') + 1
                if start >= 0 and end > start:
                    return json.loads(text[start:end])
            except json.JSONDecodeError:
                pass

            raise ValueError(f"Invalid JSON response: {text}")
