from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import settings
from common.logging_config import RequestContextMiddleware, log_event, setup_logging

setup_logging("backend")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    log_event("service_start", message="backend 服务启动")
    yield
    log_event("service_stop", message="backend 服务停止")


app = FastAPI(title="EduRAG Backend", version="0.1.0", lifespan=lifespan)
app.add_middleware(RequestContextMiddleware)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "backend"}


@app.get("/info")
def info() -> dict[str, str]:
    return {
        "llm_model": settings.deepseek_model,
        "embedding_model": settings.bge_m3_model,
        "milvus": f"{settings.milvus_host}:{settings.milvus_port}",
        "redis": f"{settings.redis_host}:{settings.redis_port}",
    }
