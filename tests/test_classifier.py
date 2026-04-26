"""Tests for response parsing (no real Ollama calls)."""

from filescan.classifier import _parse_response
from filescan.models import Category


def test_parse_valid_response() -> None:
    raw = '{"category": "photo", "subcategory": "people", "confidence": 0.9, "description": "A portrait", "tags": ["person"], "flags": []}'
    result = _parse_response(raw, "llava")
    assert result is not None
    assert result.category == Category.photo
    assert result.confidence == 0.9
    assert result.tags == ["person"]


def test_parse_markdown_fenced() -> None:
    raw = '```json\n{"category": "receipt", "confidence": 0.8, "tags": [], "flags": []}\n```'
    result = _parse_response(raw, "llava")
    assert result is not None
    assert result.category == Category.receipt


def test_parse_unknown_category_falls_back() -> None:
    raw = '{"category": "invoice", "confidence": 0.7, "tags": [], "flags": []}'
    result = _parse_response(raw, "llava")
    assert result is not None
    assert result.category == Category.unknown


def test_parse_clamps_confidence() -> None:
    raw = '{"category": "document", "confidence": 1.5, "tags": [], "flags": []}'
    result = _parse_response(raw, "llava")
    assert result is not None
    assert result.confidence == 1.0


def test_parse_invalid_json_returns_none() -> None:
    assert _parse_response("not json at all", "llava") is None


def test_parse_missing_confidence_defaults() -> None:
    raw = '{"category": "photo", "tags": [], "flags": []}'
    result = _parse_response(raw, "llava")
    assert result is not None
    assert result.confidence == 0.5
