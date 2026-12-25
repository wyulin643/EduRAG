"""rerank 服务（FastAPI，默认 8004）的 HTTP 客户端。"""

from __future__ import annotations

import threading

import httpx

from common.logging_config import request_id_headers
from common.settings import settings

_client: httpx.Client | None = None
_lock = threading.Lock()


def _get_client() -> httpx.Client:
    global _client
    if _client is None:
        with _lock:
            if _client is None:
                _client = httpx.Client(
                    base_url=settings.rerank_base_url,
                    timeout=settings.rerank_timeout,
                    trust_env=False,
                )
    return _client


def rerank_texts(
    query: str, documents: list[str], top_n: int | None = None
) -> list[tuple[int, float]]:
    """对 documents 打分，返回按分数降序的 [(原下标, 分数), ...]。"""
    if not documents:
        return []
    payload: dict = {"query": query, "documents": documents}
    if top_n is not None:
        payload["top_n"] = top_n
    try:
        resp = _get_client().post("/rerank", json=payload, headers=request_id_headers())
        resp.raise_for_status()
    except httpx.HTTPError as e:
        raise RuntimeError(
            f"调用 rerank 服务失败 ({settings.rerank_base_url}): {e}"
        ) from e
    data = resp.json()
    return [(int(item["index"]), float(item["score"])) for item in data["results"]]
