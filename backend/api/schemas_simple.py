"""
简化版 API 数据模型
"""

from pydantic import BaseModel, Field
from typing import Dict, Any, List, Optional, Literal
from datetime import datetime


# ==================== 请求模型 ====================

class DataConfig(BaseModel):
    file_path: str
    file_format: str = "excel"
    data_type: str
    columns: Dict[str, Any]


class ReferenceConfig(BaseModel):
    type: str
    column: Optional[str] = None
    file: Optional[str] = None
    max_score: Optional[float] = None


class OutputConfig(BaseModel):
    format: str
    mode: str = "single"
    array_match_key: Optional[str] = None


class ModelConfigWithApiKey(BaseModel):
    provider: str
    model_name: str
    api_key: str
    api_endpoint: Optional[str] = None
    temperature: float = 0
    max_tokens: int = 1024


class ExecutionConfig(BaseModel):
    max_rows: Optional[int] = None
    concurrency: int = 8
    skip_completed: bool = True


class TaskRequest(BaseModel):
    task_name: str
    subject: str
    task_type: str
    description: str
    data: DataConfig
    reference: ReferenceConfig
    output: OutputConfig
    model_settings: ModelConfigWithApiKey
    execution: ExecutionConfig
    validate_with_sample: bool = True
    grade: Optional[str] = None
    owner: Optional[str] = None


# ==================== 响应模型 ====================

class UnderstoodConfig(BaseModel):
    adapter: str
    prompt_template: str
    evaluator: str
    output_parser: str


class ModelValidation(BaseModel):
    provider: str
    model_name: str
    api_key_valid: bool
    model_available: bool
    error_message: Optional[str] = None
    estimated_cost_per_1000_rows: Optional[str] = None


class SampleOutput(BaseModel):
    input: str
    output: Dict[str, Any]
    latency_ms: int
    error: Optional[str] = None


class SampleValidation(BaseModel):
    rows_tested: int
    success_count: int
    success_rate: float
    sample_outputs: List[SampleOutput]
    warnings: List[str] = []


class DataValidation(BaseModel):
    rows: int
    has_images: bool
    image_coverage: float
    missing_ground_truth: int
    warnings: List[str] = []


class ClarifiedTask(BaseModel):
    """模型对任务的理解和建议"""
    understood_task: str = ""
    task_type: str = ""
    output_format: str = ""
    field_mapping: Dict[str, Any] = {}
    suggested_prompt: str = ""
    clarifying_questions: List[str] = []
    confidence: float = 0.0


class TaskResponse(BaseModel):
    status: str
    task_id: Optional[str] = None
    understood_config: Optional[UnderstoodConfig] = None
    model_validation: Optional[ModelValidation] = None
    sample_validation: Optional[SampleValidation] = None
    data_validation: Optional[DataValidation] = None
    clarified_task: Optional[ClarifiedTask] = None
    data_preview: Optional[List[Dict[str, Any]]] = None
    message: Optional[str] = None


class ConfirmRequest(BaseModel):
    """用户确认 clarify 结果后提交"""
    task_id: str
    confirmed_field_mapping: Dict[str, Any]
    confirmed_prompt: str
    confirmed_task_type: str
    confirmed_output_format: str
    user_answers: Dict[str, str] = {}  # 用户对 clarifying_questions 的回答


class ConfirmResponse(BaseModel):
    status: str
    task_id: str
    message: str = ""


class SampleRequest(BaseModel):
    """跑单元测试"""
    task_id: str
    api_key: str
    rows: int = 5


class SampleResponse(BaseModel):
    status: str
    rows_tested: int
    success_count: int
    success_rate: float
    sample_outputs: List[SampleOutput]
    warnings: List[str] = []
    message: str = ""


class SubmitTaskRequest(BaseModel):
    task_id: str
    model_settings: ModelConfigWithApiKey
    execute_now: bool = True
    async_mode: bool = False


class Progress(BaseModel):
    total_rows: int
    completed: int
    in_progress: int
    failed: int
    percentage: float


class SubmitTaskResponse(BaseModel):
    run_id: str
    status: str
    progress: Progress
    websocket_url: Optional[str] = None


class ClassMetrics(BaseModel):
    accuracy: float
    precision: Optional[float] = None
    recall: Optional[float] = None
    f1: Optional[float] = None
    count: int


class Metrics(BaseModel):
    accuracy: float
    precision: Optional[float] = None
    recall: Optional[float] = None
    f1: Optional[float] = None
    per_class: Optional[Dict[str, ClassMetrics]] = None
    confusion_matrix: Optional[Dict[str, Dict[str, int]]] = None
    timestamp: datetime = None

    class Config:
        arbitrary_types_allowed = True

    def __init__(self, **data):
        if 'timestamp' not in data or data['timestamp'] is None:
            data['timestamp'] = datetime.now()
        super().__init__(**data)


class RunResults(BaseModel):
    run_id: str
    status: str
    metrics: Optional[Metrics] = None
    output_file: str
    report_html: Optional[str] = None
    error_message: Optional[str] = None
    completed_at: Optional[datetime] = None
