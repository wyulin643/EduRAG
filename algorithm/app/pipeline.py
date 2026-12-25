"""问答编排：问候语 → FAQ 快路径 → 知识库混合检索+重排 → DeepSeek 生成 → 写会话历史。"""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import Iterator

from app.db import add_history, get_history
from app.faq import search_faq
from app.generator import stream_answer
from app.retriever import retrieve_documents_with_detail
from app.timing import get_timings, start_collect, stop_collect
from common.logging_config import log_event, reset_session_id, set_session_id

GREETING_PATTERNS = [
    (r"^(你好|您好|hi|hello)", "你好！我是 EduRAG 智能学习助手，很高兴为你服务！"),
    (r"^(你是谁|您是谁|你叫什么|你的名字|who are you)", "我是 EduRAG 智能学习助手，致力于提供 IT 教育相关的解答！"),
    (r"^(在吗|在不在|有人吗)", "我在！随时为你解答学习相关的问题！"),
]

_TOP_STAGE_NAMES = {
    "faq_search": "faq_search",
    "mysql_get_history": "mysql_get_history",
    "retrieve_documents": "retrieval",
    "llm_stream": "llm_stream",
    "mysql_add_history": "mysql_add_history",
}


def check_greeting(query: str) -> str | None:
    text = query.strip()
    for pattern, reply in GREETING_PATTERNS:
        if re.match(pattern, text, re.IGNORECASE):
            return reply
    return None


def _citations(docs: list[dict]) -> list[dict]:
    out = []
    for d in docs:
        out.append(
            {
                "type": "doc",
                "parent_id": d.get("parent_id"),
                "article_id": d.get("article_id"),
                "title": d.get("title"),
                "file_name": d.get("file_name"),
                "source": d.get("source"),
                "score": d.get("score"),
                "rerank_score": d.get("rerank_score"),
            }
        )
    return out


def _faq_citation(faq: dict) -> list[dict]:
    return [
        {
            "type": "faq",
            "faq_id": faq["faq_id"],
            "question": faq["question"],
            "subject_name": faq["subject_name"],
            "score": faq["score"],
        }
    ]


def _qa_timings(timings: list[dict], processing_time: float) -> dict:
    """把采集到的耗时整理为顶层顺序阶段（检索内部阶段放在 nested retrieval.timings）。"""
    stages: list[dict] = []
    for t in timings:
        label = _TOP_STAGE_NAMES.get(t.get("name"))
        if not label:
            continue
        item = {"name": label, "seconds": t.get("seconds")}
        if t.get("ttft") is not None:
            item["ttft"] = t["ttft"]
        stages.append(item)
    return {"total": processing_time, "stages": stages}


def _llm_info(timings: list[dict], usage: dict) -> dict:
    llm_t = next((t for t in timings if t.get("name") == "llm_stream"), {})
    info: dict = {}
    if usage.get("model"):
        info["model"] = usage["model"]
    if llm_t.get("seconds") is not None:
        info["seconds"] = llm_t["seconds"]
    if llm_t.get("ttft") is not None:
        info["ttft"] = llm_t["ttft"]
    key_map = {
        "prompt_tokens": "prompt",
        "completion_tokens": "completion",
        "total_tokens": "total",
        "reasoning_tokens": "reasoning",
        "cached_prompt_tokens": "cached_prompt",
        "prompt_cache_hit_tokens": "cache_hit",
    }
    tokens = {dst: usage[src] for src, dst in key_map.items() if usage.get(src) is not None}
    if tokens:
        info["tokens"] = tokens
    return info


def _log_qa(
    *,
    query: str,
    source_filter: str | None,
    session_id: str,
    stream: bool,
    answer: str,
    source: str,
    citations: list[dict],
    processing_time: float,
    timings: list[dict],
    retrieval: dict | None = None,
    llm: dict | None = None,
) -> None:
    record: dict = {
        "request": {
            "question": query,
            "source_filter": source_filter,
            "stream": stream,
        },
        "route": {"source": source, "citations": citations},
        "answer": {"text": answer, "chars": len(answer)},
        "timings": _qa_timings(timings, processing_time),
    }
    if retrieval is not None:
        record["retrieval"] = retrieval
    if llm:
        record["llm"] = llm
    log_event(
        "qa",
        message=f"qa source={source} time={processing_time:.3f}s chars={len(answer)} stream={stream}",
        session_id=session_id,
        **record,
    )


def _log_error(
    query: str, source_filter: str | None, session_id: str, stream: bool, exc: Exception
) -> None:
    log_event(
        "error",
        message=f"error qa: {exc}",
        level=logging.ERROR,
        operation="qa",
        session_id=session_id,
        question=query,
        source_filter=source_filter,
        stream=stream,
        error=str(exc),
        exc_info=True,
    )


def answer_query(query: str, source_filter: str | None = None, session_id: str | None = None) -> dict:
    """非流式问答，返回 {answer, source, citations, session_id, processing_time, timings}。"""
    start = time.time()
    session_id = session_id or str(uuid.uuid4())
    sid_token = set_session_id(session_id)
    timings, token = start_collect()
    try:
        greeting = check_greeting(query)
        if greeting:
            citations: list[dict] = []
            processing_time = round(time.time() - start, 3)
            _log_qa(
                query=query,
                source_filter=source_filter,
                session_id=session_id,
                stream=False,
                answer=greeting,
                source="greeting",
                citations=citations,
                processing_time=processing_time,
                timings=timings,
            )
            return {
                "answer": greeting,
                "source": "greeting",
                "citations": citations,
                "session_id": session_id,
                "processing_time": processing_time,
                "timings": timings,
            }

        faq = search_faq(query)
        if faq:
            add_history(session_id, query, faq["answer"])
            citations = _faq_citation(faq)
            processing_time = round(time.time() - start, 3)
            _log_qa(
                query=query,
                source_filter=source_filter,
                session_id=session_id,
                stream=False,
                answer=faq["answer"],
                source="faq",
                citations=citations,
                processing_time=processing_time,
                timings=timings,
            )
            return {
                "answer": faq["answer"],
                "source": "faq",
                "citations": citations,
                "session_id": session_id,
                "processing_time": processing_time,
                "timings": timings,
            }

        history = get_history(session_id, 5)
        docs, retrieval_detail = retrieve_documents_with_detail(query, source_filter=source_filter)
        usage: dict = {}
        answer = "".join(stream_answer(query, docs, history, usage_sink=usage)).strip() or "未找到答案"
        add_history(session_id, query, answer)
        citations = _citations(docs)
        processing_time = round(time.time() - start, 3)
        _log_qa(
            query=query,
            source_filter=source_filter,
            session_id=session_id,
            stream=False,
            answer=answer,
            source="rag",
            citations=citations,
            processing_time=processing_time,
            timings=timings,
            retrieval=retrieval_detail,
            llm=_llm_info(timings, usage),
        )
        return {
            "answer": answer,
            "source": "rag",
            "citations": citations,
            "session_id": session_id,
            "processing_time": processing_time,
            "timings": timings,
        }
    except Exception as e:
        _log_error(query, source_filter, session_id, False, e)
        raise
    finally:
        stop_collect(token)
        reset_session_id(sid_token)


def stream_query(query: str, source_filter: str | None = None, session_id: str | None = None) -> Iterator[dict]:
    """流式问答，事件序列：start → token* → end（end 里带 source/citations/processing_time/timings）。"""
    start = time.time()
    session_id = session_id or str(uuid.uuid4())
    # 注意：同步生成器每次 next() 在线程池的新 Context 中执行，不能跨 yield 使用
    # ContextVar token 做 reset（会报 created in a different Context）。
    # session_id / request_id 由 API 层在异步上下文设置，线程池每次迭代自动继承。
    try:
        yield {"type": "start", "session_id": session_id}

        greeting = check_greeting(query)
        if greeting:
            yield {"type": "token", "token": greeting}
            processing_time = round(time.time() - start, 3)
            timings = list(get_timings())
            citations: list[dict] = []
            _log_qa(
                query=query,
                source_filter=source_filter,
                session_id=session_id,
                stream=True,
                answer=greeting,
                source="greeting",
                citations=citations,
                processing_time=processing_time,
                timings=timings,
            )
            yield {
                "type": "end",
                "session_id": session_id,
                "source": "greeting",
                "citations": citations,
                "processing_time": processing_time,
                "timings": timings,
            }
            return

        faq = search_faq(query)
        if faq:
            add_history(session_id, query, faq["answer"])
            yield {"type": "token", "token": faq["answer"]}
            processing_time = round(time.time() - start, 3)
            timings = list(get_timings())
            citations = _faq_citation(faq)
            _log_qa(
                query=query,
                source_filter=source_filter,
                session_id=session_id,
                stream=True,
                answer=faq["answer"],
                source="faq",
                citations=citations,
                processing_time=processing_time,
                timings=timings,
            )
            yield {
                "type": "end",
                "session_id": session_id,
                "source": "faq",
                "citations": citations,
                "processing_time": processing_time,
                "timings": timings,
            }
            return

        history = get_history(session_id, 5)
        docs, retrieval_detail = retrieve_documents_with_detail(query, source_filter=source_filter)
        usage: dict = {}
        parts: list[str] = []
        for token in stream_answer(query, docs, history, usage_sink=usage):
            parts.append(token)
            yield {"type": "token", "token": token}
        answer = "".join(parts).strip()
        add_history(session_id, query, answer)
        processing_time = round(time.time() - start, 3)
        timings = list(get_timings())
        citations = _citations(docs)
        _log_qa(
            query=query,
            source_filter=source_filter,
            session_id=session_id,
            stream=True,
            answer=answer,
            source="rag",
            citations=citations,
            processing_time=processing_time,
            timings=timings,
            retrieval=retrieval_detail,
            llm=_llm_info(timings, usage),
        )
        yield {
            "type": "end",
            "session_id": session_id,
            "source": "rag",
            "citations": citations,
            "processing_time": processing_time,
            "timings": timings,
        }
    except Exception as e:
        _log_error(query, source_filter, session_id, True, e)
        raise
