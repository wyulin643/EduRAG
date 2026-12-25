"""调用本地 embedding 服务（FastAPI，8003）测试 bge-m3 的 dense + sparse 输出。

用法：
    ~/miniconda3/envs/EduRAG/bin/python ~/IT/EduRAG/scripts/bge_m3_embed.py

配置统一读自项目根目录 .env（见 common/settings.py）：
EMBEDDING_BASE_URL / BGE_M3_MODEL。
"""

import math
import sys
from pathlib import Path

_ROOT_DIR = Path(__file__).resolve().parents[1]
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from common.embedding_client import embed_texts  # noqa: E402
from common.settings import settings  # noqa: E402


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    return dot / (na * nb)


if __name__ == "__main__":
    texts = ["What is BGE M3?", "Definition of BM25", "今天天气怎么样"]

    try:
        dense_vecs, sparse_vecs = embed_texts(texts)
    except Exception as e:
        raise SystemExit(
            f"调用 embedding 服务失败：{e}\n"
            f"请确认 embedding 服务已启动（地址 {settings.embedding_base_url}），"
            "可执行 ./scripts/start.sh embedding"
        )

    for t, v, s in zip(texts, dense_vecs, sparse_vecs):
        norm = math.sqrt(sum(x * x for x in v))
        print(f"{t!r}: dense_dim={len(v)}, norm={norm:.4f}, sparse_terms={len(s)}")

    print(f"cosine(0,1) = {cosine(dense_vecs[0], dense_vecs[1]):.4f}")
    print(f"cosine(0,2) = {cosine(dense_vecs[0], dense_vecs[2]):.4f}")
