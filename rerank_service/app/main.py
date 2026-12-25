"""bge-reranker-large 重排服务（FastAPI，默认端口 8004）。

- GET  /health  健康检查（模型是否已加载、运行设备）
- POST /rerank  入参 {"query": "...", "documents": ["...", ...], "top_n": 2}
                返回 {"results": [{"index": 原下标, "score": 分数}, ...], ...}（按分数降序）
"""

from __future__ import annotations

import logging
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.config import settings
from common.logging_config import RequestContextMiddleware, log_event, setup_logging

setup_logging("rerank")

_reranker = None
_device: str | None = None
_init_lock = threading.Lock()
_predict_lock = threading.Lock()  # CrossEncoder 非线程安全，串行推理


def _load_model():
    global _reranker, _device
    if _reranker is None:
        with _init_lock:
            if _reranker is None:
                import torch
                from sentence_transformers import CrossEncoder

                t0 = time.perf_counter()
                device = "cuda" if torch.cuda.is_available() else "cpu"
                kwargs: dict = {"device": device, "max_length": 512}
                if device == "cuda":
                    kwargs["automodel_args"] = {"torch_dtype": torch.float16}
                model = CrossEncoder(settings.bge_reranker_model_path, **kwargs)
                model.predict([["预热", "预热文档"]], show_progress_bar=False)
                _device = device
                _reranker = model
                load_seconds = round(time.perf_counter() - t0, 2)
                log_event(
                    "model_loaded",
                    message=(
                        f"bge-reranker-large 加载并预热完成: {settings.bge_reranker_model_path} "
                        f"(device={device}, {load_seconds}s)"
                    ),
                    model_path=settings.bge_reranker_model_path,
                    device=device,
                    load_seconds=load_seconds,
                )
    return _reranker


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _load_model()
    log_event(
        "service_start",
        message="rerank 服务启动",
        model_path=settings.bge_reranker_model_path,
        device=_device,
    )
    yield
    log_event("service_stop", message="rerank 服务停止")


app = FastAPI(title="EduRAG Rerank Service", version="0.1.0", lifespan=lifespan)
app.add_middleware(RequestContextMiddleware)


class RerankRequest(BaseModel):
    query: str
    documents: list[str]
    top_n: int | None = Field(default=None, ge=1)


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "service": "rerank",
        "model_path": settings.bge_reranker_model_path,
        "device": _device,
        "loaded": _reranker is not None,
    }


@app.post("/rerank")
def rerank(req: RerankRequest) -> dict:
    t0 = time.perf_counter()
    if not req.documents:
        log_event("rerank_request", message="rerank 0 docs", query=req.query, doc_count=0, top_n=req.top_n, returned=0, elapsed=0.0, results=[])
        return {"results": [], "count": 0, "elapsed": 0.0}
    try:
        import numpy as np

        model = _load_model()
        pairs = [[req.query, doc] for doc in req.documents]
        with _predict_lock:
            scores = np.asarray(model.predict(pairs, show_progress_bar=False)).reshape(-1)
        scored = sorted(
            ((i, float(s)) for i, s in enumerate(scores)), key=lambda x: x[1], reverse=True
        )
        if req.top_n is not None:
            scored = scored[: req.top_n]
    except Exception as e:  # noqa: BLE001
        log_event(
            "rerank_error",
            message=f"rerank_error: {e}",
            level=logging.ERROR,
            error=str(e),
            query=req.query,
            doc_count=len(req.documents),
            exc_info=True,
        )
        raise HTTPException(status_code=500, detail=f"rerank failed: {e}") from e
    elapsed = round(time.perf_counter() - t0, 4)
    results = [{"index": i, "score": round(s, 6)} for i, s in scored]
    log_event(
        "rerank_request",
        message=f"rerank {len(req.documents)} docs -> {len(scored)} in {elapsed}s",
        query=req.query,
        doc_count=len(req.documents),
        top_n=req.top_n,
        returned=len(results),
        elapsed=elapsed,
        results=results,
        doc_previews=[d[:100] for d in req.documents],
    )
    return {"results": results, "count": len(results), "elapsed": elapsed}
