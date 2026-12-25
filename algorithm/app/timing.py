"""链路耗时统计：@timed 装饰普通函数，@timed_stream 装饰生成器（记录首 token 与总耗时）。

用法：
    timings, token = start_collect()
    ... 调用被装饰的函数，耗时自动追加到 timings 列表 ...
    stop_collect(token)

timings 列表元素格式：{"name": "embed_query", "seconds": 0.1234, ...}
生成器额外带 "ttft"（time to first token）。
"""

from __future__ import annotations

import contextvars
import functools
import time
from collections.abc import Callable, Iterator
from typing import Any

_timings: contextvars.ContextVar[list | None] = contextvars.ContextVar("edurag_timings", default=None)


def start_collect(timings: list | None = None):
    """开始收集（返回 (timings列表, token)）。"""
    if timings is None:
        timings = []
    token = _timings.set(timings)
    return timings, token


def stop_collect(token) -> None:
    _timings.reset(token)


def get_timings() -> list[dict]:
    cur = _timings.get()
    return cur if cur is not None else []


def _record(name: str, seconds: float, **extra: Any) -> None:
    rec = {"name": name, "seconds": round(seconds, 4), **extra}
    cur = _timings.get()
    if cur is not None:
        cur.append(rec)


def timed(name: str | None = None) -> Callable:
    """装饰普通函数，记录一次执行耗时。"""

    def deco(fn: Callable):
        label = name or fn.__name__

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            t0 = time.perf_counter()
            try:
                return fn(*args, **kwargs)
            finally:
                _record(label, time.perf_counter() - t0)

        return wrapper

    return deco


def timed_stream(name: str | None = None) -> Callable:
    """装饰生成器函数，记录首 token 延迟（ttft）和总耗时。"""

    def deco(fn: Callable) -> Callable:
        label = name or fn.__name__

        @functools.wraps(fn)
        def wrapper(*args, **kwargs) -> Iterator:
            t0 = time.perf_counter()
            ttft = None
            try:
                for item in fn(*args, **kwargs):
                    if ttft is None:
                        ttft = time.perf_counter() - t0
                    yield item
            finally:
                _record(label, time.perf_counter() - t0, ttft=round(ttft, 4) if ttft is not None else None)

        return wrapper

    return deco
