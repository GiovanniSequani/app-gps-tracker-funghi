from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest
import xarray as xr

from backend.src.publication.index_history import (
    build_index_history_dataset,
    decode_index_history_chunk,
    history_dates,
    index_history_dtype,
)
from backend.src.publication.supabase import IndexHistoryPublisher


def write_index(root: Path, item: date, value: float, *, rows: int = 3, cols: int = 4) -> Path:
    lat = 45.6015 + np.arange(rows, dtype=np.float64) * 0.003
    lon = 10.4015 + np.arange(cols, dtype=np.float64) * 0.003
    porcini = np.arange(rows * cols, dtype=np.float32).reshape(rows, cols) + value
    finferli = porcini + np.float32(0.125)
    dataset = xr.Dataset(
        {
            "porcini_score": (("lat", "lon"), porcini),
            "finferli_score": (("lat", "lon"), finferli),
        },
        coords={"lat": lat, "lon": lon},
        attrs={"target_date": item.isoformat()},
    )
    path = root / f"funghi_index_{item.isoformat()}.nc"
    dataset.to_netcdf(path)
    return path


def test_history_dates_cover_d_minus_27_through_d() -> None:
    dates = history_dates("2026-08-24")

    assert len(dates) == 28
    assert dates[0].isoformat() == "2026-07-28"
    assert dates[-1].isoformat() == "2026-08-24"
    assert all(right - left == timedelta(days=1) for left, right in zip(dates, dates[1:]))


def test_index_history_round_trip_preserves_scores_and_missing_day(tmp_path: Path) -> None:
    index_dir = tmp_path / "index"
    index_dir.mkdir()
    end = date(2026, 8, 24)
    write_index(index_dir, end - timedelta(days=2), 10.0)
    # The middle day deliberately has no NetCDF and must remain a gap.
    latest_path = write_index(index_dir, end, 20.0)

    dataset = build_index_history_dataset(
        index_dir,
        tmp_path / "out",
        index_date=end.isoformat(),
        day_count=3,
        chunk_size=2,
    )

    assert len(dataset.chunks) == 4
    assert dataset.manifest["dates"] == ["2026-08-22", "2026-08-23", "2026-08-24"]
    assert dataset.manifest["missing_dates"] == ["2026-08-23"]
    assert dataset.manifest["available_dates"] == ["2026-08-22", "2026-08-24"]
    assert dataset.total_raw_chunk_bytes == 3 * 4 * index_history_dtype(3).itemsize
    first = dataset.chunks[0]
    decoded = decode_index_history_chunk(
        (dataset.output_dir / first.relative_path).read_bytes(),
        first.rows,
        first.cols,
        3,
    )
    with xr.open_dataset(latest_path) as latest:
        assert decoded["porcini_score"][0, 0, 2].tobytes() == np.float32(
            latest["porcini_score"].values[0, 0]
        ).tobytes()
        assert decoded["finferli_score"][0, 0, 2].tobytes() == np.float32(
            latest["finferli_score"].values[0, 0]
        ).tobytes()
    assert np.isnan(decoded["porcini_score"][:, :, 1]).all()
    assert np.isnan(decoded["finferli_score"][:, :, 1]).all()
    assert dataset.cell_for_coordinate(45.6015, 10.4015) == (0, 0)

    manifest = dataset.manifest
    assert manifest["rows"] == 3
    assert manifest["cols"] == 4
    assert manifest["step_deg"] == 0.003
    assert manifest["chunk_count"] == 4
    assert manifest["binary_layout"]["bytes_per_cell_uncompressed"] == 24
    assert [field["offset_bytes"] for field in manifest["binary_layout"]["fields"]] == [0, 12]
    assert all(len(item["sha256"]) == 64 for item in manifest["chunks"])
    assert not (dataset.output_dir / ".scores.tmp").exists()


class FakeStorageClient:
    def __init__(self, *, fail_path: str | None = None) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.calls: list[tuple[str, str]] = []
        self.fail_path = fail_path

    def storage_get(self, bucket: str, remote_path: str) -> bytes | None:
        self.calls.append((bucket, remote_path))
        return self.objects.get((bucket, remote_path))

    def storage_upload(
        self,
        bucket: str,
        remote_path: str,
        payload: bytes,
        *,
        content_type: str,
        cache_control: str,
    ) -> None:
        self.calls.append((bucket, remote_path))
        if remote_path == self.fail_path:
            raise RuntimeError("temporary upload failure")
        self.objects[(bucket, remote_path)] = payload

    def storage_delete(self, bucket: str, remote_paths: list[str]) -> None:
        for path in remote_paths:
            self.calls.append((bucket, path))
            self.objects.pop((bucket, path), None)


def build_small_history(tmp_path: Path, end: date, value: float, output: str):
    index_dir = tmp_path / f"index-{output}"
    index_dir.mkdir()
    write_index(index_dir, end, value)
    return build_index_history_dataset(
        index_dir,
        tmp_path / output,
        index_date=end.isoformat(),
        day_count=2,
        chunk_size=2,
    )


def test_index_history_publication_is_atomic_idempotent_and_cleans_old_version(
    tmp_path: Path,
) -> None:
    end = date(2026, 8, 24)
    first = build_small_history(tmp_path, end, 10.0, "out1")
    second = build_small_history(tmp_path, end, 20.0, "out2")
    client = FakeStorageClient()
    client.objects[("tiles", "tile_sets.json")] = b"keep"
    publisher = IndexHistoryPublisher(client)

    result1 = publisher.publish(first)
    unchanged = publisher.publish(first)
    replaced = publisher.publish(second)

    assert result1.action == "published"
    assert unchanged.action == "unchanged"
    assert replaced.deleted_objects == len(first.chunks) + 1
    current = json.loads(client.objects[("index-history", "current.json")])
    assert current["version"] == second.version
    assert current["day_count"] == 2
    assert client.objects[("tiles", "tile_sets.json")] == b"keep"
    assert all(bucket == "index-history" for bucket, _ in client.calls if bucket != "tiles")


def test_index_history_incomplete_upload_keeps_previous_pointer(tmp_path: Path) -> None:
    dataset = build_small_history(tmp_path, date(2026, 8, 24), 10.0, "out")
    first_path = f"{dataset.version}/{dataset.chunks[0].relative_path}"
    client = FakeStorageClient(fail_path=first_path)
    old = b'{"version":"old","index_date":"2026-08-23","manifest_path":"old/manifest.json"}\n'
    client.objects[("index-history", "current.json")] = old
    client.objects[("index-history", "old/manifest.json")] = b'{"chunks":[]}\n'

    with pytest.raises(RuntimeError, match="upload failure"):
        IndexHistoryPublisher(client).publish(dataset)

    assert client.objects[("index-history", "current.json")] == old


def test_index_history_older_date_cannot_replace_current(tmp_path: Path) -> None:
    dataset = build_small_history(tmp_path, date(2026, 8, 23), 10.0, "out")
    client = FakeStorageClient()
    current = b'{"version":"newer","index_date":"2026-08-24","manifest_path":"new/manifest.json"}\n'
    client.objects[("index-history", "current.json")] = current

    result = IndexHistoryPublisher(client).publish(dataset)

    assert result.action == "skipped_older"
    assert client.objects[("index-history", "current.json")] == current


def test_history_retry_finishes_cleanup_after_pointer_switch(tmp_path: Path) -> None:
    first = build_small_history(tmp_path, date(2026, 10, 21), 10.0, "out1")
    second = build_small_history(tmp_path, date(2026, 10, 22), 20.0, "out2")
    client = FakeStorageClient()
    publisher = IndexHistoryPublisher(client)
    publisher.publish(first)
    delete = client.storage_delete
    def fail_delete(*args):
        raise RuntimeError("offline during cleanup")
    client.storage_delete = fail_delete
    with pytest.raises(RuntimeError, match="offline"):
        publisher.publish(second)
    assert json.loads(client.objects[("index-history", "current.json")])["version"] == second.version
    client.storage_delete = delete
    client.calls.clear()
    result = publisher.publish(second)
    assert result.action == "unchanged"
    assert result.deleted_objects == len(first.chunks) + 1
    assert not any(path.startswith(first.version + "/") for bucket, path in client.objects)
    assert all(("index-history", second.version + "/" + c.relative_path) in client.objects for c in second.chunks)
