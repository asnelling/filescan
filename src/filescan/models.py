"""Shared Pydantic data models. See SPEC.md for field definitions."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class FileGroup(str, Enum):
    image = "image"
    document = "document"
    text = "text"
    office = "office"
    code = "code"
    archive = "archive"
    other = "other"


class FileStatus(str, Enum):
    pending = "pending"
    processing = "processing"
    done = "done"
    error = "error"
    skipped = "skipped"


class Category(str, Enum):
    photo = "photo"
    receipt = "receipt"
    document = "document"
    code = "code"
    media = "media"
    archive = "archive"
    unknown = "unknown"


class DiscoveredFile(BaseModel):
    path: str
    filename: str
    extension: str
    file_group: FileGroup
    size_bytes: int
    mtime_utc: datetime
    sha256: str


class ClassificationResult(BaseModel):
    category: Category
    subcategory: Optional[str] = None
    confidence: float = Field(ge=0.0, le=1.0)
    description: Optional[str] = None
    tags: list[str] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    model: str
    raw_response: Optional[str] = None
