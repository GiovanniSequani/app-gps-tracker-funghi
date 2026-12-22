from __future__ import annotations

import io
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from backend.scripts.pipeline_logging import format_cmd, is_superfluous_log_line, run_logged_main


def test_format_cmd_compacts_python_module_command() -> None:
    cmd = [
        r"C:\Program Files\Python312\python.exe",
        "-m",
        "backend.scripts.index.run_index_pipeline",
        "--date",
        "2026-06-29",
    ]

    assert format_cmd(cmd) == "python -m backend.scripts.index.run_index_pipeline --date 2026-06-29"


def test_compact_log_filter_removes_progress_noise() -> None:
    assert is_superfluous_log_line("0...10...20...100 - done.\n") is True
    assert is_superfluous_log_line("  round=1 250/3325 total_ok=250 round_fail=0\n") is True
    assert is_superfluous_log_line("[GET] https://example.test/file.grib2.bz2\n") is True
    assert is_superfluous_log_line("[STEP 002]\n") is True


def test_compact_log_filter_keeps_decision_and_failure_lines() -> None:
    assert is_superfluous_log_line("[WARN] 04 non ha prodotto daily candidates\n") is False
    assert is_superfluous_log_line("[FAIL] tile HTTP 504\n") is False
    assert is_superfluous_log_line("[PUBLISH] Publishing day(s): ['2026-06-29']\n") is False


def test_pipeline_log_does_not_render_sensitive_exception_text(tmp_path: Path) -> None:
    secret = "user@example.test token=secret-token lat=46.12 storage/user.gpx.gz"
    output = io.StringIO()

    def fail() -> None:
        raise RuntimeError(secret)

    with redirect_stdout(output), redirect_stderr(output):
        try:
            run_logged_main("privacy", fail, log_dir=tmp_path)
        except SystemExit as exc:
            assert exc.code == 1
        else:  # pragma: no cover - defensive assertion
            raise AssertionError("run_logged_main must stop on an exception")

    written = next(tmp_path.glob("*_privacy.log")).read_text(encoding="utf-8")
    assert "[PIPELINE ERROR] error=RuntimeError" in written
    assert secret not in written
    assert secret not in output.getvalue()


def test_mobile_sources_do_not_log_route_or_coordinate_payloads() -> None:
    root = Path(__file__).resolve().parents[2]
    db_source = (root / "mobile" / "db.ts").read_text(encoding="utf-8")
    app_source = (root / "mobile" / "App.tsx").read_text(encoding="utf-8")

    assert "Inserted route ${route_id} with path" not in db_source
    assert "Inserted waypoint for route" not in db_source
    assert "centerCoordinate: nextCommand.centerCoordinate" not in app_source
    assert "console.warn('[gps-recovery] Recovery non disponibile:', err)" not in app_source
