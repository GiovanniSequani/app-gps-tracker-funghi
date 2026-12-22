import importlib
from datetime import datetime, timezone

import pytest

tiles = importlib.import_module('backend.scripts.tiles.01_build_tiles_gdal')


def setup(monkeypatch, tmp_path):
    current = datetime.now(timezone.utc).strftime('%Y-%m-%d') + '_v1'
    stale = '2020-01-01_v2'
    for prefix in (current, stale):
        for species in tiles.DEFAULT_SPECIES:
            path = tmp_path / prefix / species / '3' / '0' / '0.png'
            path.parent.mkdir(parents=True)
            path.write_bytes(b'tile')
    monkeypatch.setattr(tiles, 'SUPABASE_URL', 'https://example.invalid')
    monkeypatch.setattr(tiles, 'SUPABASE_KEY', 'test')
    manifest = [tiles.parse_tile_set_dir_name(current)]
    monkeypatch.setattr(tiles, 'require_remote_manifest_tile_sets', lambda: manifest)
    return current, stale, manifest


def test_expired_orphan_deleted_with_local_inventory_and_current_preserved(monkeypatch, tmp_path):
    current, stale, manifest = setup(monkeypatch, tmp_path)
    existing = {current, stale}
    deleted = []
    published = []
    monkeypatch.setattr(tiles, 'storage_prefix_has_objects', lambda p: p in existing)
    def delete(paths):
        deleted.extend(paths)
        existing.discard(stale)
    monkeypatch.setattr(tiles, 'delete_storage_objects', delete)
    monkeypatch.setattr(tiles, 'upload_manifest_from_tile_sets', published.append)
    monkeypatch.setattr(tiles, 'list_storage_files_recursive', lambda p: pytest.fail('unexpected listing'))
    assert tiles.cleanup_remote_tile_sets(30, False, tmp_path) == [stale]
    assert len(deleted) == 2
    assert all(p.startswith(stale + '/') for p in deleted)
    assert published == [manifest]
    assert tiles.cleanup_remote_tile_sets(30, False, tmp_path) == []


def test_dry_run_no_delete_or_manifest_write(monkeypatch, tmp_path):
    _, stale, _ = setup(monkeypatch, tmp_path)
    monkeypatch.setattr(tiles, 'storage_prefix_has_objects', lambda p: True)
    monkeypatch.setattr(tiles, 'delete_storage_objects', lambda p: pytest.fail('delete'))
    monkeypatch.setattr(tiles, 'upload_manifest_from_tile_sets', lambda p: pytest.fail('write'))
    assert tiles.cleanup_remote_tile_sets(30, True, tmp_path) == [stale]


def test_residual_failure_does_not_publish_manifest(monkeypatch, tmp_path):
    _, stale, _ = setup(monkeypatch, tmp_path)
    monkeypatch.setattr(tiles, 'storage_prefix_has_objects', lambda p: True)
    monkeypatch.setattr(tiles, 'delete_storage_objects', lambda p: None)
    monkeypatch.setattr(tiles, 'list_storage_files_recursive', lambda p: [p + '/residual.png'])
    monkeypatch.setattr(tiles, 'upload_manifest_from_tile_sets', lambda p: pytest.fail('write'))
    with pytest.raises(RuntimeError, match='still exists'):
        tiles.cleanup_remote_tile_sets(30, False, tmp_path)
