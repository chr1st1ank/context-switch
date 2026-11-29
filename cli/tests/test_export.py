"""Tests for the ``cosw export`` timesheet command."""

import base64
from datetime import UTC, datetime
from pathlib import Path

import pytest


def _seed(invoke) -> None:
    invoke(
        "add",
        "apollo11",
        "+module",
        "--from",
        "2026-09-08T08:00:00Z",
        "--to",
        "2026-09-08T09:30:00Z",
        "-d",
        "Module tests",
    )
    invoke(
        "add",
        "apollo11",
        "--from",
        "2026-09-09T10:00:00Z",
        "--to",
        "2026-09-09T11:00:00Z",
    )
    invoke("add", "personal", "--from", "2026-09-09T12:00:00Z", "--to", "2026-09-09T12:45:00Z")


def test_export_markdown(invoke) -> None:
    _seed(invoke)
    result = invoke("export")
    assert result.exit_code == 0
    out = result.output
    assert "# Timesheet" in out
    assert "**Name:**" in out
    assert "**Period:** 2026-09-08 – 2026-09-09" in out
    assert "| Date | Start | End | Hours | Project | Description |" in out
    assert "| apollo11 | 2.50 |" in out
    assert "| personal | 0.75 |" in out
    assert "| **Total** | **3.25** |" in out


def _seed_client_projects(invoke) -> None:
    _seed(invoke)
    for name in ("AP-11", "AP-99"):
        invoke("client-projects", "add", name)
    invoke("projects", "client-project", "apollo11", "AP-11")
    invoke("edit", "-2", "--client-project", "AP-99")


def test_export_by_client_project(invoke) -> None:
    _seed_client_projects(invoke)
    result = invoke("export", "--by-client-project")
    assert result.exit_code == 0
    out = result.output
    assert "| Date | Start | End | Hours | Client project | Description |" in out
    assert "| Client project | Hours |" in out
    assert "| AP-11 | 1.50 |" in out
    assert "| AP-99 | 1.00 |" in out
    assert "|  | 0.75 |" in out
    assert "| **Total** | **3.25** |" in out


def test_export_by_client_project_explicit_columns_win(invoke) -> None:
    _seed_client_projects(invoke)
    out = invoke("export", "--by-client-project", "--columns", "project,hours").output
    assert "| Project | Hours |" in out
    assert "| Client project | Hours |" in out


def test_export_default_grouping_ignores_client_project(invoke) -> None:
    _seed_client_projects(invoke)
    assert "| apollo11 | 2.50 |" in invoke("export").output


def test_export_by_client_project_german(invoke) -> None:
    _seed_client_projects(invoke)
    out = invoke("export", "--lang", "de", "--by-client-project").output
    assert "| Kundenprojekt | Stunden |" in out


def test_export_name(invoke) -> None:
    _seed(invoke)
    result = invoke("export", "--name", "Christian Krudewig")
    assert "**Name:** Christian Krudewig" in result.output


def test_export_period_from_filter_bounds(invoke) -> None:
    _seed(invoke)
    result = invoke("export", "--from", "2026-09-01", "--to", "2026-09-30")
    assert "**Period:** 2026-09-01 – 2026-09-30" in result.output


@pytest.mark.usefixtures("berlin_tz")
def test_export_rounds_to_whole_minutes_consistently(invoke) -> None:
    """Printed times, hours and totals all derive from minute-rounded boundaries."""
    # Berlin is UTC+2: 21:00:00-23:29:50 local, then a span starting at 23:29:50.
    invoke("add", "apollo11", "--from", "2026-09-06T19:00:00Z", "--to", "2026-09-06T21:29:50Z")
    invoke("add", "apollo11", "--from", "2026-09-06T21:29:50Z", "--to", "2026-09-06T22:10:20Z")
    result = invoke("export", "--columns", "date,start,end,hours,project")
    assert result.exit_code == 0
    assert "| 2026-09-06 | 21:00 | 23:30 | 2.50 | apollo11 |" in result.output
    assert "| 2026-09-06 | 23:30 | 24:00 | 0.50 | apollo11 |" in result.output
    assert "| 2026-09-07 | 00:00 | 00:10 | 0.17 | apollo11 |" in result.output
    assert "| **Total** | **3.17** |" in result.output


def test_export_totals_equal_sum_of_displayed_hours(invoke) -> None:
    """Three 10-minute rows show 0.17 each, so the total is 0.51, not the exact 0.50."""
    for hour in (8, 9, 10):
        invoke(
            "add",
            "apollo11",
            "--from",
            f"2026-09-08T{hour:02d}:00:00Z",
            "--to",
            f"2026-09-08T{hour:02d}:10:00Z",
        )
    result = invoke("export")
    assert result.output.count("| 0.17 |") == 3
    assert "| apollo11 | 0.51 |" in result.output
    assert "| **Total** | **0.51** |" in result.output


@pytest.mark.usefixtures("berlin_tz")
def test_export_splits_overnight_span(invoke) -> None:
    """A span crossing local midnight becomes one row per date, ending 24:00."""
    # 23:00–01:00 local in Berlin (CEST, UTC+2).
    invoke(
        "add",
        "apollo11",
        "--from",
        "2026-09-10T21:00:00Z",
        "--to",
        "2026-09-10T23:00:00Z",
    )
    result = invoke("export")
    assert result.exit_code == 0
    assert "| 2026-09-10 | 23:00 | 24:00 | 1.00 |" in result.output
    assert "| 2026-09-11 | 00:00 | 01:00 | 1.00 |" in result.output


def test_export_columns_selection_and_order(invoke) -> None:
    _seed(invoke)
    invoke("projects", "client", "apollo11", "NASA")
    result = invoke("export", "--columns", "project,client,tags,hours")
    assert result.exit_code == 0
    assert "| Project | Client | Tags | Hours |" in result.output
    assert "| apollo11 | NASA | module | 1.50 |" in result.output
    assert "| personal | — |  | 0.75 |" in result.output


def test_export_column_id(invoke) -> None:
    _seed(invoke)
    result = invoke("export", "--columns", "id,date,hours")
    assert result.exit_code == 0
    assert "| ID | Date | Hours |" in result.output


def test_export_unknown_column(invoke) -> None:
    _seed(invoke)
    result = invoke("export", "--columns", "date,bogus")
    assert result.exit_code == 2
    assert "unknown columns: bogus" in result.output


def test_export_bad_column_list(invoke) -> None:
    _seed(invoke)
    assert invoke("export", "--columns", "date,,hours").exit_code == 2
    assert invoke("export", "--columns", "date,date").exit_code == 2


def test_export_german(invoke) -> None:
    _seed(invoke)
    result = invoke("export", "--lang", "de")
    out = result.output
    assert "# Stundenzettel" in out
    assert "**Zeitraum:**" in out
    assert "**Erstellt am:**" in out
    assert "| Datum | Beginn | Ende | Stunden | Projekt | Beschreibung |" in out
    assert "| 08.09.2026 |" in out
    assert "1,50" in out
    assert "| **Gesamt** | **3,25** |" in out


def test_export_client_header(invoke) -> None:
    _seed(invoke)
    invoke("projects", "client", "apollo11", "NASA")
    result = invoke("export", "--client", "nasa")
    assert "**Client:** NASA" in result.output
    assert "personal" not in result.output


def test_export_no_client_header_for_multiple(invoke) -> None:
    _seed(invoke)
    invoke("projects", "client", "apollo11", "NASA")
    result = invoke("export", "--client", "nasa", "--client", "other")
    # 'other' is an unknown client -> error
    assert result.exit_code == 1
    result = invoke("export")
    assert "**Client:**" not in result.output


def test_export_unassigned_project(invoke) -> None:
    invoke("add", "--from", "2026-09-08T08:00:00Z", "--to", "2026-09-08T09:00:00Z")
    result = invoke("export")
    assert result.exit_code == 0
    assert "| — |" in result.output
    assert "|  | 1.00 |" in result.output


def test_export_description_pipe_escaped(invoke) -> None:
    invoke(
        "add",
        "apollo11",
        "--from",
        "2026-09-08T08:00:00Z",
        "--to",
        "2026-09-08T09:00:00Z",
        "-d",
        "a | b\nc | d",
    )
    result = invoke("export")
    assert "a \\| b c \\| d" in result.output
    assert "a | b" not in result.output


def test_export_no_spans_errors(invoke) -> None:
    result = invoke("export")
    assert result.exit_code == 1
    assert "no spans matched" in result.output


def test_export_no_spans_in_range_errors(invoke) -> None:
    _seed(invoke)
    result = invoke("export", "--from", "2020-01-01", "--to", "2020-01-02")
    assert result.exit_code == 1


def test_export_excludes_active_timer_by_default(invoke) -> None:
    _seed(invoke)
    invoke("start", "apollo11")
    result = invoke("export")
    assert "**Total** | **3.25**" in result.output
    result = invoke("export", "-c")
    assert result.exit_code == 0
    assert result.output.count("| apollo11") > 1


def test_export_filters(invoke) -> None:
    _seed(invoke)
    result = invoke("export", "-p", "apollo11")
    assert "personal" not in result.output
    result = invoke("export", "--ignore-project", "apollo11")
    assert "apollo11" not in result.output
    assert "| **Total** | **0.75** |" in result.output


def test_export_writes_markdown_file(invoke, tmp_path: Path) -> None:
    _seed(invoke)
    out = tmp_path / "sheet.md"
    result = invoke("export", "-o", str(out))
    assert result.exit_code == 0
    assert out.read_text().startswith("# Timesheet")


def test_export_writes_pdf(invoke, tmp_path: Path) -> None:
    _seed(invoke)
    invoke("projects", "client", "apollo11", "NASA")
    out = tmp_path / "sheet.pdf"
    result = invoke("export", "--client", "NASA", "--name", "Max Muster", "-o", str(out))
    assert result.exit_code == 0
    assert out.read_bytes().startswith(b"%PDF")


def test_export_signature_blank_lines(invoke, tmp_path: Path) -> None:
    _seed(invoke)
    result = invoke("export", "--signature", "-o", str(tmp_path / "sheet.pdf"))
    assert result.exit_code == 0


def test_export_signature_image(invoke, tmp_path: Path) -> None:
    _seed(invoke)
    png = tmp_path / "sig.png"
    png.write_bytes(
        base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
            "+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        )
    )
    result = invoke("export", "--signature-image", str(png), "-o", str(tmp_path / "s.pdf"))
    assert result.exit_code == 0
    assert (tmp_path / "s.pdf").read_bytes().startswith(b"%PDF")


def test_prepare_signature_crops_and_finds_baseline(tmp_path: Path) -> None:
    from cosw.timesheet import _prepare_signature
    from PIL import Image

    path = tmp_path / "sig.png"
    img = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    img.paste((0, 0, 255, 255), (10, 20, 90, 50))
    img.paste((0, 0, 255, 255), (50, 50, 53, 80))
    img.save(path)
    cropped, baseline = _prepare_signature(path)
    assert cropped.size == (80, 60)
    assert baseline == pytest.approx(0.5, abs=0.05)

    white = Image.new("RGB", (10, 10), "white")
    white.paste((0, 0, 0), (2, 2, 6, 5))
    white.save(path)
    cropped, baseline = _prepare_signature(path)
    assert cropped.size == (4, 3)
    assert baseline == 1.0

    Image.new("RGBA", (6, 6), (0, 0, 0, 0)).save(path)
    cropped, baseline = _prepare_signature(path)
    assert (cropped.size, baseline) == ((6, 6), 1.0)


def test_export_signature_options_conflict(invoke, tmp_path: Path) -> None:
    _seed(invoke)
    png = tmp_path / "sig.png"
    png.write_bytes(
        base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
            "+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        )
    )
    result = invoke(
        "export", "--signature", "--signature-image", str(png), "-o", str(tmp_path / "s.pdf")
    )
    assert result.exit_code == 2


def test_export_signature_markdown_rejected(invoke) -> None:
    _seed(invoke)
    result = invoke("export", "--signature")
    assert result.exit_code == 2
    assert "only supported for PDF" in result.output


def test_export_pdf_unicode_text(invoke, tmp_path: Path) -> None:
    """Unicode text (umlauts, dashes, emoji) renders without crashing fpdf."""
    invoke(
        "add",
        "apollo11",
        "--from",
        "2026-09-08T08:00:00Z",
        "--to",
        "2026-09-08T09:00:00Z",
        "-d",
        "Größe, Übung — test 🚀",
    )
    result = invoke("export", "-o", str(tmp_path / "sheet.pdf"))
    assert result.exit_code == 0
    assert (tmp_path / "sheet.pdf").read_bytes().startswith(b"%PDF")


def test_export_pdf_requires_output(invoke) -> None:
    _seed(invoke)
    result = invoke("export", "--format", "pdf")
    assert result.exit_code == 2
    assert "requires -o" in result.output


def test_export_unknown_extension(invoke, tmp_path: Path) -> None:
    _seed(invoke)
    result = invoke("export", "-o", str(tmp_path / "sheet.xyz"))
    assert result.exit_code == 2
    assert "cannot infer format" in result.output


def test_export_format_flag_overrides_extension(invoke, tmp_path: Path) -> None:
    _seed(invoke)
    out = tmp_path / "sheet.txt"
    result = invoke("export", "--format", "markdown", "-o", str(out))
    assert result.exit_code == 0
    assert out.read_text().startswith("# Timesheet")


def test_export_pdf_multiple_pages(invoke, tmp_path: Path) -> None:
    """A table spanning pages still renders (repeated headings, footers)."""
    for day in range(1, 45):
        date = f"2026-09-{day:02d}" if day <= 30 else f"2026-10-{day - 30:02d}"
        invoke(
            "add",
            "apollo11",
            "--from",
            f"{date}T08:00:00Z",
            "--to",
            f"{date}T09:00:00Z",
        )
    out = tmp_path / "sheet.pdf"
    result = invoke("export", "-o", str(out))
    assert result.exit_code == 0
    assert out.read_bytes().startswith(b"%PDF")


@pytest.mark.parametrize("suffix", [".md", ".pdf"])
def test_export_unwritable_output_errors(invoke, tmp_path: Path, suffix: str) -> None:
    _seed(invoke)
    result = invoke("export", "-o", str(tmp_path / "nosuchdir" / f"sheet{suffix}"))
    assert result.exit_code == 1
    assert "cannot write" in result.output


@pytest.mark.usefixtures("berlin_tz")
def test_export_golden_markdown(invoke) -> None:
    """Full-document check of the English markdown shape."""
    invoke(
        "add",
        "apollo11",
        "--from",
        "2026-09-08T08:00:00Z",
        "--to",
        "2026-09-08T09:30:00Z",
        "-d",
        "Module tests",
    )
    generated = datetime.now(UTC).astimezone().date().isoformat()
    result = invoke("export", "--name", "Christian Krudewig")
    expected = f"""# Timesheet

**Name:** Christian Krudewig
**Period:** 2026-09-08 – 2026-09-08
**Generated:** {generated}

| Date | Start | End | Hours | Project | Description |
|---|---|---|---:|---|---|
| 2026-09-08 | 10:00 | 11:30 | 1.50 | apollo11 | Module tests |

## Totals

| Project | Hours |
|---|---:|
| apollo11 | 1.50 |
| **Total** | **1.50** |
"""
    assert result.output == expected


def test_timesheet_module_is_framework_free() -> None:
    """The document module holds no CLI-framework bindings of its own."""
    import cosw.timesheet

    assert "click" not in cosw.timesheet.__dict__
