"""bge-reranker-large 重排（通过独立 rerank 服务 HTTP 调用）。"""

from __future__ import annotations

from app.config import settings  # noqa: F401  (导入即把项目根加入 sys.path)
from app.timing import timed
from common.rerank_client import rerank_texts


@timed("rerank")
def rerank(query: str, docs: list[dict], text_key: str = "text", top_n: int | None = None) -> list[tuple[dict, float]]:
    """对 (query, doc[text_key]) 打分并按分数降序返回 [(doc, score), ...]。"""
    if not docs:
        return []
    texts = [d.get(text_key, "") or "" for d in docs]
    results = rerank_texts(query, texts, top_n=top_n)
    return [(docs[i], score) for i, score in results]
