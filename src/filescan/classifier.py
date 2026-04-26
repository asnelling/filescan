"""Ollama communication and prompt construction. See SPEC.md § AI Classification."""

from __future__ import annotations

import base64
import json
from io import BytesIO
from pathlib import Path
from typing import Any, Optional

import httpx
from PIL import Image

from .models import Category, ClassificationResult, FileGroup

_SYSTEM_PROMPT = (
    "You are a file classification assistant. Your job is to analyse files from a personal "
    "archive and classify them into structured categories. Always respond with valid JSON "
    "matching the schema provided. Be concise and accurate."
)

_USER_TEMPLATE = """\
Classify this file.

Filename: {filename}
File type: {file_type}
{metadata_context}
{content_section}
Respond with JSON matching this exact schema:
{{
  "category": "<primary category>",
  "subcategory": "<subcategory>",
  "confidence": <0.0-1.0>,
  "description": "<one sentence description>",
  "tags": ["<tag1>", "<tag2>"],
  "flags": ["<flag1>"]
}}

Valid categories: photo, receipt, document, code, media, archive, unknown
"""

_MAX_IMAGE_PX = 1024


class OllamaError(RuntimeError):
    pass


class Classifier:
    def __init__(self, ollama_url: str, model: str, timeout: float = 300.0) -> None:
        self.url = ollama_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self._client = httpx.Client(timeout=timeout)

    def check_connection(self) -> None:
        try:
            resp = self._client.get(f"{self.url}/api/tags")
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise OllamaError(
                f"Cannot reach Ollama at {self.url}. Start it with: ollama serve\n({exc})"
            ) from exc

    def classify(
        self,
        path: Path,
        file_group: FileGroup,
        metadata: dict[str, str],
    ) -> ClassificationResult:
        messages = self._build_messages(path, file_group, metadata)
        raw = self._call(messages)

        result = _parse_response(raw, self.model)
        if result is None:
            # Retry with simplified prompt
            simplified = self._build_messages(path, file_group, {}, simplified=True)
            raw2 = self._call(simplified)
            result = _parse_response(raw2, self.model)

        if result is None:
            return ClassificationResult(
                category=Category.unknown,
                confidence=0.0,
                model=self.model,
                raw_response=raw,
            )

        return result

    def _build_messages(
        self,
        path: Path,
        file_group: FileGroup,
        metadata: dict[str, str],
        simplified: bool = False,
    ) -> list[dict[str, Any]]:
        filename = path.name
        file_type = file_group.value

        meta_lines = [f"{k}: {v}" for k, v in metadata.items() if k != "text_preview"]
        metadata_context = "\n".join(meta_lines) if meta_lines else ""

        images: list[str] = []

        if file_group == FileGroup.image and not simplified:
            try:
                b64 = _encode_image(path)
                images.append(b64)
                content_section = "(image attached)"
            except Exception:
                content_section = ""
        else:
            preview = metadata.get("text_preview", "")
            content_section = f"Content preview:\n{preview}" if preview else ""

        user_text = _USER_TEMPLATE.format(
            filename=filename,
            file_type=file_type,
            metadata_context=metadata_context,
            content_section=content_section,
        )

        user_msg: dict[str, Any] = {"role": "user", "content": user_text}
        if images:
            user_msg["images"] = images

        return [
            {"role": "system", "content": _SYSTEM_PROMPT},
            user_msg,
        ]

    def _call(self, messages: list[dict[str, Any]]) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
        }
        try:
            resp = self._client.post(f"{self.url}/api/chat", json=payload)
            resp.raise_for_status()
        except httpx.TimeoutException as exc:
            raise OllamaError(f"timeout after {self.timeout:.0f}s") from exc
        except httpx.HTTPError as exc:
            raise OllamaError(f"HTTP error: {exc}") from exc

        data = resp.json()
        return data.get("message", {}).get("content", "")

    def close(self) -> None:
        self._client.close()


def _encode_image(path: Path) -> str:
    with Image.open(path) as img:
        img.thumbnail((_MAX_IMAGE_PX, _MAX_IMAGE_PX))
        buf = BytesIO()
        fmt = img.format or "JPEG"
        if fmt not in {"JPEG", "PNG", "GIF", "WEBP"}:
            fmt = "JPEG"
        img.save(buf, format=fmt)
        return base64.b64encode(buf.getvalue()).decode()


def _parse_response(raw: str, model: str) -> Optional[ClassificationResult]:
    text = raw.strip()
    # Strip markdown code fences if present
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None

    try:
        category_str = data.get("category", "unknown")
        try:
            category = Category(category_str)
        except ValueError:
            category = Category.unknown

        confidence = float(data.get("confidence", 0.5))
        confidence = max(0.0, min(1.0, confidence))

        return ClassificationResult(
            category=category,
            subcategory=data.get("subcategory"),
            confidence=confidence,
            description=data.get("description"),
            tags=data.get("tags", []),
            flags=data.get("flags", []),
            model=model,
            raw_response=raw,
        )
    except Exception:
        return None
