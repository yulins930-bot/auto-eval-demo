"""
数据适配器模块
"""

from .base import BaseAdapter
from .excel_adapter import ExcelEmbeddedImageAdapter, ExcelUrlAdapter, TextOnlyAdapter

__all__ = ["BaseAdapter", "ExcelEmbeddedImageAdapter", "ExcelUrlAdapter", "TextOnlyAdapter"]
