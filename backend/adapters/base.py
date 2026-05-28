"""
数据适配器基类
"""

from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional


class BaseAdapter(ABC):
    """数据适配器基类"""

    def __init__(self, file_path: str, columns: Dict[str, Any]):
        """
        初始化适配器

        Args:
            file_path: 数据文件路径
            columns: 列名映射
        """
        self.file_path = file_path
        self.columns = columns

    @abstractmethod
    def load_data(self, max_rows: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        加载数据

        Args:
            max_rows: 最多加载多少行

        Returns:
            数据列表，每项是一个字典
        """
        pass

    @abstractmethod
    def validate(self) -> tuple:
        """
        验证数据

        Returns:
            (is_valid, total_rows, missing_primary, warnings)
        """
        pass
