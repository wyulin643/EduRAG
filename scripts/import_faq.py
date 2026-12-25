"""把 EduData 里的 FAQ CSV 导入 MySQL 的 faq 表（幂等，可重复执行）。

用法：
    ~/miniconda3/envs/EduRAG/bin/python ~/IT/EduRAG/scripts/import_faq.py
"""

import hashlib
import sys
from pathlib import Path

import pandas as pd
import pymysql

_ROOT_DIR = Path(__file__).resolve().parents[1]
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from common.settings import settings  # noqa: E402

CSV_PATH = Path("/home/user9763/IT/EduData/mysql_qa/data/JP学科知识问答.csv")

INSERT_SQL = """
INSERT INTO faq (subject_name, question, answer, question_hash)
VALUES (%s, %s, %s, %s)
ON DUPLICATE KEY UPDATE
    subject_name = VALUES(subject_name),
    answer = VALUES(answer)
"""


def main() -> None:
    df = pd.read_csv(CSV_PATH)
    print(f"读取 CSV: {CSV_PATH} -> {len(df)} 行")

    rows = []
    for _, r in df.iterrows():
        subject = str(r["学科名称"]).strip()
        question = str(r["问题"]).strip()
        answer = str(r["答案"]).strip()
        q_hash = hashlib.md5(question.encode("utf-8")).hexdigest()
        rows.append((subject, question, answer, q_hash))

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
            cur.executemany(INSERT_SQL, rows)
            conn.commit()
            cur.execute("SELECT COUNT(*) FROM faq")
            print("faq 表当前总行数:", cur.fetchone()[0])
            cur.execute("SELECT subject_name, COUNT(*) FROM faq GROUP BY subject_name ORDER BY subject_name")
            print("按学科统计:", cur.fetchall())
            cur.execute("SELECT id, subject_name, LEFT(question, 30), CHAR_LENGTH(question), CHAR_LENGTH(answer) FROM faq ORDER BY id LIMIT 3")
            for row in cur.fetchall():
                print("sample:", row)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
