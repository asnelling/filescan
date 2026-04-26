# filescan

A local CLI tool for organising messy file archives. It scans a directory, classifies every file using a locally-running AI model, and writes the results to a SQLite database — without touching your original files.

Designed for going through old personal archives: family photos, receipts, tax documents, and everything else that accumulates over the years.

## Features

- **Local-first** — no internet connection required; uses [Ollama](https://ollama.com) for AI classification
- **Safe** — source files are never modified; all output goes to a separate database and report directory
- **Resumable** — interrupted scans pick up where they left off using file hashes
- **Comprehensive** — handles images (EXIF, receipt detection), PDFs, Office documents, text files, code, and archives

## Prerequisites

- Python 3.11+
- [Ollama](https://ollama.com) running locally (`ollama serve`)
- A vision-capable model pulled, e.g. `ollama pull moondream`
- `tesseract-ocr` installed for OCR fallback:
  ```bash
  # Ubuntu/Debian
  sudo apt install tesseract-ocr

  # macOS
  brew install tesseract
  ```

## Installation

```bash
pip install filescan
```

## Quick start

```bash
# Start Ollama in a separate terminal
ollama serve

# Scan a directory
filescan scan ~/old-archive --db ./archive.db --output ./reports

# Check progress
filescan status --db ./archive.db

# Generate reports
filescan report --db ./archive.db --output ./reports
```

## Commands

### `filescan scan`

```
filescan scan <source> [options]

Arguments:
  source          Directory to scan (read-only)

Options:
  --db PATH       SQLite database path (default: filescan.db)
  --output PATH   Write CSV/JSON reports here after scanning
  --model TEXT    Ollama model to use (default: llava)
  --extensions    Comma-separated extensions to include (default: all)
  --workers INT   Parallel classification workers (default: 2)
  --dry-run       Discover and hash files only, skip AI classification
  --reset         Re-classify all files, ignoring prior results
```

### `filescan status`

Show a summary of scan progress and category breakdown.

```bash
filescan status --db ./archive.db
```

### `filescan report`

Generate output reports from a completed (or partial) scan.

```bash
filescan report --db ./archive.db --output ./reports
```

Reports written to `--output`:

```
reports/
  report.json          Full export
  report.csv           Flat CSV, one row per file
  by_category/
    photo/people.csv
    receipt/retail.csv
    document/tax.csv
    ...
  flagged/
    contains_pii.csv
    financial.csv
    sensitive.csv
```

### `filescan reset`

Reset file statuses so they will be re-processed on the next scan.

```bash
filescan reset --db ./archive.db              # reset all
filescan reset --db ./archive.db --errors-only  # reset only errored files
```

## Configuration

Optional TOML config file at `./filescan.toml` or `~/.config/filescan/config.toml`. CLI flags take precedence over config file values.

```toml
[filescan]
db = "filescan.db"
model = "moondream"
workers = 2
ollama_url = "http://localhost:11434"
ollama_timeout = 300

[filescan.scan]
skip_extensions = [".DS_Store", "Thumbs.db"]
max_file_size_mb = 500
```

All settings can also be set via environment variables with the `FILESCAN_` prefix:

```bash
FILESCAN_MODEL=llava FILESCAN_OLLAMA_TIMEOUT=600 filescan scan ~/archive
```

## Supported file types

| Group | Extensions |
|---|---|
| Image | jpg, jpeg, png, gif, bmp, tiff, webp, heic, heif |
| Document | pdf |
| Text | txt, md, csv, log, json, xml, yaml, toml, ini |
| Office | doc, docx, xls, xlsx, ppt, pptx, odt |
| Code | py, js, ts, sh, html, css, rs, go, java, c, cpp |
| Archive | zip, tar, gz, bz2, xz, 7z, rar |

Files with other extensions are recorded in the database but not classified.

## Development

```bash
git clone <repo>
cd filescan

python -m venv .venv
source .venv/bin/activate

pip install -r requirements-dev.txt
pip install -e .

pytest
```

## Publishing a release

1. Update `version` in `pyproject.toml`
2. Commit and push
3. Create and push a version tag:
   ```bash
   git tag v0.2.0
   git push origin v0.2.0
   ```

The [publish workflow](.github/workflows/publish.yml) runs tests, builds the package, and uploads to PyPI automatically.

**First-time PyPI setup** (trusted publishing — no API token needed):

1. Create the project on [pypi.org](https://pypi.org)
2. Go to the project → *Publishing* → *Add a new publisher*
3. Enter your GitHub repository and set the workflow filename to `publish.yml` and environment to `pypi`
4. Create a `pypi` environment in your GitHub repository settings (*Settings → Environments*)

## License

MIT
