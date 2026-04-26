"""CLI entry points. See SPEC.md § CLI Interface."""

from __future__ import annotations

import signal
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console

from .classifier import Classifier, OllamaError
from .config import load_settings
from .database import Database
from .extractor import extract
from .models import FileGroup, FileStatus
from .reporter import make_progress, print_category_summary, print_status_summary, write_reports
from .scanner import discover

app = typer.Typer(name="filescan", help="Scan and classify a file archive using local AI.")
console = Console()
err_console = Console(stderr=True)


@app.command()
def scan(
    source: Path = typer.Argument(..., help="Directory to scan (read-only)"),
    db: str = typer.Option(None, help="Path to SQLite database"),
    output: Optional[Path] = typer.Option(None, help="Destination directory for reports"),
    model: Optional[str] = typer.Option(None, help="Ollama model name"),
    extensions: Optional[str] = typer.Option(None, help="Comma-separated extensions to include"),
    workers: int = typer.Option(None, help="Parallel classification workers"),  # type: ignore[assignment]
    dry_run: bool = typer.Option(False, "--dry-run", help="Discover files only, skip classification"),
    reset: bool = typer.Option(False, "--reset", help="Re-classify all files"),
) -> None:
    """Scan a directory and classify all files."""
    cfg = load_settings()
    db_path = db or cfg.db
    model_name = model or cfg.model

    if not source.is_dir():
        err_console.print(f"[red]Error:[/red] {source} is not a directory")
        raise typer.Exit(1)

    database = Database(db_path)
    database.connect()

    if reset:
        n = database.reset_to_pending()
        console.print(f"Reset {n} file(s) to pending.")

    classifier: Optional[Classifier] = None
    if not dry_run:
        classifier = Classifier(cfg.ollama_url, model_name, timeout=float(cfg.ollama_timeout))
        try:
            classifier.check_connection()
        except OllamaError as exc:
            err_console.print(f"[red]{exc}[/red]")
            raise typer.Exit(1)

    skip = set(cfg.skip_extensions)
    if extensions:
        allowed = {e.lstrip(".").lower() for e in extensions.split(",")}
    else:
        allowed = None

    max_bytes = cfg.max_file_size_mb * 1024 * 1024

    _interrupted = False

    def _handle_sigint(sig: int, frame: object) -> None:
        nonlocal _interrupted
        _interrupted = True
        console.print("\n[yellow]Interrupt received — finishing current file…[/yellow]")

    signal.signal(signal.SIGINT, _handle_sigint)

    with make_progress() as progress:
        task = progress.add_task("Scanning…", total=None, done=0, errors=0)
        done_count = 0
        error_count = 0
        total = 0

        for file in discover(source, skip_extensions=skip, max_size_bytes=max_bytes):
            if _interrupted:
                break

            if allowed and file.extension.lstrip(".") not in allowed:
                continue

            total += 1
            progress.update(task, total=total)

            existing_status = database.get_file_status(file.sha256)
            if existing_status == FileStatus.done.value and not reset:
                done_count += 1
                progress.update(task, advance=1, done=done_count, errors=error_count)
                continue

            file_id = database.upsert_file(file)
            database.set_status(file_id, FileStatus.processing)

            metadata: dict[str, str] = {}
            if file.file_group != FileGroup.other:
                metadata = extract(Path(file.path), file.file_group)

            database.save_metadata(file_id, metadata)

            if dry_run or file.file_group == FileGroup.other or classifier is None:
                database.set_status(file_id, FileStatus.skipped)
                progress.update(task, advance=1, done=done_count, errors=error_count)
                continue

            try:
                result = classifier.classify(Path(file.path), file.file_group, metadata)
                database.save_classification(file_id, result)
                database.set_status(file_id, FileStatus.done)
                done_count += 1
            except OllamaError as exc:
                cause = type(exc.__cause__).__name__ if exc.__cause__ else "OllamaError"
                error_msg = f"{exc} ({cause})"
                database.set_status(file_id, FileStatus.error, error_msg)
                progress.console.print(
                    f"[red]ERROR[/red]  {file.filename} — {error_msg}"
                )
                error_count += 1

            progress.update(task, advance=1, done=done_count, errors=error_count)

    if classifier:
        classifier.close()

    print_category_summary(database)

    if output:
        write_reports(database, output)

    database.close()


@app.command()
def status(
    db: str = typer.Option(None, help="Path to SQLite database"),
) -> None:
    """Show scan progress summary."""
    cfg = load_settings()
    database = Database(db or cfg.db)
    database.connect()
    print_status_summary(database)
    print_category_summary(database)
    database.close()


@app.command()
def report(
    db: str = typer.Option(None, help="Path to SQLite database"),
    format: str = typer.Option("table", help="Output format: table, json, csv"),
    category: Optional[str] = typer.Option(None, help="Filter by category"),
    output: Optional[Path] = typer.Option(None, help="Write reports to this directory"),
) -> None:
    """Generate a report from the database."""
    cfg = load_settings()
    database = Database(db or cfg.db)
    database.connect()

    if output:
        write_reports(database, output)
    else:
        print_category_summary(database)

    database.close()


@app.command()
def reset(
    db: str = typer.Option(None, help="Path to SQLite database"),
    errors_only: bool = typer.Option(False, "--errors-only", help="Reset only errored files"),
) -> None:
    """Reset file statuses so they will be re-processed."""
    cfg = load_settings()
    database = Database(db or cfg.db)
    database.connect()
    n = database.reset_to_pending(errors_only=errors_only)
    console.print(f"Reset {n} file(s) to pending.")
    database.close()


if __name__ == "__main__":
    app()
