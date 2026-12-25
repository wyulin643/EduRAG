"""多模态数据处理入口：从 PDF / 图片 / PPTX / DOCX 中抽取文本 + 图片 OCR。

支持范围：
  - PDF ：PyMuPDF 抽取文本 + 页面大图 OCR（宽/高超过页面比例阈值，默认 0.6/0.6）
  - 图片：png / jpg / jpeg / bmp / webp / tiff，RapidOCR 识别文字
  - PPTX：文本框 + 表格 + 图片 OCR（支持组合形状）
  - DOCX：正文段落/表格 + 内嵌图片 OCR

输出（默认 <EDU_DATA_DIR>/processed/multimodal/）：
  - <原文件名>.txt          提取出的文本（文本 + OCR 文本）
  - multimodal_manifest.json 文件清单与处理摘要
  - multimodal_stats.json    统计信息
  可选：--save-images 把提取到的图片保存到 <MULTIMODAL_IMAGES_DIR>

用法：
    ~/miniconda3/envs/EduRAG/bin/python ~/IT/EduRAG/scripts/multimodal_process.py
    ~/miniconda3/envs/EduRAG/bin/python ~/IT/EduRAG/scripts/multimodal_process.py --input-dir <dir> --no-ocr
    ~/miniconda3/envs/EduRAG/bin/python ~/IT/EduRAG/scripts/multimodal_process.py --save-images
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime
from io import BytesIO
from pathlib import Path

_ROOT_DIR = Path(__file__).resolve().parents[1]
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))
# 同目录下的 clean_docs 提供归一化/文档文本抽取辅助
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from common.settings import settings  # noqa: E402

try:
    from clean_docs import load_docx, load_md, normalize_text
except Exception:  # pragma: no cover - 独立运行兜底
    def normalize_text(text: str) -> str:  # type: ignore
        return text.replace("\r\n", "\n").replace("\r", "\n")

    def load_docx(path: Path) -> str:  # type: ignore
        raise RuntimeError("无法导入 clean_docs.load_docx")

    def load_md(path: Path) -> str:  # type: ignore
        return path.read_text(encoding="utf-8")

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tiff", ".tif"}
SUPPORTED_EXTS = {".pdf", ".pptx", ".docx", ".md", ".txt"} | IMAGE_EXTS

_ocr_instance = None


def get_ocr():
    """懒加载 RapidOCR（onnxruntime CPU 版）。"""
    global _ocr_instance
    if _ocr_instance is None:
        from rapidocr_onnxruntime import RapidOCR

        _ocr_instance = RapidOCR()
    return _ocr_instance


def ocr_image(image, use_ocr: bool) -> list[str]:
    """对 numpy/PIL 图像做 OCR，返回识别出的文本行。"""
    if not use_ocr:
        return []
    import numpy as np
    from PIL import Image

    if isinstance(image, Image.Image):
        image = np.array(image.convert("RGB"))
    elif isinstance(image, str):
        image = np.array(Image.open(image).convert("RGB"))
    result, _ = get_ocr()(image)
    if not result:
        return []
    return [line[1] for line in result if len(line) > 1 and line[1]]


def _save_bytes(data: bytes, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _save_pixmap(pix, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pix.save(str(path))


def _pixmap_to_rgb_array(pix):
    """把 PyMuPDF Pixmap 转成 RGB numpy 数组（处理 alpha/CMYK）。"""
    import fitz
    import numpy as np

    if pix.colorspace is None or pix.colorspace.n not in (1, 3):
        pix = fitz.Pixmap(fitz.csRGB, pix)
    if pix.alpha:
        pix = fitz.Pixmap(fitz.csRGB, pix)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if arr.shape[2] == 4:
        arr = arr[:, :, :3]
    elif arr.shape[2] == 2:
        arr = arr[:, :, 0]
    return arr


# ---------------- PDF ----------------
def process_pdf(path: Path, use_ocr: bool, save_images: bool, images_dir: Path, stem: str) -> dict:
    import fitz
    import numpy as np
    from PIL import Image

    doc = fitz.open(str(path))
    text_parts: list[str] = []
    ocr_lines = 0
    ocr_images = 0
    saved: list[str] = []
    try:
        for page_index, page in enumerate(doc):
            page_text = page.get_text("text")
            if page_text:
                text_parts.append(page_text)
            if not use_ocr:
                continue
            img_index = 0
            for img in page.get_image_info(xrefs=True):
                xref = img.get("xref")
                if not xref:
                    continue
                bbox = img.get("bbox")
                if not bbox:
                    continue
                width_ratio = (bbox[2] - bbox[0]) / max(page.rect.width, 1)
                height_ratio = (bbox[3] - bbox[1]) / max(page.rect.height, 1)
                if (
                    width_ratio < settings.multimodal_pdf_ocr_width_ratio
                    or height_ratio < settings.multimodal_pdf_ocr_height_ratio
                ):
                    continue
                try:
                    pix = fitz.Pixmap(doc, xref)
                except Exception:
                    continue
                arr = _pixmap_to_rgb_array(pix)
                if int(page.rotation) != 0:
                    angle = -int(page.rotation) if hasattr(Image, "rotate") else 0
                    arr = np.array(Image.fromarray(arr).rotate(angle, expand=True))
                if save_images:
                    out = images_dir / f"{stem}_p{page_index + 1}_img{img_index}.png"
                    Image.fromarray(arr).save(out)
                    saved.append(out.name)
                ocr_text = ocr_image(arr, use_ocr=True)
                if ocr_text:
                    ocr_lines += len(ocr_text)
                    ocr_images += 1
                    text_parts.append("\n".join(ocr_text))
                img_index += 1
    finally:
        doc.close()
    text = normalize_text("\n".join(text_parts))
    return {"text": text, "ocr_images": ocr_images, "ocr_lines": ocr_lines, "saved_images": saved}


# ---------------- 图片 ----------------
def process_image(path: Path, use_ocr: bool, save_images: bool, images_dir: Path, stem: str) -> dict:
    from PIL import Image

    text = ""
    ocr_lines = 0
    saved: list[str] = []
    if use_ocr:
        lines = ocr_image(str(path), use_ocr=True)
        ocr_lines = len(lines)
        text = "\n".join(lines)
    if save_images:
        out = images_dir / f"{stem}{path.suffix.lower()}"
        images_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, out)
        saved.append(out.name)
    return {"text": normalize_text(text), "ocr_images": 1 if use_ocr else 0, "ocr_lines": ocr_lines, "saved_images": saved}


# ---------------- PPTX ----------------
def process_pptx(path: Path, use_ocr: bool, save_images: bool, images_dir: Path, stem: str) -> dict:
    from PIL import Image
    from pptx import Presentation

    prs = Presentation(str(path))
    parts: list[str] = []
    ocr_lines = 0
    ocr_images = 0
    saved: list[str] = []
    img_counter = 0

    def handle_shape(shape) -> None:
        nonlocal ocr_lines, ocr_images, img_counter
        if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
            t = shape.text_frame.text.strip()
            if t:
                parts.append(t)
        if getattr(shape, "has_table", False) and shape.has_table:
            for row in shape.table.rows:
                for cell in row.cells:
                    t = cell.text.strip()
                    if t:
                        parts.append(t)
        # shape_type == 13 (PICTURE)；兼容较新 python-pptx 的 shape.image
        is_picture = getattr(shape, "shape_type", None) == 13 or hasattr(shape, "image")
        if is_picture:
            try:
                blob = shape.image.blob
            except Exception:
                return
            image = Image.open(BytesIO(blob)).convert("RGB")
            img_counter += 1
            if save_images:
                out = images_dir / f"{stem}_img{img_counter}.png"
                out.parent.mkdir(parents=True, exist_ok=True)
                image.save(out)
                saved.append(out.name)
            if use_ocr:
                lines = ocr_image(image, use_ocr=True)
                if lines:
                    ocr_images += 1
                    ocr_lines += len(lines)
                    parts.append("\n".join(lines))
        # 组合形状递归
        if getattr(shape, "shape_type", None) == 6 and hasattr(shape, "shapes"):
            for child in shape.shapes:
                handle_shape(child)

    for slide in prs.slides:
        shapes = sorted(slide.shapes, key=lambda x: (getattr(x, "top", 0), getattr(x, "left", 0)))
        for shape in shapes:
            handle_shape(shape)
    return {
        "text": normalize_text("\n".join(parts)),
        "ocr_images": ocr_images,
        "ocr_lines": ocr_lines,
        "saved_images": saved,
    }


# ---------------- DOCX ----------------
def process_docx(path: Path, use_ocr: bool, save_images: bool, images_dir: Path, stem: str) -> dict:
    from PIL import Image
    from docx import Document

    text = load_docx(path)
    parts = [text]
    ocr_lines = 0
    ocr_images = 0
    saved: list[str] = []
    if use_ocr or save_images:
        doc = Document(str(path))
        img_counter = 0
        for part in doc.part.related_parts.values():
            content_type = getattr(part, "content_type", "")
            if not content_type.startswith("image/"):
                continue
            blob = getattr(part, "blob", None)
            if not blob:
                continue
            try:
                image = Image.open(BytesIO(blob)).convert("RGB")
            except Exception:
                continue
            img_counter += 1
            if save_images:
                out = images_dir / f"{stem}_img{img_counter}.png"
                out.parent.mkdir(parents=True, exist_ok=True)
                image.save(out)
                saved.append(out.name)
            if use_ocr:
                lines = ocr_image(image, use_ocr=True)
                if lines:
                    ocr_images += 1
                    ocr_lines += len(lines)
                    parts.append("\n".join(lines))
    return {
        "text": normalize_text("\n".join(parts)),
        "ocr_images": ocr_images,
        "ocr_lines": ocr_lines,
        "saved_images": saved,
    }


PROCESSORS = {
    ".pdf": process_pdf,
    ".pptx": process_pptx,
    ".docx": process_docx,
}


def main() -> None:
    parser = argparse.ArgumentParser(description="EduRAG 多模态数据处理入口（PDF/图片/PPTX/DOCX 文本 + OCR）")
    parser.add_argument("--input-dir", type=Path, default=Path(settings.multimodal_input_dir))
    parser.add_argument("--output-dir", type=Path, default=Path(settings.multimodal_output_dir))
    parser.add_argument("--no-ocr", action="store_true", help="关闭 OCR（只抽文本）")
    parser.add_argument("--save-images", action="store_true", help="保存 PDF/PPTX/DOCX 中提取到的图片")
    parser.add_argument("--images-dir", type=Path, default=Path(settings.multimodal_images_dir))
    args = parser.parse_args()

    if not settings.multimodal_enabled:
        print("[skip] MULTIMODAL_ENABLED=false，已关闭多模态数据处理入口")
        return

    use_ocr = settings.multimodal_ocr_enabled and not args.no_ocr
    save_images = bool(args.save_images or settings.multimodal_save_images)
    input_dir: Path = args.input_dir
    output_dir: Path = args.output_dir
    images_dir: Path = args.images_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    if save_images:
        images_dir.mkdir(parents=True, exist_ok=True)

    manifest: list[dict] = []
    stats = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "input_dir": str(input_dir),
        "output_dir": str(output_dir),
        "ocr_enabled": use_ocr,
        "save_images": save_images,
        "files": {},
    }

    if not input_dir.exists():
        print(f"[error] 输入目录不存在: {input_dir}")
        return

    for path in sorted(input_dir.iterdir()):
        if not path.is_file():
            continue
        ext = path.suffix.lower()
        if ext not in SUPPORTED_EXTS:
            print(f"[skip] 不支持的文件: {path.name}")
            continue

        if ext in IMAGE_EXTS:
            result = process_image(path, use_ocr, save_images, images_dir, path.stem)
        elif ext in (".md", ".txt"):
            text = load_md(path) if ext == ".md" else normalize_text(path.read_text(encoding="utf-8"))
            result = {"text": text, "ocr_images": 0, "ocr_lines": 0, "saved_images": []}
        else:
            result = PROCESSORS[ext](path, use_ocr, save_images, images_dir, path.stem)

        clean_name = path.name + ".txt"
        out_path = output_dir / clean_name
        out_path.write_text(result["text"], encoding="utf-8")

        entry = {
            "output_file": clean_name,
            "source_file": path.name,
            "type": ext.lstrip("."),
            "text_chars": len(result["text"]),
            "ocr_images": result["ocr_images"],
            "ocr_lines": result["ocr_lines"],
            "saved_images": result["saved_images"],
        }
        manifest.append(entry)
        stats["files"][path.name] = entry
        print(
            f"[multimodal] {path.name} -> {clean_name}: chars={len(result['text'])}, "
            f"ocr_images={result['ocr_images']}, ocr_lines={result['ocr_lines']}"
        )

    (output_dir / "multimodal_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output_dir / "multimodal_stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n[out] {output_dir}")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
