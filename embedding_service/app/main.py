"""bge-m3 embedding 服务（FastAPI，默认端口 8003）：一次返回 dense + sparse。

- GET  /health  健康检查（模型是否已加载、运行设备）
- POST /embed   入参 {"texts": ["...", ...]}，返回 dense（1024 维）与 sparse（{token_id: weight}）
  JSON 对象的 key 只能是字符串，sparse 的 token_id 在 JSON 里是字符串，客户端需转回 int。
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

setup_logging("embedding")

_ef = None
_device: str | None = None
_init_lock = threading.Lock()
_encode_lock = threading.Lock()  # BGEM3EmbeddingFunction 非线程安全，串行调用


def _load_model():
    global _ef, _device
    if _ef is None:
        with _init_lock:
            if _ef is None:
                import torch
                from milvus_model.hybrid import BGEM3EmbeddingFunction

                t0 = time.perf_counter()
                device = "cuda" if torch.cuda.is_available() else "cpu"
                ef = BGEM3EmbeddingFunction(
                    model_name_or_path=settings.bge_m3_model_path,
                    use_fp16=(device == "cuda"),
                    device=device,
                )
                ef(["预热"])  # 触发一次前向，避免首个请求额外耗时
                _device = device
                _ef = ef
                load_seconds = round(time.perf_counter() - t0, 2)
                log_event(
                    "model_loaded",
                    message=(
                        f"bge-m3 加载并预热完成: {settings.bge_m3_model_path} "
                        f"(device={device}, {load_seconds}s)"
                    ),
                    model=settings.bge_m3_model,
                    model_path=settings.bge_m3_model_path,
                    device=device,
                    load_seconds=load_seconds,
                )
    return _ef


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _load_model()
    log_event(
        "service_start",
        message="embedding 服务启动",
        model=settings.bge_m3_model,
        model_path=settings.bge_m3_model_path,
        device=_device,
    )
    yield
    log_event("service_stop", message="embedding 服务停止")


app = FastAPI(title="EduRAG Embedding Service", version="0.1.0", lifespan=lifespan)
app.add_middleware(RequestContextMiddleware)


class EmbedRequest(BaseModel):
    texts: list[str] = Field(..., min_length=1)


def _encode(texts: list[str]) -> tuple[list[list[float]], list[dict[int, float]]]:
    ef = _load_model()
    with _encode_lock:
        emb = ef(texts)
    dense = [[float(x) for x in row] for row in emb["dense"]]
    sparse_mat = emb["sparse"]
    sparse: list[dict[int, float]] = []
    for i in range(len(texts)):
        row = sparse_mat[[i]]
        sparse.append({int(idx): float(val) for idx, val in zip(row.indices, row.data)})
    return dense, sparse


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "service": "embedding",
        "model": settings.bge_m3_model,
        "model_path": settings.bge_m3_model_path,
        "device": _device,
        "loaded": _ef is not None,
    }


@app.post("/embed")
def embed(req: EmbedRequest) -> dict:
    t0 = time.perf_counter()
    try:
        dense, sparse = _encode(req.texts)
    except Exception as e:  # noqa: BLE001
        log_event(
            "embed_error",
            message=f"embed_error: {e}",
            level=logging.ERROR,
            error=str(e),
            count=len(req.texts),
            exc_info=True,
        )
        raise HTTPException(status_code=500, detail=f"embedding failed: {e}") from e
    elapsed = round(time.perf_counter() - t0, 4)
    log_event(
        "embed_request",
        message=f"embed {len(req.texts)} texts in {elapsed}s",
        count=len(req.texts),
        elapsed=elapsed,
        preview=req.texts[0][:120],
        text_chars=[len(t) for t in req.texts],
    )
    return {"dense": dense, "sparse": sparse, "count": len(req.texts), "elapsed": elapsed}
