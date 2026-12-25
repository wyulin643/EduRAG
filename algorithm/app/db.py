"""MySQL 访问辅助：会话历史、父块/文章查询。"""

from __future__ import annotations

import pymysql

from app.config import settings
from app.timing import timed


def get_conn():
    return pymysql.connect(
        host=settings.mysql_host,
        port=settings.mysql_port,
        user=settings.mysql_user,
        password=settings.mysql_password,
        database=settings.mysql_database,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
    )


@timed("mysql_get_history")
def get_history(session_id: str, limit: int = 5) -> list[dict]:
    """取某个会话最近 limit 轮对话（按时间正序返回）。"""
    if not session_id:
        return []
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT question, answer FROM conversations WHERE session_id = %s ORDER BY id DESC LIMIT %s",
                (session_id, limit),
            )
            rows = cur.fetchall()
        return list(reversed([{"question": r["question"], "answer": r["answer"]} for r in rows]))
    finally:
        conn.close()


@timed("mysql_add_history")
def add_history(session_id: str, question: str, answer: str, keep: int = 5) -> None:
    """写入一轮对话，并只保留该会话最近 keep 轮。"""
    if not session_id:
        return
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO conversations (session_id, question, answer) VALUES (%s, %s, %s)",
                (session_id, question, answer),
            )
            cur.execute(
                """
                DELETE FROM conversations
                WHERE session_id = %s
                  AND id NOT IN (
                      SELECT id FROM (
                          SELECT id FROM conversations WHERE session_id = %s ORDER BY id DESC LIMIT %s
                      ) AS t
                  )
                """,
                (session_id, session_id, keep),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def clear_history(session_id: str) -> None:
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM conversations WHERE session_id = %s", (session_id,))
        conn.commit()
    finally:
        conn.close()


@timed("mysql_fetch_parents")
def fetch_parents(parent_ids: list[str]) -> list[dict]:
    """按 parent_id 查父块全文 + 所属文章元数据。"""
    if not parent_ids:
        return []
    placeholders = ",".join(["%s"] * len(parent_ids))
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT p.parent_id, p.article_id, p.seq, p.text,
                       a.title, a.file_name, a.source, a.url, a.publish_date
                FROM doc_parents p
                JOIN articles a ON a.id = p.article_id
                WHERE p.parent_id IN ({placeholders})
                """,
                tuple(parent_ids),
            )
            return list(cur.fetchall())
    finally:
        conn.close()
