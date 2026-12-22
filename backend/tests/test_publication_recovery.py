from argparse import Namespace
from unittest.mock import Mock

import pytest
import requests

from backend.scripts import run_daily_fungus_pipeline as daily
from backend.src.publication import recovery
from backend.src.publication.supabase import SupabaseClient


def options(**kwargs):
    values = dict(python="python", env_file="backend/.env", skip_tiles=False,
                  skip_index_data_publication=False, skip_weather_publication=False,
                  skip_index_history_publication=False, skip_tile_cleanup=False,
                  upload_only_tiles=False, tiles_workers=12, tile_zooms=[3, 4],
                  tile_retention_days=30)
    return Namespace(**(values | kwargs))


@pytest.mark.parametrize("failure", range(8))
def test_resume_every_stage_without_repeating_completed_work(tmp_path, failure):
    path = tmp_path / "journal.json"
    tasks = daily.publication_tasks(options(), ["2026-10-22"])
    assert len(tasks) == 8
    journal = recovery.PublicationJournal(path)
    journal.plan(tasks)
    calls = []
    def interrupted(command):
        calls.append(command)
        if len(calls) == failure + 1:
            raise KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        journal.run(interrupted)
    resumed = recovery.PublicationJournal(path)
    assert resumed.state["tasks"] == tasks[failure:]
    remaining = []
    resumed.run(remaining.append)
    assert remaining == [t["command"] for t in tasks[failure:]]
    assert recovery.PublicationJournal(path).state["tasks"] == []


def test_new_day_waits_for_previous_upload_and_cleanup(tmp_path):
    journal = recovery.PublicationJournal(tmp_path / "journal.json")
    old = daily.publication_tasks(options(), ["2026-10-22"])[5:]
    journal.plan(old)
    with pytest.raises(RuntimeError, match="Finish pending"):
        journal.plan(daily.publication_tasks(options(), ["2026-10-23"]))
    calls = []
    journal.run(calls.append)
    journal.plan(daily.publication_tasks(options(), ["2026-10-23"]))
    journal.run(calls.append)
    assert calls[:len(old)] == [t["command"] for t in old]
    assert calls[len(old)][-1] == "backend/.env"


def test_skip_flag_does_not_discard_pending_work(tmp_path):
    journal = recovery.PublicationJournal(tmp_path / "journal.json")
    journal.plan([{"stage": "index-history", "date": "2026-10-22", "command": ["history"]}])
    with pytest.raises(RuntimeError, match="skip flags"):
        journal.run(Mock(), {"index-history"})
    assert len(recovery.PublicationJournal(journal.path).state["tasks"]) == 1


def test_crash_after_command_before_ack_repeats_idempotently(tmp_path, monkeypatch):
    path = tmp_path / "journal.json"
    journal = recovery.PublicationJournal(path)
    journal.plan([{"stage": "tiles", "date": "2026-10-22", "command": ["tiles"]}])
    original = recovery.atomic_json
    monkeypatch.setattr(recovery, "atomic_json", Mock(side_effect=OSError("disk failure")))
    calls = []
    with pytest.raises(OSError):
        journal.run(calls.append)
    monkeypatch.setattr(recovery, "atomic_json", original)
    recovery.PublicationJournal(path).run(calls.append)
    assert calls == [["tiles"], ["tiles"]]


def test_no_work_has_no_dataset_checks_and_skip_tiles_is_local_only():
    assert [t["stage"] for t in daily.publication_tasks(options(), [])] == ["cleanup", "cleanup"]
    assert [t["stage"] for t in daily.publication_tasks(options(skip_tiles=True), ["2026-10-22"])] == ["index"]


@pytest.mark.parametrize("already_current", [False, True])
def test_legacy_reconciliation_only_once(tmp_path, monkeypatch, already_current):
    from backend.src.publication import supabase
    journal = recovery.PublicationJournal(tmp_path / "journal.json")
    monkeypatch.setattr(daily, "latest_fully_published_date", lambda: "2026-10-22")
    index = tmp_path / "index.nc"
    index.touch()
    monkeypatch.setattr(daily, "index_path_for", lambda date: index)
    client = Mock()
    client.storage_get.return_value = b'{"index_date":"2026-10-22"}' if already_current else None
    client.rest_select.return_value = [{"index_date": "2026-10-22"}] if already_current else []
    monkeypatch.setattr(supabase.SupabaseClient, "from_env", lambda _: client)
    remote = Mock(return_value="2026-10-22")
    monkeypatch.setattr(supabase, "latest_tile_index_date", remote)
    commands = []
    monkeypatch.setattr(daily, "run_cmd", commands.append)
    daily.reconcile_legacy_publication(options(), journal)
    expected = 2 if already_current else 5
    assert len(commands) == expected
    assert not any("backend.scripts.index.run_index_pipeline" in c for c in commands)
    daily.reconcile_legacy_publication(options(), recovery.PublicationJournal(journal.path))
    assert len(commands) == expected
    remote.assert_called_once()


@pytest.mark.parametrize("status", [520, 521, 522, 523, 524])
def test_cloudflare_gateway_errors_are_retried(monkeypatch, status):
    import backend.src.publication.supabase as module
    monkeypatch.setattr(module.time, "sleep", lambda _: None)
    first, second = requests.Response(), requests.Response()
    first.status_code, first._content = status, b"gateway unavailable"
    second.status_code, second._content = 200, b"ok"
    session = Mock()
    session.request.side_effect = [first, second]
    client = SupabaseClient("https://example.invalid", "test", session=session)
    assert client.request("POST", "/storage/v1/object/index-history/test", data=b"test").status_code == 200
    assert session.request.call_count == 2


def test_cleanup_receipt_survives_rebuild_and_protects_current(tmp_path):
    directory = tmp_path / "new"
    directory.mkdir()
    paths = ["old/chunks/a.bin", "old/manifest.json"]
    recovery.save_cleanup(directory, "index-history", "new", paths)
    directory.rmdir()  # the dataset builder can safely recreate its directory
    client = Mock()
    assert recovery.resume_cleanup(directory, client, "index-history", {"version": "old"}) == 0
    client.storage_delete.assert_not_called()
    client.storage_delete.side_effect = RuntimeError("network")
    with pytest.raises(RuntimeError):
        recovery.resume_cleanup(directory, client, "index-history", {"version": "new"})
    assert (tmp_path / "cleanup_pending.json").exists()
    client.storage_delete.side_effect = None
    assert recovery.resume_cleanup(directory, client, "index-history", {"version": "new"}) == 2
    assert not (tmp_path / "cleanup_pending.json").exists()


def test_daily_resumes_before_meteo_even_when_meteo_fails(tmp_path, monkeypatch):
    import sys
    path = tmp_path / "journal.json"
    journal = recovery.PublicationJournal(path)
    journal.state["reconciled"] = True
    journal.plan([{"stage": "index-history", "date": "2026-10-22", "command": ["resume-history"]}])
    monkeypatch.setattr(daily, "STATE_PATH", path)
    bat = tmp_path / "meteo.bat"
    bat.touch()
    monkeypatch.setattr(sys, "argv", ["daily", "--meteo-bat", str(bat)])
    calls = []
    def run(command):
        calls.append(command)
        if command[0] == "cmd":
            raise RuntimeError("meteo unavailable")
    monkeypatch.setattr(daily, "run_cmd", run)
    with pytest.raises(RuntimeError, match="meteo unavailable"):
        daily._main()
    assert calls[0] == ["resume-history"]
    assert recovery.PublicationJournal(path).state["tasks"] == []


def test_daily_resumes_history_then_publishes_new_day(tmp_path, monkeypatch):
    import sys
    path = tmp_path / "journal.json"
    journal = recovery.PublicationJournal(path)
    journal.state["reconciled"] = True
    journal.plan([{"stage": "index-history", "date": "2026-10-22", "command": ["old-history"]}])
    monkeypatch.setattr(daily, "STATE_PATH", path)
    monkeypatch.setattr(sys, "argv", ["daily", "--skip-meteo"])
    monkeypatch.setattr(daily, "latest_icon_series", lambda: tmp_path / "weather.nc")
    monkeypatch.setattr(daily, "load_rolling_metadata", lambda _: ("2026-10-23", None))
    monkeypatch.setattr(daily, "load_processed_runs_from_hourly_buffer", lambda _: {"2026102321"})
    monkeypatch.setattr(daily, "latest_fully_published_date", lambda: "2026-10-22")
    monkeypatch.setattr(daily, "publishable_unpublished_dates_until", lambda *a, **kw: ["2026-10-23"])
    monkeypatch.setattr(daily, "print_meteo_recent_coverage", lambda _: None)
    calls = []
    monkeypatch.setattr(daily, "run_cmd", calls.append)
    daily._main()
    assert calls[0] == ["old-history"]
    assert len(calls) == 9
    index = next(c for c in calls if "backend.scripts.index.run_index_pipeline" in c)
    assert index[-1] == "2026-10-23"
    assert recovery.PublicationJournal(path).state["tasks"] == []
