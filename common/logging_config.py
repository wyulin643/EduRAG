"""统一结构化日志：控制台/文本日志 + JSON Lines 文件日志 + request_id 上下文。

- 每条日志同时写入：
  - stdout（由启动脚本重定向到 logs/<service>.log，人类可读文本）
  - logs/<service>.jsonl（一行一个 JSON，自动轮转，便于 jq / ELK / Loki 检索）
- request_id 通过 contextvars 传递；服务间 HTTP 调用通过 X-Request-ID 透传。
"""

from __future__ import annotations

import json
import logging
import sys
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from common.settings import settings

LOGGER_NAME = "edurag"

_request_id: ContextVar[str | None] = ContextVar("edurag_request_id", default=None)
_session_id: ContextVar[str | None] = ContextVar("edurag_session_id", default=None)

def get_request_id() -> str | None:
    return _request_id.get()


def get_session_id() -> str | None:
    return _session_id.get()


def set_request_id(value: str | None):
    return _request_id.set(value)


def reset_request_id(token) -> None:
    _request_id.reset(token)


def set_session_id(value: str | None):
    return _session_id.set(value)


def reset_session_id(token) -> None:
    _session_id.reset(token)


@contextmanager
def request_context(request_id: str | None = None, session_id: str | None = None):
    tokens = []
    if request_id is not None:
        tokens.append((_request_id, _request_id.set(request_id)))
    if session_id is not None:
        tokens.append((_session_id, _session_id.set(session_id)))
    try:
        yield
    finally:
        for var, tok in reversed(tokens):
            var.reset(tok)


def request_id_headers() -> dict[str, str]:
    """生成服务间调用需要透传的请求头（X-Request-ID / X-Session-ID）。"""
    headers: dict[str, str] = {}
    rid = get_request_id()
    sid = get_session_id()
    if rid:
        headers["X-Request-ID"] = rid
    if sid:
        headers["X-Session-ID"] = sid
    return headers


def _json_default(obj: Any) -> Any:
    if isinstance(obj, (set, tuple)):
        return list(obj)
    if isinstance(obj, Path):
        return str(obj)
    return str(obj)


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str):
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created)
            .astimezone()
            .isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "service": self.service,
            "event": getattr(record, "event", record.getMessage()),
        }
        rid = getattr(record, "request_id", None) or get_request_id()
        sid = getattr(record, "session_id", None) or get_session_id()
        if rid:
            payload["request_id"] = rid
        if sid:
            payload["session_id"] = sid

        msg = record.getMessage()
        if msg and msg != payload["event"]:
            payload["message"] = msg

        # 业务字段统一放在 log_fields 里，避免与 LogRecord 内置属性（name/args/module 等）冲突
        fields = getattr(record, "log_fields", None)
        if isinstance(fields, dict):
            for k, v in fields.items():
                if k in ("timestamp", "level", "service", "event", "request_id", "session_id"):
                    continue
                payload[k] = v

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=_json_default)


class TextFormatter(logging.Formatter):
    def __init__(self, service: str):
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.fromtimestamp(record.created).strftime("%Y-%m-%d %H:%M:%S")
        rid = getattr(record, "request_id", None)
        sid = getattr(record, "session_id", None)
        ctx = ""
        if rid:
            ctx += f" req={rid}"
        if sid:
            ctx += f" sid={str(sid)[:8]}"
        line = f"{ts} {record.levelname:<5} [{self.service}]{ctx} {record.getMessage()}"
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


def setup_logging(service: str, level: str | None = None) -> logging.Logger:
    """初始化服务日志（可重复调用；会替换旧 handler）。"""
    logger = logging.getLogger(LOGGER_NAME)
    lvl = getattr(logging, (level or settings.log_level).upper(), logging.INFO)
    logger.setLevel(lvl)
    logger.propagate = False

    for h in list(logger.handlers):
        logger.removeHandler(h)
        try:
            h.close()
        except Exception:  # noqa: BLE001
            pass

    log_dir = Path(settings.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)

    file_handler = RotatingFileHandler(
        log_dir / f"{service}.jsonl",
        maxBytes=settings.log_max_bytes,
        backupCount=settings.log_backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(lvl)
    file_handler.setFormatter(JsonFormatter(service))

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(lvl)
    console_handler.setFormatter(TextFormatter(service))

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger


def log_event(
    event: str,
    message: str | None = None,
    level: int = logging.INFO,
    exc_info: Any = False,
    **fields: Any,
) -> None:
    """写一条结构化事件日志。未显式传入 request_id/session_id 时自动从上下文补齐。"""
    logger = logging.getLogger(LOGGER_NAME)
    rid = fields.pop("request_id", None) or get_request_id()
    sid = fields.pop("session_id", None) or get_session_id()

    extra: dict[str, Any] = {"event": event, "log_fields": fields}
    if rid:
        extra["request_id"] = rid
    if sid:
        extra["session_id"] = sid

    logger.log(level, message or event, extra=extra, exc_info=exc_info)


class RequestContextMiddleware:
    """纯 ASGI 中间件：生成/透传 X-Request-ID，写入上下文并回写响应头，记录非健康检查请求日志。"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        raw_headers = {
            k.decode("latin1").lower(): v.decode("latin1")
            for k, v in scope.get("headers", [])
        }
        request_id = raw_headers.get("x-request-id") or uuid.uuid4().hex[:16]
        session_id = raw_headers.get("x-session-id")
        token = set_request_id(request_id)
        sid_token = set_session_id(session_id) if session_id else None
        async def send_wrapper(message):
            if message.get("type") == "http.response.start":
                headers = [
                    (k, v)
                    for k, v in (message.get("headers") or [])
                    if k.lower() != b"x-request-id"
                ]
                headers.append((b"x-request-id", request_id.encode("latin1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            if sid_token is not None:
                reset_session_id(sid_token)
            reset_request_id(token)
