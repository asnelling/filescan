"""Progress display and output report generation. See SPEC.md § Progress Reporting and Output Directory."""

from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TaskID,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)
from rich.table import Table

from .database import Database

console = Console()


def make_progress() -> Progress:
    return Progress(
        SpinnerColumn(),
        BarColumn(),
        MofNCompleteColumn(),
        TextColumn("[green]{task.fields[done]} done"),
        TextColumn("[red]{task.fields[errors]} err"),
        TimeElapsedColumn(),
        TimeRemainingColumn(),
        console=console,
        transient=False,
    )


def print_category_summary(db: Database) -> None:
    rows = db.category_summary()
    total = sum(r["n"] for r in rows)
    if total == 0:
        console.print("[yellow]No classified files found.[/yellow]")
        return

    table = Table(title="Classification Summary")
    table.add_column("Category", style="bold")
    table.add_column("Subcategory")
    table.add_column("Count", justify="right")
    table.add_column("% of total", justify="right")

    for row in rows:
        pct = f"{row['n'] / total * 100:.1f}%"
        table.add_row(row["category"], row["subcategory"] or "—", str(row["n"]), pct)

    table.add_section()
    table.add_row("Total", "", str(total), "100.0%", style="bold")
    console.print(table)


def print_status_summary(db: Database) -> None:
    summary = db.status_summary()
    table = Table(title="Scan Status")
    table.add_column("Status", style="bold")
    table.add_column("Count", justify="right")
    for status, count in sorted(summary.items()):
        table.add_row(status, str(count))
    console.print(table)


def write_reports(db: Database, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    rows = db.all_results()

    _write_json(rows, output_dir / "report.json")
    _write_csv(rows, output_dir / "report.csv")
    _write_by_category(rows, output_dir / "by_category")
    _write_flagged(rows, output_dir / "flagged")

    console.print(f"[green]Reports written to {output_dir}[/green]")


def _row_to_dict(row: Any) -> dict[str, Any]:
    return dict(zip(row.keys(), tuple(row)))


def _write_json(rows: list[Any], path: Path) -> None:
    data = [_row_to_dict(r) for r in rows]
    path.write_text(json.dumps(data, indent=2, default=str))


_CSV_FIELDS = [
    "path", "filename", "extension", "file_group", "size_bytes",
    "mtime_utc", "status", "category", "subcategory",
    "confidence", "description", "tags", "flags",
]


def _write_csv(rows: list[Any], path: Path) -> None:
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=_CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(_row_to_dict(row))


def _write_by_category(rows: list[Any], base: Path) -> None:
    grouped: dict[tuple[str, str], list[dict]] = {}
    for row in rows:
        d = _row_to_dict(row)
        cat = d.get("category") or "unknown"
        sub = d.get("subcategory") or "other"
        grouped.setdefault((cat, sub), []).append(d)

    for (cat, sub), items in grouped.items():
        out = base / cat
        out.mkdir(parents=True, exist_ok=True)
        with (out / f"{sub}.csv").open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=_CSV_FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(items)


def _write_flagged(rows: list[Any], base: Path) -> None:
    flagged: dict[str, list[dict]] = {}
    for row in rows:
        d = _row_to_dict(row)
        for flag in (d.get("flags") or "").split(","):
            flag = flag.strip()
            if flag:
                flagged.setdefault(flag, []).append(d)

    base.mkdir(parents=True, exist_ok=True)
    for flag, items in flagged.items():
        with (base / f"{flag}.csv").open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=_CSV_FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(items)
