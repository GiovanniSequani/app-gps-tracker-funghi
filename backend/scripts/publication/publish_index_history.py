from __future__ import annotations

import argparse
import os
from pathlib import Path

from dotenv import load_dotenv

from backend.config.paths import OUT_INDEX_NC_DIR, OUT_PUBLIC_INDEX_HISTORY_DIR
from backend.src.publication.index_history import build_index_history_dataset
from backend.src.publication.supabase import IndexHistoryPublisher, SupabaseClient


ROOT_DIR = Path(__file__).resolve().parents[3]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build and atomically publish exact point scores from D-27 through D."
    )
    parser.add_argument("--index-date", required=True, help="Latest index date YYYY-MM-DD.")
    parser.add_argument("--index-dir", default=str(OUT_INDEX_NC_DIR))
    parser.add_argument("--output-root", default=str(OUT_PUBLIC_INDEX_HISTORY_DIR))
    parser.add_argument("--days", type=int, default=28)
    parser.add_argument("--chunk-size", type=int, default=50)
    parser.add_argument("--env-file", default=str(ROOT_DIR / "backend" / ".env"))
    parser.add_argument("--bucket", default=None)
    parser.add_argument("--dry-run", action="store_true", help="Build locally without upload.")
    args = parser.parse_args()

    dataset = build_index_history_dataset(
        Path(args.index_dir),
        Path(args.output_root),
        index_date=args.index_date,
        day_count=args.days,
        chunk_size=args.chunk_size,
    )
    print(
        f"[INDEX HISTORY BUILD] date={dataset.index_date} version={dataset.version} "
        f"range={dataset.manifest['dates'][0]}..{dataset.manifest['dates'][-1]} "
        f"available={len(dataset.manifest['available_dates'])} "
        f"missing={len(dataset.manifest['missing_dates'])} "
        f"grid={dataset.manifest['rows']}x{dataset.manifest['cols']} "
        f"chunks={len(dataset.chunks)} bytes={dataset.total_chunk_bytes} "
        f"raw_bytes={dataset.total_raw_chunk_bytes}"
    )
    print(f"[INDEX HISTORY BUILD] manifest={dataset.output_dir / 'manifest.json'}")
    print(f"[INDEX HISTORY BUILD] sha256={dataset.dataset_sha256}")
    if args.dry_run:
        print("[INDEX HISTORY DRY RUN] local validation complete; Supabase was not contacted")
        return

    env_file = Path(args.env_file)
    if env_file.is_file():
        load_dotenv(env_file, override=False)
    bucket = args.bucket or os.getenv("SUPABASE_INDEX_HISTORY_BUCKET", "index-history")
    client = SupabaseClient.from_env(env_file)
    client.ensure_public_storage_bucket(bucket)
    result = IndexHistoryPublisher(client, bucket=bucket).publish(dataset)
    print(
        f"[INDEX HISTORY PUBLISH] action={result.action} version={result.version} "
        f"uploaded_objects={result.uploaded_objects} deleted_objects={result.deleted_objects}"
    )


if __name__ == "__main__":
    from backend.scripts.pipeline_logging import run_logged_main
    run_logged_main("publish_index_history", main, ROOT_DIR / "backend/logs/pipelines")
