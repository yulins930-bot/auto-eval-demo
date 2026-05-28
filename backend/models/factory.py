"""
模型客户端工厂
"""

import logging
from typing import Optional

from .base import BaseModelClient
from .gemini_client import GeminiClient
from .openai_client import OpenAIClient
from .doubao_client import DoubaoClient
from .glm_client import GLMClient

logger = logging.getLogger(__name__)


class ModelFactory:
    """模型客户端工厂 - 根据提供商创建相应的客户端"""

    PROVIDER_MAPPING = {
        "google": GeminiClient,
        "gemini": GeminiClient,
        "openai": OpenAIClient,
        "gpt": OpenAIClient,
        "doubao": DoubaoClient,
        "glm": GLMClient,
    }

    @staticmethod
    def create_client(
        provider: str,
        api_key: str,
        api_endpoint: Optional[str] = None
    ) -> BaseModelClient:
        """
        创建模型客户端

        Args:
            provider: 模型提供商名称 (google, openai, doubao, glm)
            api_key: API 密钥
            api_endpoint: (可选) API 端点 URL

        Returns:
            BaseModelClient: 相应的模型客户端实例

        Raises:
            ValueError: 如果提供商不支持
        """
        provider_lower = provider.lower().strip()

        if provider_lower not in ModelFactory.PROVIDER_MAPPING:
            raise ValueError(
                f"Unsupported provider: {provider}. "
                f"Supported providers: {', '.join(ModelFactory.PROVIDER_MAPPING.keys())}"
            )

        client_class = ModelFactory.PROVIDER_MAPPING[provider_lower]

        try:
            return client_class(api_key=api_key, api_endpoint=api_endpoint)
        except ImportError as e:
            logger.error(f"Failed to import client for {provider}: {e}")
            raise ValueError(
                f"Required package for {provider} is not installed. Error: {e}"
            )
        except Exception as e:
            logger.error(f"Failed to create client for {provider}: {e}")
            raise

    @staticmethod
    def get_supported_providers() -> list:
        """
        获取支持的提供商列表

        Returns:
            list: 支持的提供商名称列表
        """
        return list(ModelFactory.PROVIDER_MAPPING.keys())
