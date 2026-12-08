import json
import sqlite3
import pytest
from asset_harvester.store import Store
from test_store import item

def test_snapshot_retains_raw_fields_and_manifest(tmp_path):
    with Store(tmp_path / "assets.db", "http://127.0.0.1:8765") as s:
        raw = {"items": [dict(item(), upstream_extra="preserved")], "next_page": None, "total": 1}
        s.save(raw["items"], None, 1, raw_payload=raw)
        s.export_snapshot(tmp_path, scope="all")
    assert json.loads((tmp_path / "raw_pages.json").read_text())[0]["payload"] == raw
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["complete"] and manifest["count"] == 1
    assert manifest["source"] == "http://127.0.0.1:8765"
    assert manifest["scope"] == "all"

def test_raw_and_progress_rollback_together(tmp_path):
    with Store(tmp_path / "assets.db", "source") as s:
        s.db.execute("CREATE TRIGGER fail BEFORE INSERT ON assets BEGIN SELECT RAISE(ABORT, 'disk'); END")
        with pytest.raises(sqlite3.Error):
            s.save([item()], None, 1, raw_payload={"items":[item()], "total":1, "next_page":None})
        assert s.db.execute("SELECT count(*) FROM raw_pages").fetchone()[0] == 0
        assert s.next_page == 1

def test_resume_retains_first_raw_page(tmp_path):
    with Store(tmp_path / "assets.db", "source") as s:
        s.save([item()], 2, 2, raw_payload={"items":[item()], "total":2, "next_page":2})
    with Store(tmp_path / "assets.db", "source") as s:
        s.save([item(2)], None, 2, raw_payload={"items":[item(2)], "total":2, "next_page":None})
        s.export_snapshot(tmp_path)
    assert len(json.loads((tmp_path / "raw_pages.json").read_text())) == 2
