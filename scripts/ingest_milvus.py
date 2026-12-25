"""创建 Milvus 集合并写入向量数据（幂等：每次重建两个 collection）。

两个 collection（默认 database）：
  - edurag_docs   ：知识库子块（id, article_id, parent_id, text, dense_vector, sparse_vector, source）
  - faq_questions ：高频 FAQ 问题（id, question, subject_name, dense_vector）

向量由独立 embedding 服务（bge-m3，FastAPI 8003）生成，dense+sparse 一次返回；
服务未启动时先执行 `./scripts/start.sh embedding`。
数据来源：
  - 子块：<EDU_DATA_DIR>/processed/chunks/edurag_docs_chunks.jsonl
  - FAQ ：MySQL subjects_kg.faq（is_enabled=1）

用法：
    ~/miniconda3/envs/EduRAG/bin/python ~/IT/EduRAG/scripts/ingest_milvus.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pymysql
from pymilvus import DataType, MilvusClient

_ROOT_DIR = Path(__file__).resolve().parents[1]
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from common.embedding_client import embed_texts  # noqa: E402
from common.settings import settings  # noqa: E402

DENSE_DIM = 1024
BATCH_SIZE = 32


def create_docs_collection(client: MilvusClient, name: str) -> None:
    if client.has_collection(name):
        client.drop_collection(name)
    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field(field_name="id", datatype=DataType.VARCHAR, is_primary=True, max_length=64)
    schema.add_field(field_name="article_id", datatype=DataType.INT64)
    schema.add_field(field_name="parent_id", datatype=DataType.VARCHAR, max_length=64)
    schema.add_field(field_name="text", datatype=DataType.VARCHAR, max_length=1024)
    schema.add_field(field_name="dense_vector", datatype=DataType.FLOAT_VECTOR, dim=DENSE_DIM)
    schema.add_field(field_name="sparse_vector", datatype=DataType.SPARSE_FLOAT_VECTOR)
    schema.add_field(field_name="source", datatype=DataType.VARCHAR, max_length=50)

    index_params = client.prepare_index_params()
    index_params.add_index(
        field_name="dense_vector",
        index_name="dense_index",
        index_type="HNSW",
        metric_type="IP",
        params={"M": 16, "efConstruction": 200},
    )
    index_params.add_index(
        field_name="sparse_vector",
        index_name="sparse_index",
        index_type="SPARSE_INVERTED_INDEX",
        metric_type="IP",
        params={"drop_ratio_build": 0.2},
    )
    client.create_collection(collection_name=name, schema=schema, index_params=index_params)
    client.load_collection(name)
    print(f"[milvus] collection {name} 已创建（docs：dense HNSW/IP + sparse SPARSE_INVERTED_INDEX/IP）")


def create_faq_collection(client: MilvusClient, name: str) -> None:
    if client.has_collection(name):
        client.drop_collection(name)
    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field(field_name="id", datatype=DataType.INT64, is_primary=True)
    schema.add_field(field_name="question", datatype=DataType.VARCHAR, max_length=1024)
    schema.add_field(field_name="subject_name", datatype=DataType.VARCHAR, max_length=50)
    schema.add_field(field_name="dense_vector", datatype=DataType.FLOAT_VECTOR, dim=DENSE_DIM)

    index_params = client.prepare_index_params()
    index_params.add_index(
        field_name="dense_vector",
        index_name="dense_index",
        index_type="HNSW",
        metric_type="IP",
        params={"M": 16, "efConstruction": 200},
    )
    client.create_collection(collection_name=name, schema=schema, index_params=index_params)
    client.load_collection(name)
    print(f"[milvus] collection {name} 已创建（faq：dense HNSW/IP）")


def ingest_docs(client: MilvusClient, collection: str) -> None:
    chunks_file = Path(settings.edu_data_dir) / "processed" / "chunks" / "edurag_docs_chunks.jsonl"
    chunks = [json.loads(line) for line in chunks_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    print(f"[docs] 读取子块 {len(chunks)} 条，开始生成 dense+sparse 向量...")

    total = 0
    t0 = time.time()
    for start in range(0, len(chunks), BATCH_SIZE):
        batch = chunks[start : start + BATCH_SIZE]
        texts = [c["text"] for c in batch]
        dense, sparse = embed_texts(texts)
        rows = []
        for i, c in enumerate(batch):
            rows.append(
                {
                    "id": c["chunk_id"],
                    "article_id": int(c["article_id"]),
                    "parent_id": c["parent_id"],
                    "text": c["text"],
                    "source": c["source"],
                    "dense_vector": dense[i],
                    "sparse_vector": sparse[i],
                }
            )
        client.upsert(collection_name=collection, data=rows)
        total += len(rows)
        print(f"  docs {min(start + BATCH_SIZE, len(chunks))}/{len(chunks)}")
    print(f"[docs] 写入完成：{total} 条，用时 {time.time() - t0:.1f}s")


def ingest_faq(client: MilvusClient, collection: str) -> None:
    conn = pymysql.connect(
        host=settings.mysql_host,
        port=settings.mysql_port,
        user=settings.mysql_user,
        password=settings.mysql_password,
        database=settings.mysql_database,
        charset="utf8mb4",
    )
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, subject_name, question FROM faq WHERE is_enabled = 1 ORDER BY id")
            rows = cur.fetchall()
    finally:
        conn.close()

    print(f"[faq] 读取 MySQL faq {len(rows)} 条，开始生成 dense 向量...")
    t0 = time.time()
    total = 0
    for start in range(0, len(rows), BATCH_SIZE):
        batch = rows[start : start + BATCH_SIZE]
        texts = [r[2] for r in batch]
        dense, _sparse = embed_texts(texts)
        data = [
            {
                "id": int(faq_id),
                "question": question,
                "subject_name": subject_name,
                "dense_vector": dense[i],
            }
            for i, (faq_id, subject_name, question) in enumerate(batch)
        ]
        client.upsert(collection_name=collection, data=data)
        total += len(data)
        print(f"  faq {min(start + BATCH_SIZE, len(rows))}/{len(rows)}")
    print(f"[faq] 写入完成：{total} 条，用时 {time.time() - t0:.1f}s")


def main() -> None:
    client = MilvusClient(uri=f"http://{settings.milvus_host}:{settings.milvus_port}")
    docs_col = settings.milvus_docs_collection
    faq_col = settings.milvus_faq_collection

    create_docs_collection(client, docs_col)
    create_faq_collection(client, faq_col)

    print(f"[embed] 使用 embedding 服务: {settings.embedding_base_url} (model={settings.bge_m3_model})")

    ingest_docs(client, docs_col)
    ingest_faq(client, faq_col)

    for name in (docs_col, faq_col):
        client.flush(name)  # 等待 upsert 可见，避免 count 读到中间状态
        rows = client.query(collection_name=name, filter="", output_fields=["count(*)"])
        print(f"[done] {name}: count={rows[0]['count(*)'] if rows else 0}")


if __name__ == "__main__":
    main()
