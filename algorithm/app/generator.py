"""DeepSeek 流式生成（OpenAI 兼容接口）。"""

from __future__ import annotations

import threading
from collections.abc import Iterator

from openai import OpenAI

from app.config import settings
from app.timing import timed_stream

_client = None
_lock = threading.Lock()

SYSTEM_PROMPT = "你是一个乐于助人的学习助手，回答要准确、简洁。"

PROMPT_TEMPLATE = """请根据对话历史和检索到的上下文回答用户问题。
- 如果上下文可以回答，请基于上下文回答，并说明参考了哪份资料；
- 如果上下文为空或不足以回答，请直接根据你的知识回答；如果仍无法回答，请回复“信息不足，无法回答。”

对话历史:
{history}

检索上下文:
{context}

用户问题: {question}
回答:"""


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        with _lock:
            if _client is None:
                _client = OpenAI(
                    api_key=settings.deepseek_api_key,
                    base_url=settings.deepseek_base_url,
                    timeout=60,
                )
    return _client


def build_prompt(question: str, docs: list[dict], history: list[dict]) -> str:
    history_text = (
        "\n".join(f"用户: {h['question']}\n助手: {h['answer']}" for h in history) if history else "（无）"
    )
    if docs:
        parts = []
        for d in docs:
            src = d.get("title") or d.get("file_name") or "未知资料"
            parts.append(f"[资料: {src}]\n{d['text']}")
        context = "\n\n---\n\n".join(parts)
    else:
        context = "（无）"
    return PROMPT_TEMPLATE.format(history=history_text, context=context, question=question)


@timed_stream("llm_stream")
def stream_answer(
    question: str, docs: list[dict], history: list[dict], usage_sink: dict | None = None
) -> Iterator[str]:
    prompt = build_prompt(question, docs, history)
    stream = _get_client().chat.completions.create(
        model=settings.deepseek_model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        temperature=0.3,
        stream=True,
        stream_options={"include_usage": True},
        extra_body={"thinking": {"type": "disabled"}},
    )
    usage = None
    for chunk in stream:
        if getattr(chunk, "usage", None):
            usage = chunk.usage
        if chunk.choices and chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content
    if usage is not None and usage_sink is not None:
        completion_details = getattr(usage, "completion_tokens_details", None)
        prompt_details = getattr(usage, "prompt_tokens_details", None)
        usage_sink.update(
            {
                "model": settings.deepseek_model,
                "prompt_tokens": usage.prompt_tokens,
                "completion_tokens": usage.completion_tokens,
                "total_tokens": usage.total_tokens,
                "reasoning_tokens": getattr(completion_details, "reasoning_tokens", None),
                "cached_prompt_tokens": getattr(prompt_details, "cached_tokens", None),
                "prompt_cache_hit_tokens": getattr(usage, "prompt_cache_hit_tokens", None),
            }
        )
