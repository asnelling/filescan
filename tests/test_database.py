"""Tests for SQLite persistence."""

from datetime import datetime, timezone
from pathlib import Path

import pytest

from filescan.database import Database
from filescan.models import Category, ClassificationResult, DiscoveredFile, FileGroup, FileStatus


def _make_file(path: str = "/tmp/test.jpg", sha256: str = "abc123") -> DiscoveredFile:
    return DiscoveredFile(
        path=path,
        filename=Path(path).name,
        extension=".jpg",
        file_group=FileGroup.image,
        size_bytes=1024,
        mtime_utc=datetime(2024, 1, 1, tzinfo=timezone.utc),
        sha256=sha256,
    )


@pytest.fixture()
def db(tmp_path: Path) -> Database:
    d = Database(tmp_path / "test.db")
    d.connect()
    yield d
    d.close()


def test_upsert_and_status(db: Database) -> None:
    f = _make_file()
    file_id = db.upsert_file(f)
    assert file_id > 0
    assert db.get_file_status(f.sha256) == "pending"


def test_set_status(db: Database) -> None:
    f = _make_file()
    file_id = db.upsert_file(f)
    db.set_status(file_id, FileStatus.done)
    assert db.get_file_status(f.sha256) == "done"


def test_save_and_retrieve_classification(db: Database) -> None:
    f = _make_file()
    file_id = db.upsert_file(f)

    result = ClassificationResult(
        category=Category.photo,
        subcategory="people",
        confidence=0.95,
        description="A family photo",
        tags=["family", "outdoor"],
        flags=["contains_pii"],
        model="llava",
    )
    db.save_classification(file_id, result)
    db.set_status(file_id, FileStatus.done)

    summary = db.category_summary()
    assert any(r["category"] == "photo" for r in summary)


def test_reset_to_pending(db: Database) -> None:
    f = _make_file()
    file_id = db.upsert_file(f)
    db.set_status(file_id, FileStatus.done)
    assert db.get_file_status(f.sha256) == "done"

    db.reset_to_pending()
    assert db.get_file_status(f.sha256) == "pending"


def test_upsert_idempotent(db: Database) -> None:
    f = _make_file()
    id1 = db.upsert_file(f)
    id2 = db.upsert_file(f)
    assert id1 == id2
