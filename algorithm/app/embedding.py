"""bge-m3 查询编码（dense + sparse，通过独立 embedding 服务 HTTP 调用）。"""

from __future__ import annotations

from app.config import settings  # noqa: F401  (导入即把项目根加入 sys.path)
from app.timing import timed
from common.embedding_client import embed_texts


@timed("embed_query")
def embed_query(text: str) -> tuple[list[float], dict[int, float]]:
    """返回 (dense 1024 维 list, sparse {token_id: weight} 字典)。"""
    dense, sparse = embed_texts([text])
    return dense[0], sparse[0]
