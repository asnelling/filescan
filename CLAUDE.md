# CLAUDE.md — File Categorizer

This file tells AI assistants how to work in this repository.

## Project purpose

A local CLI tool that scans personal file archives, classifies files using a local AI model (Ollama), and persists results in SQLite. Source files are never modified.

The full specification is in `SPEC.md`. **Read SPEC.md before writing any implementation code.**

## Spec-driven development rules

1. `SPEC.md` is the source of truth. If you are unsure what a piece of code should do, look there first.
2. If you need to change behaviour, update `SPEC.md` first, then implement.
3. Do not implement features not described in `SPEC.md`. If a new feature seems necessary, describe it in a comment or note and ask.
4. Each module's top-level docstring should reference the relevant section of `SPEC.md`.

## Project layout

```
filescan/
  src/filescan/
    __init__.py
    cli.py          # Typer CLI entry points (SPEC: CLI Interface)
    config.py       # Config loading from TOML + env (SPEC: Configuration File)
    scanner.py      # File discovery and hashing (SPEC: File Discovery)
    extractor.py    # Per-type metadata extraction (SPEC: Metadata Extraction)
    classifier.py   # Ollama communication and prompt logic (SPEC: AI Classification)
    database.py     # SQLite schema and all queries (SPEC: Database Schema)
    reporter.py     # Output reports and progress display (SPEC: Output Directory)
    models.py       # Pydantic models shared across modules
  tests/
    test_scanner.py
    test_extractor.py
    test_classifier.py
    test_database.py
  SPEC.md
  CLAUDE.md
  pyproject.toml
  requirements.txt
  requirements-dev.txt
```

## Code conventions

- Python 3.11+
- Type annotations on all function signatures
- Pydantic v2 for all data models (`models.py`)
- No global mutable state; pass dependencies explicitly
- Functions should do one thing; keep them under ~50 lines
- No comments explaining *what* code does — only *why* when non-obvious
- Do not add logging unless SPEC.md calls for it; use `print()` for user-facing output and `sys.stderr` for errors

## Dependencies

Install via: `pip install -r requirements.txt`

Runtime dependencies:
- `typer` — CLI
- `pydantic` and `pydantic-settings` — models and config
- `Pillow` — image handling and resizing
- `pdfplumber` — PDF text extraction
- `pytesseract` — OCR fallback
- `python-docx` — docx extraction
- `openpyxl` — xlsx extraction
- `python-pptx` — pptx extraction
- `chardet` — encoding detection
- `httpx` — Ollama HTTP client
- `rich` — progress display and tables

Dev dependencies (requirements-dev.txt):
- `pytest`
- `pytest-cov`

## Testing

- Unit tests in `tests/`; run with `pytest`
- Tests must not make real network calls or require Ollama
- Use `tmp_path` for any filesystem fixtures
- Mock Ollama responses with static JSON fixtures

## Running locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .

# Requires Ollama running: ollama serve
filescan scan ./my-archive --db ./results.db
```
