import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.config import settings
from app.db import clear_history, get_history
from app.pipeline import answer_query, stream_query
from app.retriever import CollectionError, retrieve_with_details
from app.timing import start_collect, stop_collect
from common.logging_config import (
    RequestContextMiddleware,
    log_event,
    set_session_id,
    setup_logging,
)

setup_logging("algorithm")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    log_event("service_start", message="algorithm 服务启动", service="algorithm")
    yield
    log_event("service_stop", message="algorithm 服务停止", service="algorithm")


app = FastAPI(title="EduRAG Algorithm", version="0.1.0", lifespan=lifespan)
app.add_middleware(RequestContextMiddleware)
# 本地静态测试页（frontend/，http://localhost:5173）跨域调用
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)


class QueryRequest(BaseModel):
    query: str
    source_filter: Optional[str] = None
    session_id: Optional[str] = None


class RetrieveRequest(BaseModel):
    query: str
    collection: Optional[str] = None
    source_filter: Optional[str] = None
    top_k: Optional[int] = Field(default=None, ge=1, le=100)
    top_n: Optional[int] = Field(default=None, ge=1, le=100)
    with_rerank: bool = True


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "algorithm"}


@app.get("/info")
def info() -> dict[str, str]:
    return {
        "llm_model": settings.deepseek_model,
        "embedding_model": settings.bge_m3_model,
        "reranker_model": settings.bge_reranker_model_path,
        "milvus": f"{settings.milvus_host}:{settings.milvus_port}",
        "redis": f"{settings.redis_host}:{settings.redis_port}",
        "mysql": f"{settings.mysql_host}:{settings.mysql_port}",
    }


@app.post("/api/query")
def api_query(req: QueryRequest) -> dict:
    """非流式问答：greeting / faq / rag。"""
    return answer_query(req.query, source_filter=req.source_filter, session_id=req.session_id)


@app.post("/api/retrieve")
def api_retrieve(req: RetrieveRequest) -> dict:
    """混合检索测试接口：返回 collection 中所有非向量字段 + similarity + timings。"""
    timings, token = start_collect()
    collection_name = req.collection or settings.milvus_docs_collection
    start = time.perf_counter()
    try:
        result, detail = retrieve_with_details(
            req.query,
            source_filter=req.source_filter,
            top_k=req.top_k,
            top_n=req.top_n,
            collection=collection_name,
            with_rerank=req.with_rerank,
        )
        retrieval_time = round(time.perf_counter() - start, 3)
        detail["timings"]["total"] = retrieval_time
        result["retrieval_time"] = retrieval_time
        result["timings"] = list(timings)
        log_event(
            "retrieval",
            message=(
                f"retrieval collection={collection_name} "
                f"hits={len(result['hits'])} docs={len(result['docs'])} time={retrieval_time:.3f}s"
            ),
            **detail,
        )
        return result
    except CollectionError as e:
        log_event(
            "error",
            message=f"error retrieve: {e}",
            level=logging.WARNING,
            operation="retrieve",
            collection=collection_name,
            question=req.query,
            error=str(e),
        )
        raise HTTPException(status_code=e.status_code, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        log_event(
            "error",
            message=f"error retrieve: {e}",
            level=logging.ERROR,
            operation="retrieve",
            collection=collection_name,
            question=req.query,
            error=str(e),
            exc_info=True,
        )
        raise HTTPException(status_code=500, detail=f"retrieve failed: {e}") from e
    finally:
        stop_collect(token)


@app.post("/api/stream")
async def api_stream(req: QueryRequest) -> StreamingResponse:
    """流式问答（SSE）：每个事件一行 `data: {json}`，end 事件里带 timings。"""
    timings, _token = start_collect()
    session_id = req.session_id or str(uuid.uuid4())
    # 在异步上下文里设置 session_id：后续同步生成器在线程池中每次迭代都能继承
    # request_id 已由 RequestContextMiddleware 在本异步上下文设置，同样会被继承
    set_session_id(session_id)

    def event_gen():
        for event in stream_query(req.query, source_filter=req.source_filter, session_id=session_id):
            if event.get("type") == "end":
                event["timings"] = list(timings)
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@app.get("/api/history/{session_id}")
def api_history(session_id: str) -> dict:
    return {"session_id": session_id, "history": get_history(session_id, limit=5)}


@app.delete("/api/history/{session_id}")
def api_clear_history(session_id: str) -> dict:
    clear_history(session_id)
    return {"status": "success", "session_id": session_id}
