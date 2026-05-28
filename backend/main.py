"""
FastAPI 主应用程序
跑批平台 API 服务入口
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
import logging
import sys
import os

# 添加项目根目录到路径
sys.path.insert(0, os.path.dirname(__file__))

from api.routes import router as task_router

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# 创建 FastAPI 应用
app = FastAPI(
    title="跑批平台 API",
    description="统一的批处理和模型评估平台",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json"
)

# 配置 CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 生产环境应该配置具体的源
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 包含路由
app.include_router(task_router)

# 提供前端静态文件
# uvicorn 从 backend/ 目录启动，直接用相对路径 "frontend/"
from fastapi.responses import HTMLResponse

_FRONTEND_INDEX = os.path.join(os.getcwd(), "frontend", "index.html")
logger.info(f"Frontend index.html: {_FRONTEND_INDEX}, exists: {os.path.exists(_FRONTEND_INDEX)}")

if os.path.isdir(os.path.join(os.getcwd(), "frontend")):
    app.mount("/static", StaticFiles(directory="frontend"), name="static")


@app.get("/")
async def root():
    """返回前端页面"""
    try:
        with open(_FRONTEND_INDEX, encoding="utf-8") as f:
            html_content = f.read()
        return HTMLResponse(content=html_content)
    except Exception as e:
        logger.error(f"Cannot read frontend: {e}")
        return JSONResponse(content={"name": "跑批平台 API", "version": "1.0.0", "docs": "/docs"})


@app.get("/health")
async def health():
    """健康检查"""
    return {
        "status": "healthy",
        "service": "batch-processing-api"
    }


# 注：移除了全局异常处理器，让 CORSMiddleware 能够正常处理错误响应
# 各个路由内部自行处理异常并返回带 CORS 头的响应


if __name__ == "__main__":
    import uvicorn

    logger.info("Starting batch processing API...")
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    )
