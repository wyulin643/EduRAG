"""Milvus 客户端（懒加载单例）。"""

import threading

from pymilvus import MilvusClient

from app.config import settings

_client = None
_lock = threading.Lock()


def get_client() -> MilvusClient:
    global _client
    if _client is None:
        with _lock:
            if _client is None:
                _client = MilvusClient(uri=f"http://{settings.milvus_host}:{settings.milvus_port}")
    return _client
