"""FAQ 快路径：向量匹配高频问题（≥ 阈值）→ 回 MySQL 取标准答案。"""

from __future__ import annotations

from app.config import settings
from app.db import get_conn
from app.embedding import embed_query
from app.milvus_client import get_client
from app.timing import timed


@timed("faq_search")
def search_faq(query: str) -> dict | None:
    """命中返回 {faq_id, question, subject_name, answer, score}，未命中返回 None。"""
    dense, _ = embed_query(query)
    res = get_client().search(
        collection_name=settings.milvus_faq_collection,
        data=[dense],
        anns_field="dense_vector",
        search_params={"metric_type": "IP", "params": {"ef": 64}},
        limit=1,
        output_fields=["id", "question", "subject_name"],
    )
    hits = res[0] if res else []
    if not hits:
        return None
    hit = hits[0]
    score = float(hit["distance"])
    if score < settings.faq_similarity_threshold:
        return None

    faq_id = int(hit["id"])
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT question, subject_name, answer FROM faq WHERE id = %s AND is_enabled = 1",
                (faq_id,),
            )
            row = cur.fetchone()
            if not row:
                return None
            cur.execute("UPDATE faq SET hit_count = hit_count + 1 WHERE id = %s", (faq_id,))
        conn.commit()
    finally:
        conn.close()

    return {
        "faq_id": faq_id,
        "question": row["question"],
        "subject_name": row["subject_name"],
        "answer": row["answer"],
        "score": round(score, 4),
    }
