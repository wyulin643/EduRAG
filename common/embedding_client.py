"""embedding 服务（FastAPI，默认 8003）的 HTTP 客户端。

服务返回 dense（1024 维）+ sparse（JSON 里 key 为字符串的 {token_id: weight}）；
本客户端把 sparse 的 key 转回 int，供 Milvus SPARSE_FLOAT_VECTOR 使用。
"""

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
                    base_url=settings.embedding_base_url,
                    timeout=settings.embedding_timeout,
                    trust_env=False,
                )
    return _client


def embed_texts(
    texts: list[str], batch_size: int = 32
) -> tuple[list[list[float]], list[dict[int, float]]]:
    """批量编码文本，返回 (dense 列表, sparse 列表)，顺序与入参一致。"""
    if not texts:
        return [], []

    all_dense: list[list[float]] = []
    all_sparse: list[dict[int, float]] = []
    bs = max(1, batch_size)
    for start in range(0, len(texts), bs):
        batch = texts[start : start + bs]
        try:
            resp = _get_client().post("/embed", json={"texts": batch}, headers=request_id_headers())
            resp.raise_for_status()
        except httpx.HTTPError as e:
            raise RuntimeError(
                f"调用 embedding 服务失败 ({settings.embedding_base_url}): {e}"
            ) from e
        data = resp.json()
        all_dense.extend([[float(x) for x in row] for row in data["dense"]])
        all_sparse.extend(
            [{int(k): float(v) for k, v in item.items()} for item in data["sparse"]]
        )
    return all_dense, all_sparse
