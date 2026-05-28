"""
智谱 GLM 模型客户端
"""

import logging
import json
from typing import Optional

import httpx

from .base import BaseModelClient

logger = logging.getLogger(__name__)


class GLMClient(BaseModelClient):
    """智谱 GLM 模型客户端"""

    def __init__(self, api_key: str, api_endpoint: Optional[str] = None):
        """
        初始化 GLM 客户端

        Args:
            api_key: 智谱 API 密钥
            api_endpoint: API 端点 URL，默认为智谱官方端点
        """
        super().__init__(api_key, api_endpoint)
        self.api_endpoint = api_endpoint or "https://open.bigmodel.cn/api/paas/v4"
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
            # 尝试调用最小化的请求来验证 API Key
            response = await self.client.get(
                f"{self.api_endpoint}/models",
                headers={"Authorization": f"Bearer {self.api_key}"}
            )
            return response.status_code == 200
        except Exception as e:
            logger.error(f"GLM API Key validation failed: {e}")
            return False

    async def generate(
        self,
        prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 1024,
        **kwargs
    ) -> str:
        """
        调用 GLM 生成文本

        Args:
            prompt: 输入提示
            temperature: 温度参数
            max_tokens: 最大令牌数
            **kwargs: 其他参数（如 model_name）

        Returns:
            str: 生成的文本
        """
        try:
            model_name = kwargs.get("model_name", "glm-4-flash")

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
                logger.error(f"GLM API error: {response.text}")
                raise Exception(f"API returned status {response.status_code}")

            result = response.json()
            return result["choices"][0]["message"]["content"]

        except Exception as e:
            logger.error(f"GLM generation failed: {e}")
            raise

    async def close(self):
        """关闭 HTTP 客户端"""
        await self.client.aclose()
