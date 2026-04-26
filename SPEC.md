# File Categorizer — Specification

## Overview

A local CLI application that scans a directory of files, extracts metadata and content, classifies each file using a local AI model, and persists results in a SQLite database. The original files are never modified. The tool is designed for processing large personal archives (photos, documents, receipts, tax files) to aid manual review and long-term storage decisions.

---

## Guiding Principles

- **Local first**: no network calls, no cloud APIs, no telemetry
- **Safe**: source files and directories are read-only; all writes go to a separate database and optional destination directory
- **Resumable**: interrupted runs pick up where they left off using file hashes
- **Spec-driven**: implementation follows this document; changes to behaviour must be reflected here first

---

## CLI Interface

All commands are invoked as `python -m filescan <command> [options]` or via the `filescan` entry point.

### `scan`

```
filescan scan <source> [options]

Arguments:
  source                Path to the directory to scan (read-only)

Options:
  --db PATH             Path to the SQLite database file (default: ./filescan.db)
  --output PATH         Destination directory for output reports and optional copies
  --model TEXT          Ollama model to use for classification (default: llava)
  --extensions TEXT     Comma-separated list of extensions to include (default: all supported)
  --workers INT         Number of parallel classification workers (default: 2)
  --dry-run             Discover and hash files, skip AI classification
  --reset               Re-classify all files, ignoring prior results
```

Behaviour:
1. Recursively discover all files under `source`
2. For each file, compute a SHA-256 hash and check the database
3. Skip files whose hash is already present with status `done` (unless `--reset`)
4. Extract metadata appropriate to the file type
5. Run AI classification via Ollama
6. Write results to the database
7. Print a live progress summary to stdout

### `status`

```
filescan status [options]

Options:
  --db PATH             Path to the database (default: ./filescan.db)
```

Prints a summary table: total files, done, pending, errored, by category.

### `report`

```
filescan report [options]

Options:
  --db PATH             Path to the database (default: ./filescan.db)
  --format TEXT         Output format: table (default), json, csv
  --category TEXT       Filter by category
  --output PATH         Write report to file instead of stdout
```

### `reset`

```
filescan reset [options]

Options:
  --db PATH             Path to the database (default: ./filescan.db)
  --errors-only         Reset only files with status 'error'
```

Marks matching records as `pending` so they will be re-processed on the next `scan`.

---

## File Discovery

- Recursively walk the source directory using `os.walk`
- Skip hidden files and directories (names starting with `.`)
- Skip symlinks
- Record: absolute path, filename, extension (lowercased), file size (bytes), last-modified timestamp (UTC), SHA-256 hash of file contents

Supported file type groups:

| Group      | Extensions |
|------------|-----------|
| image      | jpg, jpeg, png, gif, bmp, tiff, tif, webp, heic, heif |
| document   | pdf |
| text       | txt, md, csv, log, json, xml, yaml, yml, toml, ini, cfg |
| office     | doc, docx, xls, xlsx, ppt, pptx, odt, ods, odp |
| code       | py, js, ts, sh, bash, zsh, html, css, rs, go, java, c, cpp, h |
| archive    | zip, tar, gz, bz2, xz, 7z, rar |
| other      | everything else |

Files in the `other` group are recorded in the database with minimal metadata and no AI classification attempted.

---

## Metadata Extraction

Metadata extraction is performed before AI classification and stored in the `file_metadata` table as key-value pairs.

### Images

- Dimensions (width × height) via Pillow
- EXIF data if present: date taken, GPS coordinates (stored as strings, not parsed further), camera make/model
- Colour mode (RGB, RGBA, greyscale, etc.)

### PDFs

- Page count via `pdfplumber`
- Full text extraction (all pages concatenated, whitespace-normalised)
- If text extraction yields fewer than 50 characters per page on average, flag as `ocr_needed`

### Text files

- Character count and line count
- Encoding detection via `chardet`
- First 2000 characters of content (used as context for classification)

### Office files

- Attempt text extraction via `python-docx` (docx), `openpyxl` (xlsx), `python-pptx` (pptx)
- Extract first 2000 characters of readable text

### Archives

- List top-level contents (file names only, not sizes) via `zipfile` / `tarfile`
- Do not extract or read archive contents

### Code files

- Language determined by extension
- First 1000 characters of content

---

## AI Classification

Classification is performed by sending a structured prompt to a locally running Ollama instance.

### Connection

- Default endpoint: `http://localhost:11434`
- If Ollama is not reachable at startup, print a clear error and exit
- Timeout per request: 120 seconds

### Model requirements

The default model is `llava` (multimodal, supports images and text). A text-only fallback model `mistral` is used for non-image files if configured.

### Input construction

For images:
- Encode the image as base64
- Resize to a maximum of 1024px on the longest side before encoding (preserving aspect ratio) to reduce token usage
- Include extracted EXIF metadata in the prompt context

For text-based files:
- Include the first 2000 characters of extracted text in the prompt
- Include filename and extension as context

### Prompt structure

System prompt (constant):
```
You are a file classification assistant. Your job is to analyse files from a personal archive and classify them into structured categories. Always respond with valid JSON matching the schema provided. Be concise and accurate.
```

User prompt template:
```
Classify this file.

Filename: {filename}
File type: {file_type}
{metadata_context}

{content_or_image}

Respond with JSON matching this exact schema:
{
  "category": "<primary category>",
  "subcategory": "<subcategory>",
  "confidence": <0.0-1.0>,
  "description": "<one sentence description>",
  "tags": ["<tag1>", "<tag2>"],
  "flags": ["<flag1>"]
}
```

### Categories and subcategories

| category | subcategories |
|---|---|
| photo | people, landscape, event, food, object, screenshot, other |
| receipt | retail, restaurant, travel, medical, utility, other |
| document | tax, legal, financial, medical, insurance, correspondence, manual, form, other |
| code | script, config, data, other |
| media | video, audio, other |
| archive | backup, project, other |
| unknown | — |

### Flags

The AI may include zero or more of the following flags in its response:

- `contains_pii` — personally identifiable information visible (faces, names, addresses, IDs)
- `financial` — monetary amounts, account numbers, or financial records
- `sensitive` — content the user may want to handle with special care
- `low_quality` — image is blurry, corrupted, or otherwise hard to interpret
- `ocr_needed` — text is present as an image and was not extracted

### Response parsing

- Parse the JSON response strictly
- If parsing fails, retry once with a simplified prompt
- If the second attempt fails, record status as `error` with the raw response stored for debugging
- Validate that `category` is one of the known values; if not, set to `unknown`
- Validate `confidence` is a float between 0 and 1; default to 0.5 if missing or invalid

---

## Database Schema

All data lives in a single SQLite file. The schema is created on first run and migrated automatically using a version table.

```sql
CREATE TABLE schema_version (
    version INTEGER NOT NULL
);

CREATE TABLE files (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    path        TEXT NOT NULL UNIQUE,
    filename    TEXT NOT NULL,
    extension   TEXT NOT NULL,
    file_group  TEXT NOT NULL,
    size_bytes  INTEGER NOT NULL,
    mtime_utc   TEXT NOT NULL,
    sha256      TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending',
    -- status: pending | processing | done | error | skipped
    error_msg   TEXT,
    discovered_at TEXT NOT NULL,
    processed_at  TEXT
);

CREATE TABLE file_metadata (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id  INTEGER NOT NULL REFERENCES files(id),
    key      TEXT NOT NULL,
    value    TEXT
);

CREATE TABLE classifications (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id      INTEGER NOT NULL REFERENCES files(id),
    category     TEXT NOT NULL,
    subcategory  TEXT,
    confidence   REAL NOT NULL,
    description  TEXT,
    model        TEXT NOT NULL,
    raw_response TEXT,
    classified_at TEXT NOT NULL
);

CREATE TABLE tags (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id  INTEGER NOT NULL REFERENCES files(id),
    tag      TEXT NOT NULL
);

CREATE TABLE flags (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id  INTEGER NOT NULL REFERENCES files(id),
    flag     TEXT NOT NULL
);

CREATE INDEX idx_files_sha256  ON files(sha256);
CREATE INDEX idx_files_status  ON files(status);
CREATE INDEX idx_files_group   ON files(file_group);
CREATE INDEX idx_tags_file     ON tags(file_id);
CREATE INDEX idx_flags_file    ON flags(file_id);
CREATE INDEX idx_class_file    ON classifications(file_id);
```

---

## Resumability

- On each run, files are hashed before any other processing
- A file with a matching SHA-256 already in the database with `status = done` is skipped
- Files with `status = processing` (set at start of classification) are treated as interrupted and re-processed
- Files with `status = error` are skipped unless `--reset` or `--errors-only` is passed to `reset`
- The database is written atomically per file: metadata and classification are committed in a single transaction

---

## Progress Reporting

During a `scan` run, print a live summary line that updates in place:

```
[##########----------] 50% | 500/1000 files | done: 480 | errors: 20 | elapsed: 2m14s | eta: 2m10s
```

At completion, print a category breakdown table:

```
Category       Count   % of total
-----------  -------  ----------
photo            320       64.0%
  people         120       24.0%
  event           80       16.0%
  other          120       24.0%
receipt           60       12.0%
document          80       16.0%
unknown           40        8.0%
-----------  -------  ----------
Total            500      100.0%
```

---

## Output Directory

If `--output` is provided, after scanning the application writes a structured report:

```
<output>/
  report.json        Full database export in JSON
  report.csv         Flat CSV with one row per file
  by_category/
    photo/
      people.csv
      event.csv
      ...
    receipt/
      ...
    document/
      ...
  flagged/
    contains_pii.csv
    financial.csv
    sensitive.csv
```

CSV columns: `path`, `filename`, `category`, `subcategory`, `confidence`, `description`, `tags`, `flags`, `size_bytes`, `mtime_utc`

The application does **not** copy or move files unless a future `--copy` flag is explicitly added (out of scope for v1).

---

## Error Handling

- File read errors (permissions, corruption): record as `error`, log to stderr, continue
- Ollama timeout: record as `error` with `timeout` message, continue
- Ollama not available: exit immediately with a helpful message pointing to `ollama serve`
- Database locked: retry up to 5 times with exponential backoff before failing
- Keyboard interrupt (Ctrl-C): finish the current file, flush the database, print progress summary, exit cleanly

---

## Configuration File

Optional TOML config file at `./filescan.toml` or `~/.config/filescan/config.toml`. CLI flags take precedence.

```toml
[filescan]
db = "filescan.db"
model = "llava"
workers = 2
ollama_url = "http://localhost:11434"

[filescan.scan]
skip_extensions = [".DS_Store", "Thumbs.db"]
max_file_size_mb = 500
```

---

## Out of Scope (v1)

- Copying or moving files to organised folders
- Deduplication across files
- Face recognition or named-entity extraction
- Web UI
- Windows support (Linux/macOS only)
