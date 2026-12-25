"""把清洗后的文章（articles）与父块（doc_parents）写入 MySQL（幂等，可重复执行）。

数据来源：
  <EDU_DATA_DIR>/processed/clean/clean_manifest.json + clean/*.txt
  <EDU_DATA_DIR>/processed/chunks/edurag_docs_parents.jsonl
约定：
  - docx 跳过（与 md 重复）
  - article_id 按 manifest 顺序（跳过 docx）从 1 开始，与 chunk_docs.py 保持一致

用法：
    ~/miniconda3/envs/EduRAG/bin/python ~/IT/EduRAG/scripts/ingest_mysql.py
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pymysql

_ROOT_DIR = Path(__file__).resolve().parents[1]
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from common.settings import settings  # noqa: E402

SKIP_TYPES = {"docx"}


def main() -> None:
    data_dir = Path(settings.edu_data_dir)
    clean_dir = data_dir / "processed" / "clean"
    chunks_dir = data_dir / "processed" / "chunks"

    manifest = json.loads((clean_dir / "clean_manifest.json").read_text(encoding="utf-8"))
    parents = [
        json.loads(line)
        for line in (chunks_dir / "edurag_docs_parents.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    parents_by_article: dict[int, list[dict]] = {}
    for p in parents:
        parents_by_article.setdefault(int(p["article_id"]), []).append(p)

    conn = pymysql.connect(
        host=settings.mysql_host,
        port=settings.mysql_port,
        user=settings.mysql_user,
        password=settings.mysql_password,
        database=settings.mysql_database,
        charset="utf8mb4",
        autocommit=False,
    )
    try:
        with conn.cursor() as cur:
            article_id = 0
            for item in manifest:
                file_type = (item.get("type") or "").lower()
                file_name = item.get("file_name", item["source_file"])
                if file_type in SKIP_TYPES or file_name.lower().endswith(".docx"):
                    print(f"[skip] {file_name}（docx 跳过）")
                    continue

                article_id += 1
                content = (clean_dir / item["clean_file"]).read_text(encoding="utf-8")
                content_hash = hashlib.md5(re.sub(r"\s+", "", content).encode("utf-8")).hexdigest()
                title = Path(file_name).stem

                cur.execute(
                    """
                    INSERT INTO articles (id, title, source, file_name, file_type, content, content_hash)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        title = VALUES(title),
                        source = VALUES(source),
                        file_name = VALUES(file_name),
                        file_type = VALUES(file_type),
                        content = VALUES(content),
                        content_hash = VALUES(content_hash)
                    """,
                    (article_id, title, item.get("source", "ai"), file_name, file_type, content, content_hash),
                )

                cur.execute("DELETE FROM doc_parents WHERE article_id = %s", (article_id,))
                prows = [
                    (p["parent_id"], article_id, int(p["seq"]), p["text"])
                    for p in sorted(parents_by_article.get(article_id, []), key=lambda x: int(x["seq"]))
                ]
                if prows:
                    cur.executemany(
                        "INSERT INTO doc_parents (parent_id, article_id, seq, text) VALUES (%s, %s, %s, %s)",
                        prows,
                    )
                print(f"[article {article_id}] {file_name}: content={len(content)} chars, parents={len(prows)}")

            conn.commit()
            cur.execute("SELECT COUNT(*) FROM articles")
            print("articles 行数:", cur.fetchone()[0])
            cur.execute("SELECT COUNT(*) FROM doc_parents")
            print("doc_parents 行数:", cur.fetchone()[0])
            cur.execute("SELECT id, title, source, file_type, CHAR_LENGTH(content), LEFT(content_hash, 8) FROM articles ORDER BY id")
            for row in cur.fetchall():
                print("  article:", row)
            cur.execute("SELECT article_id, COUNT(*), MIN(seq), MAX(seq) FROM doc_parents GROUP BY article_id ORDER BY article_id")
            print("  parents per article:", cur.fetchall())
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
