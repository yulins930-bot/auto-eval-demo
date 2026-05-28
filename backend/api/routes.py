"""
FastAPI 路由 - 定义 /api/tasks/* 端点
"""

from fastapi import APIRouter, HTTPException, status
from typing import Dict, Any, List, Optional
import uuid
from datetime import datetime

from .schemas_simple import (
    TaskRequest, TaskResponse, UnderstoodConfig, ModelValidation, DataValidation,
    SampleValidation, SampleOutput, ClarifiedTask,
    ConfirmRequest, ConfirmResponse, SampleRequest, SampleResponse,
    SubmitTaskRequest, SubmitTaskResponse, Progress,
    RunResults, Metrics
)
import sys
import os

# 添加后端目录到路径
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from prompts.renderer import PromptRenderer
from models.factory import ModelFactory
import asyncio
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/tasks", tags=["tasks"])

# 临时存储（生产环境应使用数据库）
task_store: Dict[str, Dict[str, Any]] = {}
run_store: Dict[str, Dict[str, Any]] = {}


@router.post("/understand", response_model=TaskResponse)
async def understand_task(request: TaskRequest) -> TaskResponse:
    """
    Step 1：模型驱动的任务澄清。
      - 验证 API Key
      - 读数据文件头部 + 前 3 行
      - 让模型读 [用户任务描述 + 列名 + 样本数据]，返回它的理解 + 字段映射建议 + prompt 草稿 + 待澄清问题
      - 用户在前端 review 后，调 /confirm 锁定配置；不在这一步直接进入跑批
    """
    try:
        # 1. 真实验证 API Key
        model_validation = await _validate_api_key_async(
            request.model_settings.provider,
            request.model_settings.model_name,
            request.model_settings.api_key
        )
        if not model_validation.api_key_valid:
            return TaskResponse(
                status="error",
                model_validation=model_validation,
                message=f"API Key 验证失败：{model_validation.error_message}"
            )

        # 2. 真实读取数据文件，拿到列名 + 前 3 行
        if not os.path.exists(request.data.file_path):
            return TaskResponse(
                status="error",
                message=f"数据文件不存在：{request.data.file_path}"
            )

        preview_rows, columns_list, total_rows = _read_data_preview(
            request.data.file_path, sample_count=3
        )
        if not columns_list:
            return TaskResponse(
                status="error",
                message="数据文件为空或无法读取列名"
            )

        data_validation = DataValidation(
            rows=total_rows,
            has_images=request.data.data_type != "text_only",
            image_coverage=1.0,
            missing_ground_truth=0,
            warnings=[]
        )

        # 3. 让模型理解任务（这是真正的"澄清"）
        clarified = await _clarify_task_with_model(
            request, preview_rows, columns_list
        )

        # 4. 生成 Task ID 并保存当前状态
        task_id = f"T_{uuid.uuid4().hex[:8]}_{datetime.now().strftime('%Y%m%d')}"
        request_dict = request.dict()
        if "model_settings" in request_dict and isinstance(request_dict["model_settings"], dict):
            request_dict["model_settings"]["api_key"] = "***MASKED***"
        task_store[task_id] = {
            "request": request_dict,
            "created_at": datetime.now().isoformat(),
            "status": "clarifying",  # 状态：等用户确认
            "clarified": clarified.dict() if clarified else None,
            "columns_list": columns_list,
            "preview_rows": preview_rows,
        }

        return TaskResponse(
            status="clarifying",
            task_id=task_id,
            model_validation=model_validation,
            data_validation=data_validation,
            clarified_task=clarified,
            data_preview=preview_rows,
            message="请审阅模型的任务理解，确认或修改后调用 /confirm"
        )

    except Exception as e:
        import traceback
        traceback.print_exc()
        return TaskResponse(
            status="error",
            message=f"任务理解失败: {type(e).__name__}: {str(e)}"
        )


@router.post("/confirm", response_model=ConfirmResponse)
async def confirm_task(request: ConfirmRequest) -> ConfirmResponse:
    """
    Step 2：用户审阅并确认（或修改）模型的任务理解后调用。
    把最终配置锁定到 task_store，状态置为 confirmed，之后才能跑单元测试/全量。
    """
    if request.task_id not in task_store:
        raise HTTPException(status_code=404, detail=f"Task not found: {request.task_id}")

    task = task_store[request.task_id]
    task["confirmed_field_mapping"] = request.confirmed_field_mapping
    task["confirmed_prompt"] = request.confirmed_prompt
    task["confirmed_task_type"] = request.confirmed_task_type
    task["confirmed_output_format"] = request.confirmed_output_format
    task["user_answers"] = request.user_answers
    task["status"] = "confirmed"

    # 把用户确认的字段映射写回 request 里的 columns（以便后续 sample/batch 使用）
    task["request"]["data"]["columns"] = request.confirmed_field_mapping
    task["request"]["task_type"] = request.confirmed_task_type
    task["request"]["output"]["format"] = request.confirmed_output_format

    return ConfirmResponse(
        status="confirmed",
        task_id=request.task_id,
        message="配置已确认，可以调用 /run_sample 跑单元测试"
    )


@router.post("/run_sample", response_model=SampleResponse)
async def run_sample(request: SampleRequest) -> SampleResponse:
    """
    Step 3：单元测试（小批量）。基于确认后的配置 + 用户 prompt 跑前 N 行。
    """
    if request.task_id not in task_store:
        raise HTTPException(status_code=404, detail=f"Task not found: {request.task_id}")

    task = task_store[request.task_id]
    if task.get("status") not in ("confirmed", "sample_tested"):
        raise HTTPException(
            status_code=400,
            detail=f"Task 状态为 {task.get('status')}，需要先 /confirm"
        )

    # 重建 TaskRequest 并注入真实 API Key
    request_dict = dict(task["request"])
    request_dict["model_settings"]["api_key"] = request.api_key
    full_task_request = TaskRequest(**request_dict)

    # 用用户确认的 prompt 直接渲染（不再走 PromptMapper）
    confirmed_prompt = task.get("confirmed_prompt", "")
    sample_result = await _run_sample_with_custom_prompt(
        full_task_request, confirmed_prompt, max_rows=request.rows
    )

    task["status"] = "sample_tested"
    task["last_sample"] = sample_result.dict()

    return SampleResponse(
        status="ok",
        rows_tested=sample_result.rows_tested,
        success_count=sample_result.success_count,
        success_rate=sample_result.success_rate,
        sample_outputs=sample_result.sample_outputs,
        warnings=sample_result.warnings,
        message="单元测试完成，请审阅结果。若 OK 调 /submit 跑全量"
    )


@router.post("/submit", response_model=SubmitTaskResponse)
async def submit_task(request: SubmitTaskRequest) -> SubmitTaskResponse:
    """
    提交任务开始运行

    用户再次提供 API Key，平台验证后启动后台任务
    """
    try:
        # 1. 验证 task_id 是否存在
        if request.task_id not in task_store:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Task not found: {request.task_id}"
            )

        # 2. 验证 API Key（再次验证）
        model_validation = await _validate_api_key_async(
            request.model_settings.provider,
            request.model_settings.model_name,
            request.model_settings.api_key
        )

        if not model_validation.api_key_valid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"API Key validation failed: {model_validation.error_message}"
            )

        # 3. 创建 run_id
        run_id = f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"

        # 4. 重建 TaskRequest（从 task_store 拿出原始配置，注入用户的真实 API Key）
        original_request_dict = task_store[request.task_id]["request"]
        original_request_dict["model_settings"]["api_key"] = request.model_settings.api_key
        original_request_dict["model_settings"]["provider"] = request.model_settings.provider
        original_request_dict["model_settings"]["model_name"] = request.model_settings.model_name
        full_task_request = TaskRequest(**original_request_dict)

        # 5. 加载数据用于初始化进度
        adapter = _get_adapter(full_task_request)
        total_data = adapter.load_data(max_rows=full_task_request.execution.max_rows)
        total_rows = len(total_data)

        progress = Progress(
            total_rows=total_rows,
            completed=0,
            in_progress=0,
            failed=0,
            percentage=0.0
        )

        # 6. 保存运行信息（不保存 API Key！）
        run_store[run_id] = {
            "task_id": request.task_id,
            "provider": request.model_settings.provider,
            "model_name": request.model_settings.model_name,
            "status": "running",
            "progress": progress.dict(),
            "created_at": datetime.now().isoformat(),
            "results_rows": [],  # 每行的 input/output/ground_truth/correct
        }

        # 7. 启动后台批处理（用用户确认的 prompt；API Key 仅在闭包中）
        confirmed_prompt = task_store[request.task_id].get("confirmed_prompt", "")
        asyncio.create_task(_run_batch(run_id, full_task_request, total_data, confirmed_prompt))

        # 8. 返回运行信息
        return SubmitTaskResponse(
            run_id=run_id,
            status="running",
            progress=progress,
            websocket_url=None
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error submitting task: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to submit task"
        )


@router.get("/runs/{run_id}/results", response_model=RunResults)
async def get_results(run_id: str) -> RunResults:
    """查看运行结果：进行中返回进度；完成则返回真实指标"""
    if run_id not in run_store:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run not found: {run_id}"
        )

    run_info = run_store[run_id]
    output_file = run_info.get("output_file") or f"outputs/{run_id}/graded.xlsx"

    if run_info["status"] == "running":
        return RunResults(run_id=run_id, status="running", output_file=output_file, metrics=None)

    if run_info["status"] == "completed":
        rows = run_info.get("results_rows", [])
        metrics = _compute_metrics(rows)
        return RunResults(
            run_id=run_id, status="completed", metrics=metrics,
            output_file=output_file, completed_at=datetime.now()
        )

    return RunResults(
        run_id=run_id, status="failed", output_file=output_file,
        error_message=run_info.get("error")
    )


# ==================== 真实跑批后台任务 ====================

async def _run_batch(
    run_id: str,
    task_request: TaskRequest,
    data: List[Dict[str, Any]],
    confirmed_prompt: str = ""
) -> None:
    """
    后台真实跑批：用用户确认的 prompt（来自 /confirm）渲染并调模型。
    """
    import os
    import openpyxl
    import jinja2

    run_info = run_store[run_id]
    try:
        client = ModelFactory.create_client(
            task_request.model_settings.provider,
            task_request.model_settings.api_key,
            task_request.model_settings.api_endpoint
        )
        env = jinja2.Environment(trim_blocks=True, lstrip_blocks=True)
        compiled = env.from_string(confirmed_prompt) if confirmed_prompt else None

        gt_col = task_request.data.columns.get("ground_truth")
        results_rows: List[Dict[str, Any]] = []

        for idx, row in enumerate(data):
            run_info["progress"]["in_progress"] = 1
            try:
                tmpl_vars = _build_template_vars(row, task_request, "_custom_")
                for k, v in row.items():
                    tmpl_vars.setdefault(str(k), "" if v is None else str(v))
                if compiled is None:
                    raise ValueError("没有可用的 prompt，请先 /confirm")
                prompt = compiled.render(**tmpl_vars)
                raw = await client.generate(
                    prompt,
                    temperature=task_request.model_settings.temperature,
                    max_tokens=task_request.model_settings.max_tokens,
                    model_name=task_request.model_settings.model_name,
                )
                parsed = _parse_model_output(raw)
                gt = row.get(gt_col) if gt_col else None
                predicted = parsed.get("judge") or parsed.get("score") or parsed.get("answer")
                results_rows.append({
                    **{k: row.get(k) for k in row.keys()},
                    "ai_output_raw": raw,
                    "ai_judge": predicted,
                    "ai_reason": parsed.get("reason", ""),
                    "ground_truth": gt,
                    "correct": (str(predicted) == str(gt)) if (predicted is not None and gt is not None) else None,
                })
                run_info["progress"]["completed"] += 1
            except Exception as e:
                import traceback
                traceback.print_exc()
                results_rows.append({
                    **{k: row.get(k) for k in row.keys()},
                    "ai_output_raw": "",
                    "error": str(e),
                })
                run_info["progress"]["failed"] += 1
            finally:
                run_info["progress"]["in_progress"] = 0
                done = run_info["progress"]["completed"] + run_info["progress"]["failed"]
                total = run_info["progress"]["total_rows"] or 1
                run_info["progress"]["percentage"] = round(done / total * 100, 1)

        # 写出 graded.xlsx
        out_dir = os.path.join(os.getcwd(), "outputs", run_id)
        os.makedirs(out_dir, exist_ok=True)
        out_path = os.path.join(out_dir, "graded.xlsx")
        if results_rows:
            wb = openpyxl.Workbook()
            ws = wb.active
            headers = list(results_rows[0].keys())
            ws.append(headers)
            for r in results_rows:
                ws.append([r.get(h) for h in headers])
            wb.save(out_path)

        run_info["results_rows"] = results_rows
        run_info["output_file"] = out_path
        run_info["status"] = "completed"

    except Exception as e:
        import traceback
        traceback.print_exc()
        run_info["status"] = "failed"
        run_info["error"] = f"{type(e).__name__}: {e}"


def _compute_metrics(results_rows: List[Dict[str, Any]]) -> Optional[Metrics]:
    """根据 results_rows 计算分类指标"""
    if not results_rows:
        return None
    # 只统计有 ground_truth 的行
    valid = [r for r in results_rows if r.get("ground_truth") is not None and r.get("ai_judge") is not None]
    if not valid:
        return Metrics(accuracy=0.0, per_class=None)

    correct = sum(1 for r in valid if r.get("correct") is True)
    accuracy = correct / len(valid)

    # 按 ground_truth 分类统计
    from collections import defaultdict
    per_class_stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {"correct": 0, "count": 0})
    for r in valid:
        cls = str(r["ground_truth"])
        per_class_stats[cls]["count"] += 1
        if r.get("correct"):
            per_class_stats[cls]["correct"] += 1

    per_class = {}
    for cls, s in per_class_stats.items():
        per_class[cls] = {
            "accuracy": s["correct"] / s["count"] if s["count"] else 0.0,
            "count": s["count"],
        }

    return Metrics(accuracy=accuracy, per_class=per_class)


@router.get("/health")
async def health_check() -> Dict[str, str]:
    """健康检查"""
    return {"status": "ok", "message": "API is running"}


# ==================== 辅助函数 ====================

def _select_adapter(data_type: str) -> str:
    """根据数据类型选择 Adapter"""
    adapters_map = {
        "excel_embedded_image": "excel_embedded_image",
        "excel_url": "excel_url",
        "excel_url_with_prefix": "excel_url_with_prefix",
        "url_with_crop_coord": "url_with_crop_coord",
        "text_only": "text_only"
    }
    return adapters_map.get(data_type, "unknown")


def _select_evaluator(output_format: str) -> str:
    """根据输出格式选择 Evaluator"""
    evaluators_map = {
        "judge_abc": "classification",
        "score_4level": "classification",
        "score_numeric": "numeric",
        "score_essay": "essay",
        "per_point": "per_point",
        "verify_correct": "classification",
        "custom": "custom"
    }
    return evaluators_map.get(output_format, "unknown")


async def _validate_api_key_async(provider: str, model_name: str, api_key: str) -> ModelValidation:
    """
    异步验证用户提供的 API Key

    注意：API Key 不会被保存或记录，仅用于验证
    """
    try:
        # 使用 ModelFactory 创建客户端并验证 API Key
        client = ModelFactory.create_client(provider, api_key)

        # 异步验证
        is_valid = await client.validate_api_key()

        if not is_valid:
            return ModelValidation(
                provider=provider,
                model_name=model_name,
                api_key_valid=False,
                model_available=False,
                error_message="Invalid API Key or authentication failed"
            )

        # 获取成本估算
        estimated_cost = _estimate_cost(provider, model_name)

        return ModelValidation(
            provider=provider,
            model_name=model_name,
            api_key_valid=True,
            model_available=True,
            estimated_cost_per_1000_rows=estimated_cost
        )

    except Exception as e:
        logger.error(f"API Key validation error: {e}")
        return ModelValidation(
            provider=provider,
            model_name=model_name,
            api_key_valid=False,
            model_available=False,
            error_message=str(e)
        )


def _validate_api_key(provider: str, model_name: str, api_key: str) -> ModelValidation:
    """
    同步验证用户提供的 API Key（供非异步上下文使用）

    注意：API Key 不会被保存或记录，仅用于验证
    """
    try:
        # 使用 ModelFactory 创建客户端并验证 API Key
        client = ModelFactory.create_client(provider, api_key)

        # 运行异步验证
        is_valid = asyncio.run(client.validate_api_key())

        if not is_valid:
            return ModelValidation(
                provider=provider,
                model_name=model_name,
                api_key_valid=False,
                model_available=False,
                error_message="Invalid API Key or authentication failed"
            )

        # 获取成本估算
        estimated_cost = _estimate_cost(provider, model_name)

        return ModelValidation(
            provider=provider,
            model_name=model_name,
            api_key_valid=True,
            model_available=True,
            estimated_cost_per_1000_rows=estimated_cost
        )

    except Exception as e:
        logger.error(f"API Key validation error: {e}")
        return ModelValidation(
            provider=provider,
            model_name=model_name,
            api_key_valid=False,
            model_available=False,
            error_message=str(e)
        )


def _estimate_cost(provider: str, model_name: str) -> str:
    """
    估算调用成本
    """
    costs = {
        ("google", "gemini-3.0-flash"): "¥2.5",
        ("google", "gemini-3.0-pro"): "¥7.5",
        ("openai", "gpt-5.2"): "¥15.0",
        ("openai", "gpt-5.4-mini"): "¥6.0",
        ("doubao", "doubao-seed-2-0-pro"): "¥3.5",
        ("glm", "glm-4-flash"): "¥4.5",
    }
    return costs.get((provider, model_name), "未知")


def _get_adapter(request: TaskRequest):
    """根据 data_type 选择并实例化 adapter"""
    from adapters.excel_adapter import ExcelEmbeddedImageAdapter, ExcelUrlAdapter, TextOnlyAdapter
    adapter_map = {
        "excel_embedded_image": ExcelEmbeddedImageAdapter,
        "excel_url": ExcelUrlAdapter,
        "text_only": TextOnlyAdapter,
    }
    adapter_class = adapter_map.get(request.data.data_type, TextOnlyAdapter)
    return adapter_class(request.data.file_path, request.data.columns)


def _read_data_preview(file_path: str, sample_count: int = 3):
    """读取 Excel 列名 + 前 N 行 + 总行数（用于让模型理解数据结构）"""
    import openpyxl
    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)
    try:
        header_row = next(rows_iter)
    except StopIteration:
        return [], [], 0
    columns = [str(c) if c is not None else f"col_{i}" for i, c in enumerate(header_row)]
    preview = []
    for i, row in enumerate(rows_iter):
        if i >= sample_count:
            break
        preview.append({columns[j]: (str(v) if v is not None else "") for j, v in enumerate(row) if j < len(columns)})
    # 数总行数（包括之前已读的 preview 行）
    total = sample_count + sum(1 for _ in rows_iter) + (len(preview))
    # 上面计算不准；用 ws.max_row 兜底
    try:
        total = max(0, (ws.max_row or 0) - 1)
    except Exception:
        pass
    return preview, columns, total


async def _clarify_task_with_model(
    request: TaskRequest,
    preview_rows: List[Dict[str, Any]],
    columns_list: List[str],
) -> Optional[ClarifiedTask]:
    """让模型读 [描述 + 列名 + 样本数据]，返回结构化的任务理解"""
    import json
    try:
        renderer = PromptRenderer()
        prompt = renderer.render("clarify_task.j2", {
            "task_description": request.description or request.task_name or "(用户未提供任务描述)",
            "file_path": request.data.file_path,
            "columns_list": json.dumps(columns_list, ensure_ascii=False),
            "sample_count": len(preview_rows),
            "sample_rows_json": json.dumps(preview_rows, ensure_ascii=False, indent=2),
        })
        client = ModelFactory.create_client(
            request.model_settings.provider,
            request.model_settings.api_key,
            request.model_settings.api_endpoint,
        )
        raw = await client.generate(
            prompt,
            temperature=0.1,
            max_tokens=2048,
            model_name=request.model_settings.model_name,
        )
        parsed = _parse_model_output(raw)
        if "parse_error" in parsed:
            return ClarifiedTask(
                understood_task=f"(模型未返回标准 JSON：{parsed.get('parse_error')})",
                suggested_prompt=str(parsed.get("raw", ""))[:2000],
                confidence=0.0,
                clarifying_questions=["模型输出无法解析，请人工填写字段映射和 prompt"],
            )
        return ClarifiedTask(
            understood_task=parsed.get("understood_task", ""),
            task_type=parsed.get("task_type", ""),
            output_format=parsed.get("output_format", ""),
            field_mapping=parsed.get("field_mapping", {}) or {},
            suggested_prompt=parsed.get("suggested_prompt", ""),
            clarifying_questions=parsed.get("clarifying_questions", []) or [],
            confidence=float(parsed.get("confidence", 0.0) or 0.0),
        )
    except Exception as e:
        import traceback
        traceback.print_exc()
        return ClarifiedTask(
            understood_task=f"(澄清失败：{type(e).__name__}: {e})",
            confidence=0.0,
            clarifying_questions=["澄清过程出错，请人工填写"],
        )


async def _run_sample_with_custom_prompt(
    task_request: TaskRequest, prompt_template_text: str, max_rows: int = 5
) -> SampleValidation:
    """
    用 *用户确认的* prompt（直接渲染，不查 PromptMapper）跑前 N 行真数据。
    用户的 prompt 里用 {{ student_answer }}、{{ correct_answer }} 等 Jinja2 占位符。
    """
    import time, jinja2
    sample_outputs: List[SampleOutput] = []
    try:
        adapter = _get_adapter(task_request)
        data = adapter.load_data(max_rows=max_rows)
        if not data:
            return SampleValidation(
                rows_tested=0, success_count=0, success_rate=0.0,
                sample_outputs=[], warnings=["数据为空"]
            )
        env = jinja2.Environment(trim_blocks=True, lstrip_blocks=True)
        compiled = env.from_string(prompt_template_text)
        client = ModelFactory.create_client(
            task_request.model_settings.provider,
            task_request.model_settings.api_key,
            task_request.model_settings.api_endpoint,
        )
        for i, row in enumerate(data):
            try:
                start = time.time()
                tmpl_vars = _build_template_vars(row, task_request, "_custom_")
                # 也允许用户 prompt 里直接用列名作为变量
                for k, v in row.items():
                    tmpl_vars.setdefault(str(k), "" if v is None else str(v))
                rendered = compiled.render(**tmpl_vars)
                raw = await client.generate(
                    rendered,
                    temperature=task_request.model_settings.temperature,
                    max_tokens=task_request.model_settings.max_tokens,
                    model_name=task_request.model_settings.model_name,
                )
                latency_ms = int((time.time() - start) * 1000)
                parsed = _parse_model_output(raw)
                gt_col = task_request.data.columns.get("ground_truth")
                parsed["_ground_truth"] = row.get(gt_col) if gt_col else None
                parsed["_prompt"] = rendered[:800]
                sample_outputs.append(SampleOutput(
                    input=str(tmpl_vars), output=parsed, latency_ms=latency_ms
                ))
            except Exception as e:
                import traceback; traceback.print_exc()
                sample_outputs.append(SampleOutput(
                    input=str(row), output={}, latency_ms=0, error=str(e)
                ))
        success = sum(1 for s in sample_outputs if not s.error)
        return SampleValidation(
            rows_tested=len(data),
            success_count=success,
            success_rate=success / len(data) if data else 0.0,
            sample_outputs=sample_outputs,
            warnings=[]
        )
    except Exception as e:
        import traceback; traceback.print_exc()
        return SampleValidation(
            rows_tested=0, success_count=0, success_rate=0.0,
            sample_outputs=[], warnings=[f"运行失败: {e}"]
        )


def _real_data_validation(request: TaskRequest) -> Optional[DataValidation]:
    """真实读取数据文件，返回实际验证结果"""
    import os
    if not os.path.exists(request.data.file_path):
        return None
    try:
        adapter = _get_adapter(request)
        is_valid, total_rows, missing_primary, warnings = adapter.validate()
        return DataValidation(
            rows=total_rows,
            has_images=request.data.data_type != "text_only",
            image_coverage=1.0 - (missing_primary / total_rows if total_rows else 0.0),
            missing_ground_truth=0,  # adapter.validate 已经把缺失警告放进 warnings
            warnings=warnings or []
        )
    except Exception as e:
        return DataValidation(
            rows=0, has_images=False, image_coverage=0.0,
            missing_ground_truth=0,
            warnings=[f"数据读取失败: {type(e).__name__}: {e}"]
        )


def _build_template_vars(row: Dict[str, Any], request: TaskRequest, template_name: str) -> Dict[str, Any]:
    """
    将一行数据按 columns 映射到模板需要的变量。

    通用规则：
      - student_answer ← row[primary_content]
      - correct_answer ← row[context[0]] （如果模板需要 correct_answer 且未直接命中）
      - 其它上下文列原样带入（变量名 = 列名）
    """
    from prompts.renderer import PromptMapper

    cols = request.data.columns
    primary_col = cols.get("primary_content")
    context_cols = cols.get("context", []) or []

    required = set(PromptMapper.get_required_variables(template_name))
    vars_dict: Dict[str, Any] = {}

    if primary_col and primary_col in row:
        vars_dict["student_answer"] = str(row.get(primary_col, "") or "")

    if "correct_answer" in required and context_cols:
        first_ctx = context_cols[0]
        vars_dict["correct_answer"] = str(row.get(first_ctx, "") or "")

    # 把所有上下文列也按列名带入（兼容更复杂的模板）
    for ctx in context_cols:
        if ctx in row:
            vars_dict[ctx] = str(row[ctx] or "")

    return vars_dict


def _parse_model_output(raw_text: str) -> Dict[str, Any]:
    """从模型输出里抽取 JSON。容错处理 ```json ... ``` 包装。"""
    import json, re
    if not raw_text:
        return {"raw": "", "parse_error": "empty output"}
    text = raw_text.strip()
    # 去掉 ```json ... ``` 或 ``` ... ``` 包装
    fenced = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text)
    if fenced:
        text = fenced.group(1)
    else:
        # 否则尝试从第一个 { 到最后一个 } 截取
        first = text.find("{")
        last = text.rfind("}")
        if first >= 0 and last > first:
            text = text[first:last + 1]
    try:
        return json.loads(text)
    except Exception as e:
        return {"raw": raw_text, "parse_error": str(e)}


async def _validate_with_sample(
    request: TaskRequest,
    template: str,
    model_validation: ModelValidation
) -> SampleValidation:
    """
    用 5 行真实数据进行小样本测试：真实读取 → 真实渲染 → 真实调模型
    """
    import time
    sample_outputs: List[SampleOutput] = []
    try:
        adapter = _get_adapter(request)
        data = adapter.load_data(max_rows=5)
        if not data:
            return SampleValidation(
                rows_tested=0, success_count=0, success_rate=0.0,
                sample_outputs=[], warnings=["数据为空，未能加载任何行"]
            )

        client = ModelFactory.create_client(
            request.model_settings.provider,
            request.model_settings.api_key,
            request.model_settings.api_endpoint
        )
        renderer = PromptRenderer()

        for i, row in enumerate(data):
            try:
                start_time = time.time()
                tmpl_vars = _build_template_vars(row, request, template)
                prompt = renderer.render(template, tmpl_vars)
                raw_output = await client.generate(
                    prompt,
                    temperature=request.model_settings.temperature,
                    max_tokens=request.model_settings.max_tokens,
                    model_name=request.model_settings.model_name
                )
                latency_ms = int((time.time() - start_time) * 1000)
                parsed = _parse_model_output(raw_output)

                # 把 ground_truth 也带上方便用户对照
                gt_col = request.data.columns.get("ground_truth")
                gt_val = row.get(gt_col) if gt_col else None
                parsed["_ground_truth"] = gt_val

                sample_outputs.append(SampleOutput(
                    input=str(tmpl_vars),
                    output=parsed,
                    latency_ms=latency_ms
                ))
            except Exception as e:
                import traceback
                traceback.print_exc()
                sample_outputs.append(SampleOutput(
                    input=str(row), output={}, latency_ms=0, error=str(e)
                ))

        success_count = sum(1 for s in sample_outputs if not s.error)

        return SampleValidation(
            rows_tested=len(data),
            success_count=success_count,
            success_rate=success_count / len(data) if data else 0.0,
            sample_outputs=sample_outputs,
            warnings=[]
        )

    except Exception as e:
        logger.error(f"Sample validation error: {e}")
        return SampleValidation(
            rows_tested=0,
            success_count=0,
            success_rate=0.0,
            sample_outputs=[],
            warnings=[f"Sample validation failed: {str(e)}"]
        )
