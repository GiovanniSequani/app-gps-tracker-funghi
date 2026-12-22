"""Small local write-ahead journal; no remote discovery during normal runs."""
from __future__ import annotations

import json
import os
from pathlib import Path


def atomic_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=True)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


class PublicationJournal:
    def __init__(self, path: Path):
        self.path = path
        self.exists = path.exists()
        self.state = json.loads(path.read_text()) if self.exists else {"schema": 1, "tasks": []}
        if self.state.get("schema") != 1 or not isinstance(self.state.get("tasks"), list):
            raise ValueError("Invalid daily publication journal; preserve it for recovery")

    def plan(self, tasks: list[dict]) -> None:
        if self.state["tasks"]:
            raise RuntimeError("Finish pending publications before planning another batch")
        self.state["tasks"] = [{**t, "command": list(t["command"])} for t in tasks]
        atomic_json(self.path, self.state)
        self.exists = True

    def run(self, runner, disabled: set[str] = frozenset()) -> None:
        while self.state["tasks"]:
            task = self.state["tasks"][0]
            if task["stage"] in disabled:
                raise RuntimeError("Pending publication conflicts with skip flags; rerun without those flags")
            print(f"[PUBLICATION STEP] stage={task['stage']} date={task['date']}", flush=True)
            runner(task["command"])
            # A crash before this save simply reruns the idempotent command.
            updated = {**self.state, "tasks": self.state["tasks"][1:]}
            atomic_json(self.path, updated)
            self.state = updated


def save_cleanup(directory: Path, bucket: str, version: str, paths: list[str]) -> None:
    if paths:
        atomic_json(directory.parent / "cleanup_pending.json", {
            "bucket": bucket, "version": version, "paths": sorted(set(paths)),
        })


def resume_cleanup(directory: Path, client, bucket: str, current: dict | None) -> int:
    # Builders recreate the version directory on retry; keep the receipt above it.
    path = directory.parent / "cleanup_pending.json"
    if not path.exists() or not current:
        return 0
    pending = json.loads(path.read_text())
    if pending["bucket"] != bucket:
        raise ValueError("Cleanup bucket mismatch")
    paths = pending["paths"]
    current_version = current["version"]
    if any(p.startswith(current_version + "/") for p in paths):
        return 0  # Pointer switch did not happen: never delete the current data.
    if any(".." in p or p.startswith(("/", "\\")) or "/" not in p for p in paths):
        raise ValueError("Unsafe publication cleanup path")
    client.storage_delete(bucket, paths)
    path.unlink()
    return len(paths)
