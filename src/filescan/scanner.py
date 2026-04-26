"""File discovery and hashing. See SPEC.md § File Discovery."""

from __future__ import annotations

import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Generator

from .models import DiscoveredFile, FileGroup

_GROUP_MAP: dict[str, FileGroup] = {
    ext: group
    for group, exts in {
        FileGroup.image:    {"jpg", "jpeg", "png", "gif", "bmp", "tiff", "tif", "webp", "heic", "heif"},
        FileGroup.document: {"pdf"},
        FileGroup.text:     {"txt", "md", "csv", "log", "json", "xml", "yaml", "yml", "toml", "ini", "cfg"},
        FileGroup.office:   {"doc", "docx", "xls", "xlsx", "ppt", "pptx", "odt", "ods", "odp"},
        FileGroup.code:     {"py", "js", "ts", "sh", "bash", "zsh", "html", "css", "rs", "go", "java", "c", "cpp", "h"},
        FileGroup.archive:  {"zip", "tar", "gz", "bz2", "xz", "7z", "rar"},
    }.items()
    for ext in exts
}


def _file_group(extension: str) -> FileGroup:
    return _GROUP_MAP.get(extension.lstrip(".").lower(), FileGroup.other)


def _sha256(path: Path, chunk: int = 65536) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while data := f.read(chunk):
            h.update(data)
    return h.hexdigest()


def discover(
    root: Path,
    skip_extensions: set[str] | None = None,
    max_size_bytes: int | None = None,
) -> Generator[DiscoveredFile, None, None]:
    skip = {s.lstrip(".").lower() for s in (skip_extensions or set())}

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]

        for name in filenames:
            if name.startswith("."):
                continue

            full = Path(dirpath) / name
            if full.is_symlink():
                continue

            ext = full.suffix.lstrip(".").lower()
            if ext in skip:
                continue

            try:
                stat = full.stat()
            except OSError:
                continue

            size = stat.st_size
            if max_size_bytes is not None and size > max_size_bytes:
                continue

            try:
                digest = _sha256(full)
            except OSError:
                continue

            mtime = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)

            yield DiscoveredFile(
                path=str(full),
                filename=name,
                extension=full.suffix.lower(),
                file_group=_file_group(ext),
                size_bytes=size,
                mtime_utc=mtime,
                sha256=digest,
            )
