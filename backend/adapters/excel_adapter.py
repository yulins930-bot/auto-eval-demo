"""
Excel 数据适配器
"""

import os
from typing import List, Dict, Any, Optional
import logging

try:
    from openpyxl import load_workbook
    from openpyxl.drawing.image import Image as XLImage
except ImportError:
    load_workbook = None

from .base import BaseAdapter

logger = logging.getLogger(__name__)


class ExcelEmbeddedImageAdapter(BaseAdapter):
    """
    处理 Excel 嵌入图片的适配器
    """

    def load_data(self, max_rows: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        从 Excel 加载数据（包括嵌入图片）
        """
        if not os.path.exists(self.file_path):
            raise FileNotFoundError(f"File not found: {self.file_path}")

        try:
            # 使用 openpyxl 加载 Excel
            wb = load_workbook(self.file_path)
            ws = wb.active

            data = []
            primary_col = self.columns.get('primary_content')
            context_cols = self.columns.get('context', [])
            ground_truth_col = self.columns.get('ground_truth')

            # 获取列索引
            headers = {}
            for cell in ws[1]:
                if cell.value:
                    headers[cell.value] = cell.column

            primary_col_idx = headers.get(primary_col)
            context_col_idxs = [headers.get(col) for col in context_cols if col in headers]
            ground_truth_col_idx = headers.get(ground_truth_col)

            # 读取数据行
            row_count = 0
            for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=False), start=2):
                if max_rows and row_count >= max_rows:
                    break

                row_data = {}

                # 提取主要内容（可能是图片）
                if primary_col_idx:
                    cell = row[primary_col_idx - 1]
                    if cell.value:
                        # 检查是否有图片
                        if hasattr(ws, '_images') and ws._images:
                            for img in ws._images:
                                if img.anchor.col == primary_col_idx - 1 and img.anchor.row == row_idx - 1:
                                    # 图片存在，返回图片标记
                                    row_data[primary_col] = f"[IMAGE]"
                                    break
                            else:
                                row_data[primary_col] = cell.value
                        else:
                            row_data[primary_col] = cell.value

                # 提取上下文列
                for col in context_cols:
                    if col in headers:
                        col_idx = headers[col]
                        cell_value = row[col_idx - 1].value
                        row_data[col] = cell_value

                # 提取标注列
                if ground_truth_col_idx:
                    row_data[ground_truth_col] = row[ground_truth_col_idx - 1].value

                if row_data.get(primary_col):  # 只添加有主要内容的行
                    data.append(row_data)
                    row_count += 1

            logger.info(f"Loaded {row_count} rows from {self.file_path}")
            return data

        except Exception as e:
            logger.error(f"Error loading Excel file: {e}")
            raise

    def validate(self) -> tuple:
        """
        验证数据
        """
        try:
            data = self.load_data()
            total_rows = len(data)

            primary_col = self.columns.get('primary_content')
            ground_truth_col = self.columns.get('ground_truth')

            missing_primary = sum(1 for row in data if not row.get(primary_col))
            missing_ground_truth = sum(1 for row in data if not row.get(ground_truth_col))

            warnings = []
            if missing_ground_truth > 0:
                warnings.append(f"缺少 {missing_ground_truth} 行标注")

            is_valid = missing_primary == 0

            return (is_valid, total_rows, missing_primary, warnings)

        except Exception as e:
            logger.error(f"Validation error: {e}")
            return (False, 0, 0, [str(e)])


class ExcelUrlAdapter(BaseAdapter):
    """
    处理 Excel 中包含图片 URL 的适配器
    """

    def load_data(self, max_rows: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        从 Excel 加载数据（图片 URL）
        """
        if not os.path.exists(self.file_path):
            raise FileNotFoundError(f"File not found: {self.file_path}")

        try:
            import openpyxl
            wb = openpyxl.load_workbook(self.file_path)
            ws = wb.active

            data = []
            primary_col = self.columns.get('primary_content')
            context_cols = self.columns.get('context', [])
            ground_truth_col = self.columns.get('ground_truth')

            # 获取列索引
            headers = {}
            for cell in ws[1]:
                if cell.value:
                    headers[cell.value] = cell.column

            primary_col_idx = headers.get(primary_col)
            context_col_idxs = [headers.get(col) for col in context_cols if col in headers]
            ground_truth_col_idx = headers.get(ground_truth_col)

            # 读取数据行
            row_count = 0
            for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=False), start=2):
                if max_rows and row_count >= max_rows:
                    break

                row_data = {}

                # 主要内容（URL）
                if primary_col_idx:
                    cell = row[primary_col_idx - 1]
                    if cell.value:
                        row_data[primary_col] = cell.value

                # 上下文列
                for col in context_cols:
                    if col in headers:
                        col_idx = headers[col]
                        cell_value = row[col_idx - 1].value
                        row_data[col] = cell_value

                # 标注列
                if ground_truth_col_idx:
                    row_data[ground_truth_col] = row[ground_truth_col_idx - 1].value

                if row_data.get(primary_col):
                    data.append(row_data)
                    row_count += 1

            logger.info(f"Loaded {row_count} rows from {self.file_path}")
            return data

        except Exception as e:
            logger.error(f"Error loading Excel file: {e}")
            raise

    def validate(self) -> tuple:
        """验证数据"""
        try:
            data = self.load_data()
            total_rows = len(data)
            primary_col = self.columns.get('primary_content')
            ground_truth_col = self.columns.get('ground_truth')
            missing_primary = sum(1 for row in data if not row.get(primary_col))
            missing_ground_truth = sum(1 for row in data if not row.get(ground_truth_col))
            warnings = []
            if missing_ground_truth > 0:
                warnings.append(f"缺少 {missing_ground_truth} 行标注")
            is_valid = missing_primary == 0
            return (is_valid, total_rows, missing_primary, warnings)
        except Exception as e:
            logger.error(f"Validation error: {e}")
            return (False, 0, 0, [str(e)])


class TextOnlyAdapter(BaseAdapter):
    """
    处理纯文本数据的适配器
    """

    def load_data(self, max_rows: Optional[int] = None) -> List[Dict[str, Any]]:
        """从 Excel 加载纯文本数据"""
        if not os.path.exists(self.file_path):
            raise FileNotFoundError(f"File not found: {self.file_path}")

        try:
            import openpyxl
            wb = openpyxl.load_workbook(self.file_path)
            ws = wb.active

            data = []
            primary_col = self.columns.get('primary_content')
            context_cols = self.columns.get('context', [])
            ground_truth_col = self.columns.get('ground_truth')

            # 获取列索引
            headers = {}
            for cell in ws[1]:
                if cell.value:
                    headers[cell.value] = cell.column

            # 读取数据行
            row_count = 0
            for row in ws.iter_rows(min_row=2, values_only=True):
                if max_rows and row_count >= max_rows:
                    break

                row_data = {}

                # 主要内容
                if primary_col and primary_col in headers:
                    col_idx = headers[primary_col] - 1
                    if col_idx < len(row):
                        row_data[primary_col] = row[col_idx]

                # 上下文列
                for col in context_cols:
                    if col in headers:
                        col_idx = headers[col] - 1
                        if col_idx < len(row):
                            row_data[col] = row[col_idx]

                # 标注列
                if ground_truth_col and ground_truth_col in headers:
                    col_idx = headers[ground_truth_col] - 1
                    if col_idx < len(row):
                        row_data[ground_truth_col] = row[col_idx]

                if row_data.get(primary_col):
                    data.append(row_data)
                    row_count += 1

            logger.info(f"Loaded {row_count} rows from {self.file_path}")
            return data

        except Exception as e:
            logger.error(f"Error loading Excel file: {e}")
            raise

    def validate(self) -> tuple:
        """验证数据"""
        try:
            data = self.load_data()
            total_rows = len(data)
            primary_col = self.columns.get('primary_content')
            ground_truth_col = self.columns.get('ground_truth')
            missing_primary = sum(1 for row in data if not row.get(primary_col))
            missing_ground_truth = sum(1 for row in data if not row.get(ground_truth_col))
            warnings = []
            if missing_ground_truth > 0:
                warnings.append(f"缺少 {missing_ground_truth} 行标注")
            is_valid = missing_primary == 0
            return (is_valid, total_rows, missing_primary, warnings)
        except Exception as e:
            logger.error(f"Validation error: {e}")
            return (False, 0, 0, [str(e)])
