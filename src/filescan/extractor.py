"""Per-type metadata extraction. See SPEC.md § Metadata Extraction."""

from __future__ import annotations

import sys
import zipfile
import tarfile
from pathlib import Path

from .models import FileGroup

_MAX_TEXT = 2000
_MAX_CODE = 1000


def extract(path: Path, file_group: FileGroup) -> dict[str, str]:
    try:
        match file_group:
            case FileGroup.image:
                return _image(path)
            case FileGroup.document:
                return _pdf(path)
            case FileGroup.text:
                return _text(path)
            case FileGroup.office:
                return _office(path)
            case FileGroup.code:
                return _code(path)
            case FileGroup.archive:
                return _archive(path)
            case _:
                return {}
    except Exception as exc:
        return {"extraction_error": str(exc)}


def _image(path: Path) -> dict[str, str]:
    from PIL import Image
    from PIL.ExifTags import TAGS

    meta: dict[str, str] = {}
    with Image.open(path) as img:
        meta["width"] = str(img.width)
        meta["height"] = str(img.height)
        meta["mode"] = img.mode

        exif_data = img._getexif() if hasattr(img, "_getexif") else None
        if exif_data:
            for tag_id, value in exif_data.items():
                tag = TAGS.get(tag_id, str(tag_id))
                if tag in {"DateTimeOriginal", "Make", "Model", "GPSInfo"}:
                    meta[f"exif_{tag}"] = str(value)

    return meta


def _pdf(path: Path) -> dict[str, str]:
    import pdfplumber

    meta: dict[str, str] = {}
    with pdfplumber.open(path) as pdf:
        meta["page_count"] = str(len(pdf.pages))
        texts = []
        for page in pdf.pages:
            t = page.extract_text() or ""
            texts.append(t)
        full_text = "\n".join(texts)
        meta["text_preview"] = full_text[:_MAX_TEXT]

        total_chars = sum(len(t) for t in texts)
        avg_per_page = total_chars / max(len(pdf.pages), 1)
        if avg_per_page < 50:
            meta["ocr_needed"] = "true"

    return meta


def _text(path: Path) -> dict[str, str]:
    import chardet

    raw = path.read_bytes()
    detected = chardet.detect(raw)
    encoding = detected.get("encoding") or "utf-8"

    try:
        content = raw.decode(encoding, errors="replace")
    except (LookupError, UnicodeDecodeError):
        content = raw.decode("utf-8", errors="replace")

    lines = content.splitlines()
    return {
        "encoding": encoding,
        "char_count": str(len(content)),
        "line_count": str(len(lines)),
        "text_preview": content[:_MAX_TEXT],
    }


def _office(path: Path) -> dict[str, str]:
    ext = path.suffix.lower()
    try:
        if ext == ".docx":
            return _docx(path)
        elif ext in {".xlsx", ".xls"}:
            return _xlsx(path)
        elif ext in {".pptx", ".ppt"}:
            return _pptx(path)
    except Exception as exc:
        return {"extraction_error": str(exc)}
    return {}


def _docx(path: Path) -> dict[str, str]:
    from docx import Document

    doc = Document(path)
    text = "\n".join(p.text for p in doc.paragraphs)
    return {"text_preview": text[:_MAX_TEXT]}


def _xlsx(path: Path) -> dict[str, str]:
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    parts: list[str] = []
    for sheet in wb.worksheets:
        for row in sheet.iter_rows(values_only=True):
            line = "\t".join(str(c) for c in row if c is not None)
            if line:
                parts.append(line)
            if sum(len(p) for p in parts) >= _MAX_TEXT:
                break
        if sum(len(p) for p in parts) >= _MAX_TEXT:
            break
    return {"text_preview": "\n".join(parts)[:_MAX_TEXT]}


def _pptx(path: Path) -> dict[str, str]:
    from pptx import Presentation

    prs = Presentation(path)
    parts: list[str] = []
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                parts.append(shape.text_frame.text)
    return {"text_preview": "\n".join(parts)[:_MAX_TEXT]}


def _code(path: Path) -> dict[str, str]:
    ext = path.suffix.lstrip(".").lower()
    try:
        content = path.read_text(errors="replace")
    except OSError:
        return {}
    return {
        "language": ext,
        "text_preview": content[:_MAX_CODE],
    }


def _archive(path: Path) -> dict[str, str]:
    ext = path.suffix.lower()
    names: list[str] = []
    try:
        if ext == ".zip":
            with zipfile.ZipFile(path) as zf:
                names = [i.filename for i in zf.infolist() if "/" not in i.filename.rstrip("/")]
        elif ext in {".tar", ".gz", ".bz2", ".xz"}:
            with tarfile.open(path) as tf:
                names = [m.name for m in tf.getmembers() if m.name.count("/") == 0]
    except Exception:
        pass
    return {"top_level_entries": ", ".join(names[:50])}
