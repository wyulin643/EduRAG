"""文档清洗脚本：把 EduData 原始文档清洗成纯文本（输出到数据目录，不写进代码项目）。

清洗内容：
  - PDF ：PyMuPDF 抽文本 -> 部首字符规范化（⽬→目、⻓→长 等）-> 按标题/句末标点把视觉断行合并成段落
  - DOCX：逐段提取（还原 <w:br/> 软换行为 \n）-> 规范化 -> 超长"大纲"段落按编号 `N.` 断行
  - MD  ：规范化 -> 把内嵌的 HTML <table> 转成纯文本行（`模块 | 技术要点`）-> 去掉 <html><body> 残留标签

输入：<EDU_DATA_DIR>/rag_qa/data/ai_data/
输出：<EDU_DATA_DIR>/processed/clean/
        - <原文件名>.txt    （如 LLM基础知识.pdf.txt）
        - clean_manifest.json（清洗文件 -> 原始文件 / source 的映射）
        - clean_stats.json

用法：
    ~/miniconda3/envs/EduRAG/bin/python ~/IT/EduRAG/scripts/clean_docs.py
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

_ROOT_DIR = Path(__file__).resolve().parents[1]
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from common.settings import settings  # noqa: E402

# CJK Radicals Supplement 里 NFKC 不会转换的简化部首（PDF 字体映射会产生这些字符）
_RADICAL_MAP = {
    "⻬": "齐",
    "⻢": "马",
    "⻆": "角",
    "⻓": "长",
    "⻅": "见",
    "⻜": "飞",
}


def normalize_text(text: str) -> str:
    """文本规范化：部首字符修复 + 统一换行符 + 清理空白行。"""
    out = []
    for ch in text:
        if ch in _RADICAL_MAP:
            ch = _RADICAL_MAP[ch]
        elif 0x2E80 <= ord(ch) <= 0x2FDF:  # CJK Radicals Supplement + Kangxi Radicals
            ch = unicodedata.normalize("NFKC", ch) or ch
        out.append(ch)
    text = "".join(out)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n[ \t]+\n", "\n", text)
    return text


# ---------------- PDF ----------------
_PDF_HEAD_RE = re.compile(
    r"^(\d+(\.\d+)*\s|[一二三四五六七八九十]+[、.]|第[一二三四五六七八九十\d]+[章节部分]|学习目标|LLM背景)"
)
_PDF_END_PUNCT = ("。", "！", "？", "：", ":", "；", ";")


def clean_pdf_text(raw_text: str) -> str:
    """把 PDF 的逐行文本合并成段落（标题/句末标点处另起一段）。"""
    text = normalize_text(raw_text)
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    paras: list[str] = []
    buf = ""
    for ln in lines:
        if not buf:
            buf = ln
            continue
        if _PDF_HEAD_RE.match(ln) or buf.endswith(_PDF_END_PUNCT):
            paras.append(buf)
            buf = ln
        else:
            sep = " " if (buf[-1].isascii() and buf[-1].isalnum() and ln[0].isascii() and ln[0].isalnum()) else ""
            buf += sep + ln
    if buf:
        paras.append(buf)
    return "\n\n".join(paras) + "\n"


def load_pdf(path: Path) -> str:
    import fitz

    doc = fitz.open(str(path))
    try:
        raw = "".join(page.get_text("text") + "\n" for page in doc)
    finally:
        doc.close()
    return clean_pdf_text(raw)


# ---------------- DOCX ----------------
def _paragraph_text(paragraph) -> str:
    """取段落文本，并把 Word 的软换行 <w:br/> 还原成换行（python-docx 的 paragraph.text 会丢掉它）。"""
    from docx.oxml.ns import qn

    parts: list[str] = []
    for node in paragraph._p.iter():
        if node.tag == qn("w:t"):
            parts.append(node.text or "")
        elif node.tag in (qn("w:br"), qn("w:cr")):
            parts.append("\n")
        elif node.tag == qn("w:tab"):
            parts.append("\t")
    return "".join(parts)


def _break_numbering(s: str) -> str:
    """在 "1.xxx 2.xxx" 这种编号前断行（排除 1.0 这类小数/版本号）。"""
    return re.sub(r"(?<!\d)(?=\d{1,2}\.(?!\d))", "\n", s)


def load_docx(path: Path) -> str:
    from docx import Document as DocxDocument
    from docx.document import Document as Docu2
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    from docx.table import Table, _Cell
    from docx.text.paragraph import Paragraph

    def iter_block_items(parent):
        if isinstance(parent, Docu2):
            parent_elm = parent.element.body
        elif isinstance(parent, _Cell):
            parent_elm = parent._tc
        else:
            raise ValueError("unsupported parent type")
        for child in parent_elm.iterchildren():
            if isinstance(child, CT_P):
                yield Paragraph(child, parent)
            elif isinstance(child, CT_Tbl):
                yield Table(child, parent)

    doc = DocxDocument(str(path))
    lines: list[str] = []
    for block in iter_block_items(doc):
        if isinstance(block, Paragraph):
            text = normalize_text(_paragraph_text(block)).strip()
        elif isinstance(block, Table):
            pieces = []
            for row in block.rows:
                for cell in row.cells:
                    for p in cell.paragraphs:
                        pieces.append(normalize_text(_paragraph_text(p)).strip())
            text = "\n".join(x for x in pieces if x)
        else:
            continue
        if not text:
            continue
        # 超长大纲段落按编号断行；短段落保持原样
        for ln in _break_numbering(text).split("\n"):
            ln = ln.strip()
            if ln:
                lines.append(ln)
    return "\n".join(lines) + "\n"


# ---------------- MD ----------------
def clean_md_text(text: str) -> str:
    from bs4 import BeautifulSoup

    text = normalize_text(text)

    def table_to_lines(table_html: str) -> str:
        soup = BeautifulSoup(table_html, "html.parser")
        rows = []
        for tr in soup.find_all("tr"):
            cells = [re.sub(r"\s+", " ", td.get_text(" ", strip=True)).strip() for td in tr.find_all(["td", "th"])]
            cells = [c for c in cells if c]
            if cells:
                rows.append(" | ".join(cells))
        return "\n" + "\n".join(rows) + "\n"

    text = re.sub(r"<table.*?</table>", lambda m: table_to_lines(m.group(0)), text, flags=re.S | re.I)
    # 去掉表格外层残留的 <html><body> 包装标签
    text = re.sub(r"</?(?:html|body)[^>]*>", "", text, flags=re.I)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


def load_md(path: Path) -> str:
    return clean_md_text(path.read_text(encoding="utf-8"))


# ---------------- 主流程 ----------------
CLEANERS = {".pdf": load_pdf, ".docx": load_docx, ".md": load_md, ".txt": lambda p: normalize_text(p.read_text(encoding="utf-8"))}


def main() -> None:
    default_input = Path(settings.edu_data_dir) / "rag_qa" / "data" / "ai_data"
    default_output = Path(settings.edu_data_dir) / "processed" / "clean"

    parser = argparse.ArgumentParser(description="EduRAG 文档清洗（输出纯文本到数据目录）")
    parser.add_argument("--input-dir", type=Path, default=default_input)
    parser.add_argument("--output-dir", type=Path, default=default_output)
    args = parser.parse_args()

    input_dir: Path = args.input_dir
    output_dir: Path = args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    source = input_dir.name.replace("_data", "")
    manifest = []
    stats = {"generated_at": datetime.now().isoformat(timespec="seconds"), "source_dir": str(input_dir), "files": {}}

    for path in sorted(input_dir.iterdir()):
        if not path.is_file():
            continue
        cleaner = CLEANERS.get(path.suffix.lower())
        if not cleaner:
            print(f"[skip] 不支持的文件: {path.name}")
            continue
        raw_chars = len(path.read_text(encoding="utf-8", errors="ignore")) if path.suffix.lower() in (".md", ".txt") else None
        cleaned = cleaner(path)
        clean_name = path.name + ".txt"
        out_path = output_dir / clean_name
        out_path.write_text(cleaned, encoding="utf-8")

        lines = [ln for ln in cleaned.split("\n") if ln.strip()]
        lens = [len(ln) for ln in lines]
        stats["files"][path.name] = {
            "clean_file": clean_name,
            "clean_chars": len(cleaned),
            "lines": len(lines),
            "max_line_len": max(lens) if lens else 0,
            "lines_over_300": sum(1 for x in lens if x > 300),
        }
        manifest.append(
            {
                "clean_file": clean_name,
                "source_file": path.name,
                "file_name": path.name,
                "source": source,
                "type": path.suffix.lower().lstrip("."),
            }
        )
        print(f"[clean] {path.name} -> {clean_name}: {len(cleaned)} chars, {len(lines)} lines, max_line={max(lens) if lens else 0}")

    (output_dir / "clean_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (output_dir / "clean_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[out] {output_dir}")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
