"""知识库检索：Milvus 混合检索（dense+sparse）→ 按父块去重 → 回表取父块全文 → 重排。"""

from __future__ import annotations

import time

from pymilvus import AnnSearchRequest, DataType, WeightedRanker

from app.config import settings
from app.db import fetch_parents
from app.embedding import embed_query
from app.milvus_client import get_client
from app.reranker import rerank
from app.timing import timed

_VECTOR_TYPES = {
    getattr(DataType, name)
    for name in (
        "FLOAT_VECTOR",
        "SPARSE_FLOAT_VECTOR",
        "BINARY_VECTOR",
        "FLOAT16_VECTOR",
        "BFLOAT16_VECTOR",
        "INT8_VECTOR",
    )
    if hasattr(DataType, name)
}
_VECTOR_FIELD_NAMES = {"dense_vector", "sparse_vector"}
_REQUIRED_VECTOR_FIELDS = ("dense_vector", "sparse_vector")


class CollectionError(Exception):
    """collection 不存在或 schema 不满足混合检索要求。"""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def get_collection_scalar_fields(collection_name: str) -> list[str]:
    """校验 collection 可做 dense+sparse 混合检索，返回所有非向量字段名（按 schema 顺序）。"""
    client = get_client()
    if not client.has_collection(collection_name):
        raise CollectionError(f"collection not found: {collection_name}", status_code=404)

    desc = client.describe_collection(collection_name)
    fields = desc.get("fields") or []
    by_name = {f.get("name"): f for f in fields}

    missing = [name for name in _REQUIRED_VECTOR_FIELDS if name not in by_name]
    if missing:
        raise CollectionError(
            f"collection '{collection_name}' missing required vector fields: {missing}",
            status_code=400,
        )
    for name in _REQUIRED_VECTOR_FIELDS:
        if by_name[name].get("type") not in _VECTOR_TYPES:
            raise CollectionError(
                f"collection '{collection_name}' field '{name}' is not a vector field",
                status_code=400,
            )

    scalar_fields = [
        f["name"]
        for f in fields
        if f.get("type") not in _VECTOR_TYPES and f.get("name") not in _VECTOR_FIELD_NAMES
    ]
    if not scalar_fields:
        raise CollectionError(
            f"collection '{collection_name}' has no scalar fields to return", status_code=400
        )
    return scalar_fields


@timed("milvus_hybrid_search")
def _hybrid_search(
    dense: list[float],
    sparse: dict[int, float],
    expr: str,
    top_k: int,
    collection_name: str,
    output_fields: list[str],
) -> list[dict]:
    dense_req = AnnSearchRequest(
        data=[dense],
        anns_field="dense_vector",
        param={"metric_type": "IP", "params": {"ef": 64}},
        limit=top_k,
        expr=expr,
    )
    sparse_req = AnnSearchRequest(
        data=[sparse],
        anns_field="sparse_vector",
        param={"metric_type": "IP", "params": {}},
        limit=top_k,
        expr=expr,
    )
    results = get_client().hybrid_search(
        collection_name=collection_name,
        reqs=[dense_req, sparse_req],
        ranker=WeightedRanker(1.0, 0.7),
        limit=top_k,
        output_fields=output_fields,
    )
    raw_hits = results[0] if results else []

    hits: list[dict] = []
    for h in raw_hits:
        entity = dict(h.get("entity") or {})
        # 动态字段：schema 里的所有非向量字段都返回（含测试 collection 的额外标量字段）
        item: dict = {name: entity.get(name) for name in output_fields}
        for k, v in entity.items():
            if k not in item and k not in _VECTOR_FIELD_NAMES:
                item[k] = v
        item["similarity"] = round(float(h["distance"]), 4)
        hits.append(item)
    return hits


def _stage(name: str, fn, stages: list[dict]):
    t0 = time.perf_counter()
    result = fn()
    stages.append({"name": name, "seconds": round(time.perf_counter() - t0, 4)})
    return result


def _run_retrieval(
    query: str,
    source_filter: str | None,
    top_k: int,
    top_n: int,
    collection_name: str,
    with_rerank: bool,
) -> tuple[list[dict], list[dict], dict]:
    """执行检索并返回 (raw_hits, final_docs, timings_obj)；timings_obj 含 total 与顺序 stages。"""
    stages: list[dict] = []
    t0 = time.perf_counter()

    scalar_fields = _stage(
        "validate_collection", lambda: get_collection_scalar_fields(collection_name), stages
    )
    if source_filter and "source" not in scalar_fields:
        raise CollectionError(
            f"collection '{collection_name}' has no 'source' field, cannot apply source_filter",
            status_code=400,
        )

    dense, sparse = _stage("embed_query", lambda: embed_query(query), stages)
    expr = f'source == "{source_filter}"' if source_filter else ""
    hits = _stage(
        "milvus_hybrid_search",
        lambda: _hybrid_search(dense, sparse, expr, top_k, collection_name, scalar_fields),
        stages,
    )

    # 按 parent_id 去重，保留最高融合分数（测试 collection 没有 parent_id 时 docs 为空）
    best_by_parent: dict[str, dict] = {}
    for h in hits:
        pid = h.get("parent_id")
        if not pid:
            continue
        score = float(h["similarity"])
        if pid not in best_by_parent or score > best_by_parent[pid]["similarity"]:
            best_by_parent[pid] = {
                "parent_id": pid,
                "article_id": h.get("article_id"),
                "similarity": score,
            }

    docs: list[dict] = []
    if best_by_parent:
        parents = _stage(
            "mysql_fetch_parents",
            lambda: fetch_parents(list(best_by_parent.keys())),
            stages,
        )
        for p in parents:
            pid = p["parent_id"]
            if pid in best_by_parent:
                docs.append({**p, "similarity": round(float(best_by_parent[pid]["similarity"]), 4)})

    if with_rerank:
        ranked = _stage(
            "rerank",
            lambda: rerank(query, docs, text_key="text", top_n=top_n),
            stages,
        )
        docs = [{**doc, "rerank_score": round(score, 4)} for doc, score in ranked]
    else:
        docs = sorted(docs, key=lambda d: d.get("similarity", 0.0), reverse=True)[:top_n]

    timings_obj = {"total": round(time.perf_counter() - t0, 4), "stages": stages}
    return hits, docs, timings_obj


def _to_qa_docs(docs: list[dict]) -> list[dict]:
    """转换为问答链路/引用使用的 docs（score 字段替代 similarity）。"""
    out: list[dict] = []
    for d in docs:
        item = {k: v for k, v in d.items() if k != "similarity"}
        item["score"] = d.get("similarity")
        out.append(item)
    return out


@timed("retrieve_documents")
def retrieve_documents_with_detail(
    query: str,
    source_filter: str | None = None,
    top_k: int | None = None,
    top_n: int | None = None,
    collection: str | None = None,
) -> tuple[list[dict], dict]:
    """问答链路用：返回 (重排后的父块 docs, 嵌套 retrieval 日志明细)。"""
    top_k = top_k or settings.retrieval_top_k
    top_n = top_n or settings.rerank_top_n
    collection_name = collection or settings.milvus_docs_collection

    hits, docs, timings_obj = _run_retrieval(
        query, source_filter, top_k, top_n, collection_name, with_rerank=True
    )
    detail = {
        "collection": collection_name,
        "params": {
            "source_filter": source_filter,
            "top_k": top_k,
            "top_n": top_n,
            "with_rerank": True,
        },
        "recall": {"count": len(hits), "items": hits},
        "reranked": {"count": len(docs), "items": docs},
        "timings": timings_obj,
    }
    return _to_qa_docs(docs), detail


def retrieve_documents(
    query: str,
    source_filter: str | None = None,
    top_k: int | None = None,
    top_n: int | None = None,
    collection: str | None = None,
) -> list[dict]:
    """兼容旧调用：只返回 docs 列表。"""
    docs, _detail = retrieve_documents_with_detail(
        query, source_filter=source_filter, top_k=top_k, top_n=top_n, collection=collection
    )
    return docs


@timed("retrieve_with_details")
def retrieve_with_details(
    query: str,
    source_filter: str | None = None,
    top_k: int | None = None,
    top_n: int | None = None,
    collection: str | None = None,
    with_rerank: bool = True,
) -> tuple[dict, dict]:
    """检索测试 API 用：返回 (API 响应 dict, 单条 retrieval 日志明细)。"""
    top_k = top_k or settings.retrieval_top_k
    top_n = top_n or settings.rerank_top_n
    collection_name = collection or settings.milvus_docs_collection

    hits, docs, timings_obj = _run_retrieval(
        query, source_filter, top_k, top_n, collection_name, with_rerank=with_rerank
    )
    result = {
        "query": query,
        "collection": collection_name,
        "source_filter": source_filter,
        "top_k": top_k,
        "top_n": top_n,
        "with_rerank": with_rerank,
        "hits": hits,
        "docs": docs,
    }
    detail = {
        "request": {
            "query": query,
            "collection": collection_name,
            "source_filter": source_filter,
            "top_k": top_k,
            "top_n": top_n,
            "with_rerank": with_rerank,
        },
        "recall": {"count": len(hits), "items": hits},
        "reranked": {"count": len(docs), "items": docs},
        "timings": timings_obj,
    }
    return result, detail
