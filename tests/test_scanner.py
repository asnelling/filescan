"""Tests for file discovery and hashing."""

from pathlib import Path

from filescan.scanner import discover
from filescan.models import FileGroup


def test_discover_basic(tmp_path: Path) -> None:
    (tmp_path / "photo.jpg").write_bytes(b"\xff\xd8\xff" + b"\x00" * 100)
    (tmp_path / "notes.txt").write_text("hello world")
    (tmp_path / ".hidden").write_text("skip me")

    found = list(discover(tmp_path))
    names = {f.filename for f in found}

    assert "photo.jpg" in names
    assert "notes.txt" in names
    assert ".hidden" not in names


def test_discover_group_assignment(tmp_path: Path) -> None:
    (tmp_path / "script.py").write_text("print('hi')")
    (tmp_path / "archive.zip").write_bytes(b"PK\x03\x04")

    found = {f.filename: f for f in discover(tmp_path)}
    assert found["script.py"].file_group == FileGroup.code
    assert found["archive.zip"].file_group == FileGroup.archive


def test_discover_skips_symlinks(tmp_path: Path) -> None:
    real = tmp_path / "real.txt"
    real.write_text("real")
    link = tmp_path / "link.txt"
    link.symlink_to(real)

    found = list(discover(tmp_path))
    assert all(f.filename != "link.txt" for f in found)


def test_discover_skips_hidden_dirs(tmp_path: Path) -> None:
    hidden = tmp_path / ".git"
    hidden.mkdir()
    (hidden / "config").write_text("data")

    found = list(discover(tmp_path))
    assert not any(".git" in f.path for f in found)


def test_sha256_consistent(tmp_path: Path) -> None:
    f = tmp_path / "file.txt"
    f.write_text("consistent content")

    results = list(discover(tmp_path))
    assert len(results) == 1
    assert len(results[0].sha256) == 64
