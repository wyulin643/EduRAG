"""知识库文档切块脚本（按行切分 + 超长行语义回退切分 + 父子两层）。

输入：<EDU_DATA_DIR>/processed/clean/（clean_docs.py 的清洗结果 + clean_manifest.json）
输出：<EDU_DATA_DIR>/processed/chunks/（可用 --output-dir 指定预览目录）

切块策略：
  1) 先按换行符切行（去掉空行），短行按 max_size 贪心合并成块（块间 overlap 字符重叠）；
  2) 单行超过 max_size 时：从 start+max_size 位置往回找语义结束符（按级别）：
       L1: 。！？
       L2: ：；——……
       L3: ，、
       L4: . ! ? : ; , 和空格（英文标点/空白兜底）
     找到就在符号之后切开；都没找到就硬切（hard）；
     下一段起点 = 切点 - overlap，递归切到整行 ≤ max_size；
  3) 每个块带标记字段：
       split_level   : line | L1 | L2 | L3 | L4 | hard | tail
                       （line=未超长按行合并；L1~L4=回退到的语义级别；hard=硬切；tail=超长行的最后一段）
       split_symbol  : 实际回退到的符号（硬切/整行为 null）
       hard_cut      : 是否硬切
       part_index    : 超长行切出的第几段（从 0 开始；未切为 0）
       overlap_prev  : 本块开头与上一块重叠的字符数
  4) 父子两层用同一套算法：父块 max=1200 / overlap=50 / min=50，子块 max=300 / overlap=50 / min=50
  5) 只处理 pdf / md（docx 与 md 内容重复，按约定跳过）；article_id 按处理顺序从 1 开始分配

输出字段：
  chunks.jsonl  : chunk_id, article_id, parent_id, text, source, file_name, timestamp,
                  split_level, split_symbol, hard_cut, part_index, overlap_prev（不含 parent_content）
  parents.jsonl : parent_id, article_id, seq, text, source, file_name, timestamp + 切分标记

用法：
    ~/miniconda3/envs/EduRAG/bin/python ~/IT/EduRAG/scripts/chunk_docs.py
    # 输出到预览目录：
    ~/miniconda3/envs/EduRAG/bin/python ~/IT/EduRAG/scripts/chunk_docs.py \
        --output-dir /home/user9763/IT/EduData/processed/preview/chunks
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

_ROOT_DIR = Path(__file__).resolve().parents[1]
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from common.settings import settings  # noqa: E402

# 语义结束符级别：越靠前优先级越高
LEVELS = [
    ("L1", ["。", "！", "？"]),
    ("L2", ["：", "；", "——", "……"]),
    ("L3", ["，", "、"]),
    ("L4", [".", "!", "?", ":", ";", ",", " "]),
]


def _find_cut_backward(line: str, lo: int, hi: int, symbols: list[str]):
    """在 line[lo:hi] 范围内从后往前找最后一个完整符号，返回 (切点=符号之后, 符号)；没有返回 None。"""
    best = None
    for sym in symbols:
        pos = line.rfind(sym, lo, hi)
        if pos == -1:
            continue
        end = pos + len(sym)
        if end <= hi and (best is None or end > best[0]):
            best = (end, sym)
    return best


def split_overlong_line(line: str, max_size: int, overlap: int, min_size: int) -> list[dict]:
    """把超长行切成 ≤ max_size 的多段，记录每段的切分标记。"""
    n = len(line)
    pieces: list[dict] = []
    start = 0
    part = 0

    while n - start > max_size:
        end = start + max_size
        lo = start + min(min_size, max_size - 1)
        cut = None
        level = "hard"
        symbol = None
        if lo < end:
            for lvl, syms in LEVELS:
                found = _find_cut_backward(line, lo, end, syms)
                if found:
                    cut, symbol = found
                    level = lvl
                    break
        if cut is None:
            cut = end
        pieces.append(
            {
                "text": line[start:cut],
                "split_level": level,
                "split_symbol": symbol,
                "hard_cut": level == "hard",
                "part_index": part,
                "overlap_prev": overlap if part > 0 else 0,
            }
        )
        nxt = cut - overlap
        if nxt <= start:  # 防止原地打转
            nxt = cut
        start = nxt
        part += 1

    if start < n:
        pieces.append(
            {
                "text": line[start:],
                "split_level": "tail",
                "split_symbol": None,
                "hard_cut": False,
                "part_index": part,
                "overlap_prev": overlap if part > 0 else 0,
            }
        )
    return pieces


def split_text_semantic(text: str, max_size: int, overlap: int, min_size: int) -> list[dict]:
    """按行切 + 超长行语义回退 + 短行贪心合并（带 overlap），返回带标记的块列表。"""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    result: list[dict] = []
    buf_lines: list[str] = []
    buf_len = 0
    buf_ov = 0

    def flush():
        nonlocal buf_lines, buf_len, buf_ov
        if buf_lines:
            result.append(
                {
                    "text": "\n".join(buf_lines),
                    "split_level": "line",
                    "split_symbol": None,
                    "hard_cut": False,
                    "part_index": 0,
                    "overlap_prev": buf_ov,
                }
            )
        buf_lines = []
        buf_len = 0
        buf_ov = 0

    for line in lines:
        if len(line) > max_size:
            flush()
            result.extend(split_overlong_line(line, max_size, overlap, min_size))
            continue

        add_len = len(line) + (1 if buf_lines else 0)
        if buf_lines and buf_len + add_len > max_size:
            prev_text = "\n".join(buf_lines)
            flush()
            if overlap and prev_text:
                tail = prev_text[-overlap:]
                if len(tail) + 1 + len(line) <= max_size:
                    buf_lines.append(tail)
                    buf_len = len(tail)
                    buf_ov = len(tail)
        buf_lines.append(line)
        buf_len += len(line) + (1 if len(buf_lines) > 1 else 0)
    flush()
    return result


SKIP_TYPES = {"docx"}  # docx 与 md 内容重复（同一份课程大纲），按约定跳过


def process_documents(clean_dir: Path, parent_size: int, child_size: int, overlap: int, min_size: int):
    manifest_path = clean_dir / "clean_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    children_out: list[dict] = []
    parents_out: list[dict] = []
    per_file: dict[str, dict] = {}
    ts = datetime.now().isoformat(timespec="seconds")
    article_id = 0

    for item in manifest:
        file_type = (item.get("type") or "").lower()
        file_name = item.get("file_name", item["source_file"])
        if file_type in SKIP_TYPES or file_name.lower().endswith(".docx"):
            print(f"[skip] {file_name}（docx 跳过）")
            continue

        article_id += 1
        clean_file = clean_dir / item["clean_file"]
        text = clean_file.read_text(encoding="utf-8")
        source = item.get("source", "ai")

        parent_chunks = split_text_semantic(text, parent_size, overlap, min_size)
        stat = per_file.setdefault(file_name, {"article_id": article_id, "parents": 0, "children": 0})

        for j, p in enumerate(parent_chunks):
            parent_id = f"a{article_id}_p{j}"
            parent_text = p["text"]
            parents_out.append(
                {
                    "parent_id": parent_id,
                    "article_id": article_id,
                    "seq": j,
                    "text": parent_text,
                    "source": source,
                    "file_name": file_name,
                    "timestamp": ts,
                    "split_level": p["split_level"],
                    "split_symbol": p["split_symbol"],
                    "hard_cut": p["hard_cut"],
                    "part_index": p["part_index"],
                    "overlap_prev": p["overlap_prev"],
                }
            )
            stat["parents"] += 1

            child_chunks = split_text_semantic(parent_text, child_size, overlap, min_size)
            for k, c in enumerate(child_chunks):
                child_text = c["text"]
                children_out.append(
                    {
                        "chunk_id": f"{parent_id}_c{k}",
                        "article_id": article_id,
                        "parent_id": parent_id,
                        "text": child_text,
                        "source": source,
                        "file_name": file_name,
                        "timestamp": ts,
                        "split_level": c["split_level"],
                        "split_symbol": c["split_symbol"],
                        "hard_cut": c["hard_cut"],
                        "part_index": c["part_index"],
                        "overlap_prev": c["overlap_prev"],
                    }
                )
                stat["children"] += 1

    return children_out, parents_out, per_file


def export_chunks(children, parents, per_file, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    chunks_path = out_dir / "edurag_docs_chunks.jsonl"
    with chunks_path.open("w", encoding="utf-8") as f:
        for r in children:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    parents_path = out_dir / "edurag_docs_parents.jsonl"
    with parents_path.open("w", encoding="utf-8") as f:
        for r in parents:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    clens = [len(r["text"]) for r in children]
    plens = [len(r["text"]) for r in parents]
    markers = Counter(r["split_level"] for r in children)
    stats = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "files": per_file,
        "totals": {"documents": len(per_file), "parents": len(parents), "children": len(children)},
        "child_len": {
            "min": min(clens) if clens else 0,
            "max": max(clens) if clens else 0,
            "avg": round(sum(clens) / len(clens), 1) if clens else 0,
        },
        "parent_len": {
            "min": min(plens) if plens else 0,
            "max": max(plens) if plens else 0,
            "avg": round(sum(plens) / len(plens), 1) if plens else 0,
        },
        "child_split_levels": dict(markers),
        "child_hard_cut": sum(1 for r in children if r["hard_cut"]),
    }
    (out_dir / "chunk_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[out] {chunks_path}")
    print(f"[out] {parents_path}")
    print(f"[out] {out_dir / 'chunk_stats.json'}")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


def main() -> None:
    default_input = Path(settings.edu_data_dir) / "processed" / "clean"
    default_output = Path(settings.edu_data_dir) / "processed" / "chunks"

    parser = argparse.ArgumentParser(description="EduRAG 知识库文档切块（按行 + 语义回退 + 父子两层）")
    parser.add_argument("--input-dir", type=Path, default=default_input, help=f"清洗后的目录（默认 {default_input}）")
    parser.add_argument("--output-dir", type=Path, default=default_output, help=f"输出目录（默认 {default_output}）")
    parser.add_argument("--parent-size", type=int, default=1200)
    parser.add_argument("--child-size", type=int, default=300)
    parser.add_argument("--overlap", type=int, default=50)
    parser.add_argument("--min-size", type=int, default=50)
    args = parser.parse_args()

    print(f"输入目录: {args.input_dir}")
    print(f"参数: parent={args.parent_size}, child={args.child_size}, overlap={args.overlap}, min_size={args.min_size}")
    children, parents, per_file = process_documents(
        args.input_dir, args.parent_size, args.child_size, args.overlap, args.min_size
    )
    export_chunks(children, parents, per_file, args.output_dir)


if __name__ == "__main__":
    main()
