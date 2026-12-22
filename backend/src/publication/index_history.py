from __future__ import annotations

import shutil
import zlib
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import xarray as xr

from backend.src.publication.common import (
    canonical_json_bytes,
    coordinate_to_index,
    require_ascending_regular_coordinate,
    sha256_bytes,
    sha256_file,
    validate_version,
)
from backend.src.publication.index_point import INDEX_POINT_CHUNK_SIZE, INDEX_POINT_STEP_DEG


INDEX_HISTORY_DAYS = 28
INDEX_HISTORY_FIELDS = ("porcini_score", "finferli_score")


def index_history_dtype(day_count: int) -> np.dtype:
    if day_count <= 0 or day_count > INDEX_HISTORY_DAYS:
        raise ValueError(f"day_count must be in 1..{INDEX_HISTORY_DAYS}")
    return np.dtype(
        [(name, "<f4", (day_count,)) for name in INDEX_HISTORY_FIELDS],
        align=False,
    )


@dataclass(frozen=True)
class IndexHistoryChunk:
    row: int
    col: int
    row_offset: int
    col_offset: int
    rows: int
    cols: int
    relative_path: str
    byte_length: int
    raw_byte_length: int
    sha256: str


@dataclass(frozen=True)
class IndexHistoryDataset:
    version: str
    index_date: str
    output_dir: Path
    manifest: dict[str, object]
    manifest_bytes: bytes
    chunks: tuple[IndexHistoryChunk, ...]
    dataset_sha256: str

    @property
    def total_chunk_bytes(self) -> int:
        return sum(item.byte_length for item in self.chunks)

    @property
    def total_raw_chunk_bytes(self) -> int:
        return sum(item.raw_byte_length for item in self.chunks)

    def cell_for_coordinate(self, latitude: float, longitude: float) -> tuple[int, int]:
        bbox = self.manifest["bbox"]
        assert isinstance(bbox, dict)
        row = coordinate_to_index(
            latitude,
            bbox_min=float(bbox["south"]),
            bbox_max=float(bbox["north"]),
            origin=float(self.manifest["origin_lat"]),
            step=float(self.manifest["step_deg"]),
            count=int(self.manifest["rows"]),
        )
        col = coordinate_to_index(
            longitude,
            bbox_min=float(bbox["west"]),
            bbox_max=float(bbox["east"]),
            origin=float(self.manifest["origin_lon"]),
            step=float(self.manifest["step_deg"]),
            count=int(self.manifest["cols"]),
        )
        return row, col


def history_dates(index_date: str, day_count: int = INDEX_HISTORY_DAYS) -> tuple[date, ...]:
    if day_count <= 0 or day_count > INDEX_HISTORY_DAYS:
        raise ValueError(f"day_count must be in 1..{INDEX_HISTORY_DAYS}")
    end = datetime.strptime(index_date, "%Y-%m-%d").date()
    start = end - timedelta(days=day_count - 1)
    return tuple(start + timedelta(days=offset) for offset in range(day_count))


def encode_index_history_chunk(fields: dict[str, np.ndarray], day_count: int) -> bytes:
    if set(fields) != set(INDEX_HISTORY_FIELDS):
        raise ValueError(f"index history fields must be exactly {INDEX_HISTORY_FIELDS}")
    shapes = {np.asarray(fields[name]).shape for name in INDEX_HISTORY_FIELDS}
    if len(shapes) != 1:
        raise ValueError("index history chunk arrays must have identical shapes")
    shape = shapes.pop()
    if len(shape) != 3 or shape[-1] != day_count:
        raise ValueError("index history arrays must have shape (rows, cols, day_count)")
    dtype = index_history_dtype(day_count)
    encoded = np.empty(shape[:2], dtype=dtype)
    for name in INDEX_HISTORY_FIELDS:
        encoded[name] = np.asarray(fields[name], dtype="<f4")
    return zlib.compress(encoded.tobytes(order="C"), level=9)


def decode_index_history_chunk(
    payload: bytes,
    rows: int,
    cols: int,
    day_count: int,
) -> dict[str, np.ndarray]:
    dtype = index_history_dtype(day_count)
    raw = zlib.decompress(payload)
    expected = rows * cols * dtype.itemsize
    if len(raw) != expected:
        raise ValueError(f"index history payload expands to {len(raw)} bytes; expected {expected}")
    data = np.frombuffer(raw, dtype=dtype).reshape(rows, cols)
    return {name: data[name].copy() for name in INDEX_HISTORY_FIELDS}


def _validate_score(name: str, values: np.ndarray) -> np.ndarray:
    score = np.asarray(values, dtype="<f4")
    finite = np.isfinite(score)
    if finite.any() and (score[finite].min() < -1e-5 or score[finite].max() > 100.0 + 1e-5):
        raise ValueError(f"{name} is outside 0..100")
    return score


def build_index_history_dataset(
    index_dir: Path,
    output_root: Path,
    *,
    index_date: str,
    day_count: int = INDEX_HISTORY_DAYS,
    chunk_size: int = INDEX_POINT_CHUNK_SIZE,
) -> IndexHistoryDataset:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    dates = history_dates(index_date, day_count)
    paths = {item: index_dir / f"funghi_index_{item.isoformat()}.nc" for item in dates}
    if not paths[dates[-1]].is_file():
        raise FileNotFoundError(f"current index NetCDF not found: {paths[dates[-1]]}")

    available = tuple(item for item in dates if paths[item].is_file())
    source_hashes = {item.isoformat(): sha256_file(paths[item]) for item in available}
    version_seed = canonical_json_bytes(
        {
            "contract_version": 1,
            "index_date": index_date,
            "dates": [item.isoformat() for item in dates],
            "source_sha256": source_hashes,
        }
    )
    version = validate_version(f"{index_date}-{sha256_bytes(version_seed)[:12]}")
    version_dir = output_root / version
    if version_dir.exists():
        shutil.rmtree(version_dir)
    chunks_dir = version_dir / "chunks"
    chunks_dir.mkdir(parents=True)

    reference_lat: np.ndarray | None = None
    reference_lon: np.ndarray | None = None
    memmap_path = version_dir / ".scores.tmp"
    scores: np.memmap | None = None
    try:
        for day_index, item in enumerate(dates):
            path = paths[item]
            if not path.is_file():
                continue
            with xr.open_dataset(path) as source:
                missing = [name for name in INDEX_HISTORY_FIELDS if name not in source]
                if missing:
                    raise ValueError(f"{path.name} is missing variables: {missing}")
                if str(source.attrs.get("target_date", "")) != item.isoformat():
                    raise ValueError(f"{path.name} target_date does not match its filename")
                lat = np.asarray(source["lat"].values, dtype=np.float64)
                lon = np.asarray(source["lon"].values, dtype=np.float64)
                require_ascending_regular_coordinate(
                    lat, name="lat", expected_step=INDEX_POINT_STEP_DEG
                )
                require_ascending_regular_coordinate(
                    lon, name="lon", expected_step=INDEX_POINT_STEP_DEG
                )
                if reference_lat is None:
                    reference_lat = lat
                    reference_lon = lon
                    scores = np.memmap(
                        memmap_path,
                        mode="w+",
                        dtype="<f4",
                        shape=(len(INDEX_HISTORY_FIELDS), day_count, lat.size, lon.size),
                    )
                    scores[:] = np.nan
                elif not np.array_equal(lat, reference_lat) or not np.array_equal(lon, reference_lon):
                    raise ValueError(f"{path.name} grid does not match the history grid")
                assert scores is not None
                expected_shape = (lat.size, lon.size)
                for field_index, name in enumerate(INDEX_HISTORY_FIELDS):
                    values = _validate_score(name, source[name].values)
                    if values.shape != expected_shape:
                        raise ValueError(f"{path.name} {name} does not match the index grid")
                    scores[field_index, day_index] = values

        assert reference_lat is not None and reference_lon is not None and scores is not None
        scores.flush()
        rows, cols = reference_lat.size, reference_lon.size
        dtype = index_history_dtype(day_count)
        chunks: list[IndexHistoryChunk] = []
        for row_offset in range(0, rows, chunk_size):
            for col_offset in range(0, cols, chunk_size):
                row_end = min(row_offset + chunk_size, rows)
                col_end = min(col_offset + chunk_size, cols)
                chunk_row = row_offset // chunk_size
                chunk_col = col_offset // chunk_size
                relative_path = f"chunks/r{chunk_row:02d}_c{chunk_col:02d}.bin.zlib"
                fields = {
                    name: np.transpose(
                        scores[field_index, :, row_offset:row_end, col_offset:col_end],
                        (1, 2, 0),
                    ).copy()
                    for field_index, name in enumerate(INDEX_HISTORY_FIELDS)
                }
                payload = encode_index_history_chunk(fields, day_count)
                path = version_dir / relative_path
                path.write_bytes(payload)
                chunks.append(
                    IndexHistoryChunk(
                        row=chunk_row,
                        col=chunk_col,
                        row_offset=row_offset,
                        col_offset=col_offset,
                        rows=row_end - row_offset,
                        cols=col_end - col_offset,
                        relative_path=relative_path,
                        byte_length=len(payload),
                        raw_byte_length=(row_end - row_offset)
                        * (col_end - col_offset)
                        * dtype.itemsize,
                        sha256=sha256_bytes(payload),
                    )
                )
    finally:
        if scores is not None:
            scores.flush()
            mmap = scores._mmap
            del scores
            if mmap is not None:
                mmap.close()
        if memmap_path.exists():
            memmap_path.unlink()

    step = INDEX_POINT_STEP_DEG
    fields = []
    dtype = index_history_dtype(day_count)
    for name in INDEX_HISTORY_FIELDS:
        fields.append(
            {
                "name": name,
                "dtype": "float32",
                "shape": [day_count],
                "date_axis": "dates",
                "unit": "score_0_100",
                "nodata": "NaN",
                "exact": True,
                "offset_bytes": int(dtype.fields[name][1]),
            }
        )
    manifest_core: dict[str, object] = {
        "contract_version": 1,
        "version": version,
        "index_date": index_date,
        "dates": [item.isoformat() for item in dates],
        "day_count": day_count,
        "available_dates": [item.isoformat() for item in available],
        "missing_dates": [item.isoformat() for item in dates if item not in available],
        "crs": "EPSG:4326",
        "bbox": {
            "west": float(reference_lon[0] - step / 2.0),
            "south": float(reference_lat[0] - step / 2.0),
            "east": float(reference_lon[-1] + step / 2.0),
            "north": float(reference_lat[-1] + step / 2.0),
        },
        "rows": int(reference_lat.size),
        "cols": int(reference_lon.size),
        "step_deg": step,
        "origin_lat": float(reference_lat[0]),
        "origin_lon": float(reference_lon[0]),
        "latitude_order": "ascending_south_to_north",
        "longitude_order": "ascending_west_to_east",
        "chunk_size": {"rows": chunk_size, "cols": chunk_size},
        "chunk_grid": {
            "rows": (reference_lat.size + chunk_size - 1) // chunk_size,
            "cols": (reference_lon.size + chunk_size - 1) // chunk_size,
            "path_template": f"{version}/chunks/r{{chunk_row:02d}}_c{{chunk_col:02d}}.bin.zlib",
        },
        "compression": {"codec": "zlib", "level": 9},
        "binary_layout": {
            "layout": "row-major interleaved cells",
            "endianness": "little",
            "bytes_per_cell_uncompressed": dtype.itemsize,
            "fields": fields,
        },
        "chunks": [
            {
                "row": item.row,
                "col": item.col,
                "row_offset": item.row_offset,
                "col_offset": item.col_offset,
                "rows": item.rows,
                "cols": item.cols,
                "path": f"{version}/{item.relative_path}",
                "byte_length": item.byte_length,
                "raw_byte_length": item.raw_byte_length,
                "sha256": item.sha256,
            }
            for item in chunks
        ],
        "chunk_count": len(chunks),
        "source_sha256": source_hashes,
    }
    dataset_sha256 = sha256_bytes(canonical_json_bytes(manifest_core))
    manifest = dict(manifest_core)
    manifest["dataset_sha256"] = dataset_sha256
    manifest_bytes = canonical_json_bytes(manifest) + b"\n"
    (version_dir / "manifest.json").write_bytes(manifest_bytes)
    return IndexHistoryDataset(
        version=version,
        index_date=index_date,
        output_dir=version_dir,
        manifest=manifest,
        manifest_bytes=manifest_bytes,
        chunks=tuple(chunks),
        dataset_sha256=dataset_sha256,
    )
