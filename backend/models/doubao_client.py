"""
字节跳动豆包 (Doubao) 模型客户端
"""

import logging
import json
from typing import Optional

import httpx

from .base import BaseModelClient

logger = logging.getLogger(__name__)


class DoubaoClient(BaseModelClient):
    """字节跳动豆包模型客户端"""

    def __init__(self, api_key: str, api_endpoint: Optional[str] = None):
        """
        初始化豆包客户端

        Args:
            api_key: 豆包 API 密钥
            api_endpoint: API 端点 URL，默认为豆包官方端点
        """
        super().__init__(api_key, api_endpoint)
        self.api_endpoint = api_endpoint or "https://ark.cn-beijing.bytedance.com/api/v3"
        self.client = httpx.AsyncClient(
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=60.0
        )

    async def validate_api_key(self) -> bool:
        """
        验证 API Key 是否有效

        Returns:
            bool: API Key 是否有效
        """
        try:
            # 尝试调用一个最小化的请求来验证 API Key
            response = await self.client.get(
                f"{self.api_endpoint}/models",
                headers={"Authorization": f"Bearer {self.api_key}"}
            )
            return response.status_code == 200
        except Exception as e:
            logger.error(f"Doubao API Key validation failed: {e}")
            return False

    async def generate(
        self,
        prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 1024,
        **kwargs
    ) -> str:
        """
        调用豆包生成文本

        Args:
            prompt: 输入提示
            temperature: 温度参数
            max_tokens: 最大令牌数
            **kwargs: 其他参数（如 model_name）

        Returns:
            str: 生成的文本
        """
        try:
            model_name = kwargs.get("model_name", "doubao-seed-2-0-pro")

            payload = {
                "model": model_name,
                "messages": [
                    {"role": "user", "content": prompt}
                ],
                "temperature": temperature,
                "max_tokens": max_tokens,
            }

            response = await self.client.post(
                f"{self.api_endpoint}/chat/completions",
                json=payload,
                headers={"Authorization": f"Bearer {self.api_key}"}
            )

            if response.status_code != 200:
                logger.error(f"Doubao API error: {response.text}")
                raise Exception(f"API returned status {response.status_code}")

            result = response.json()
            return result["choices"][0]["message"]["content"]

        except Exception as e:
            logger.error(f"Doubao generation failed: {e}")
            raise

    async def close(self):
        """关闭 HTTP 客户端"""
        await self.client.aclose()
