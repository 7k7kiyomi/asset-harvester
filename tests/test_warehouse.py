import json
import sqlite3
import pytest
from asset_harvester.warehouse import Warehouse, WarehouseError
from test_store import item

def snapshot(path, records, *, complete=True, scope="all"):
    path.mkdir(parents=True, exist_ok=True)
    (path / "raw_pages.json").write_text(json.dumps([{"page":1,"payload":{"items":records,"total":len(records),"next_page":None}}]),encoding="utf-8")
    (path / "manifest.json").write_text(json.dumps({"format_version":1,"source":"http://127.0.0.1:8765","scope":scope,"complete":complete,"count":len(records),"total":len(records)}),encoding="utf-8")
    return path

def test_layers_and_idempotency(tmp_path):
    data = snapshot(tmp_path/"input", [item(1),item(2)])
    with Warehouse(tmp_path/"warehouse.db") as w:
        report = w.load(data, "catalog", "2026-12-01")
        assert report["records"] == 2 and report["new"] == 2
        assert w.load(data,"catalog","2026-12-01")["status"] == "already_processed"
        assert w.db.execute("SELECT count(*) FROM ods_pages").fetchone()[0] == 1
        assert w.db.execute("SELECT count(*) FROM dwd_assets_daily").fetchone()[0] == 2
        assert w.db.execute("SELECT sum(asset_count) FROM dws_category_daily").fetchone()[0] == 2
        assert w.db.execute("SELECT asset_count FROM ads_source_daily").fetchone()[0] == 2

def test_incremental_scd2_and_source_identity(tmp_path):
    with Warehouse(tmp_path/"warehouse.db") as w:
        w.load(snapshot(tmp_path/"d1",[item(1),item(2)]),"a","2026-12-01")
        changed = dict(item(1), license="CC-BY")
        r = w.load(snapshot(tmp_path/"d2",[changed,item(3)]),"a","2026-12-02")
        assert (r["new"],r["updated"],r["missing_since_previous"]) == (1,1,1)
        versions = w.db.execute("SELECT valid_from,valid_to,license FROM dim_asset_history WHERE asset_id='1' AND source='a' ORDER BY valid_from").fetchall()
        assert [tuple(x) for x in versions] == [("2026-12-01","2026-12-02","CC0"),("2026-12-02",None,"CC-BY")]
        w.load(snapshot(tmp_path/"other",[item(1)]),"b","2026-12-01")
        assert w.db.execute("SELECT count(*) FROM dim_asset").fetchone()[0] == 4

@pytest.mark.parametrize("records,complete,scope", [
    ([dict(item(),triangles=-1)],True,"all"),
    ([item(),item()],True,"all"),
    ([item()],False,"all"),
    ([item()],True,"furniture"),
])
def test_bad_batch_retains_ods_without_publishing(tmp_path,records,complete,scope):
    with Warehouse(tmp_path/"w.db") as w:
        with pytest.raises(WarehouseError):
            w.load(snapshot(tmp_path/"data",records,complete=complete,scope=scope),"s","2026-12-01")
        assert w.db.execute("SELECT count(*) FROM ods_pages").fetchone()[0] == 1
        assert w.db.execute("SELECT count(*) FROM dwd_assets_daily").fetchone()[0] == 0
        assert w.db.execute("SELECT status FROM etl_batches").fetchone()[0] == "failed"
        assert w.db.execute("SELECT count(*) FROM quality_issues").fetchone()[0] >= 1

def test_same_day_conflict_and_out_of_order_rejected(tmp_path):
    with Warehouse(tmp_path/"w.db") as w:
        w.load(snapshot(tmp_path/"a",[item()]),"s","2026-12-02")
        with pytest.raises(WarehouseError, match="conflict"):
            w.load(snapshot(tmp_path/"b",[item(2)]),"s","2026-12-02")
        with pytest.raises(WarehouseError, match="chronological"):
            w.load(snapshot(tmp_path/"c",[item()]),"s","2026-12-01")
        assert w.db.execute("SELECT count(*) FROM dwd_assets_daily").fetchone()[0] == 1

def test_publish_failure_is_atomic_and_retryable(tmp_path):
    data=snapshot(tmp_path/"a",[item()])
    with Warehouse(tmp_path/"w.db") as w:
        w.db.execute("CREATE TRIGGER fail BEFORE INSERT ON dws_category_daily BEGIN SELECT RAISE(ABORT,'disk'); END")
        with pytest.raises(WarehouseError):
            w.load(data,"s","2026-12-01")
        assert w.db.execute("SELECT count(*) FROM ods_pages").fetchone()[0] == 1
        assert w.db.execute("SELECT count(*) FROM dim_asset").fetchone()[0] == 0
        assert w.db.execute("SELECT count(*) FROM dwd_assets_daily").fetchone()[0] == 0
        w.db.execute("DROP TRIGGER fail")
        assert w.load(data,"s","2026-12-01")["status"] == "success"
        assert w.db.execute("SELECT count(*) FROM ods_pages").fetchone()[0] == 1

def test_empty_snapshot_is_valid(tmp_path):
    with Warehouse(tmp_path/"w.db") as w:
        r=w.load(snapshot(tmp_path/"empty",[]),"s","2026-12-01")
        assert r["records"] == 0
        assert w.db.execute("SELECT asset_count FROM ads_source_daily").fetchone()[0] == 0


def test_oversized_integer_is_audited_and_cannot_poison_next_load(tmp_path):
    with Warehouse(tmp_path/"w.db") as w:
        with pytest.raises(WarehouseError):
            w.load(snapshot(tmp_path/"bad",[dict(item(),triangles=2**63)]),"s","2026-12-01")
        assert not w.db.in_transaction
        assert w.db.execute("SELECT count(*) FROM dim_asset").fetchone()[0] == 0
        assert w.db.execute("SELECT status FROM etl_batches").fetchone()[0] == "failed"
        r=w.load(snapshot(tmp_path/"good",[item()]),"s","2026-12-01")
        assert (r["new"],r["updated"]) == (1,0)

def test_unexpected_publish_error_rolls_back_and_is_audited(tmp_path,monkeypatch):
    import asset_harvester.warehouse as module
    with Warehouse(tmp_path/"w.db") as w:
        real_bitmap=module.BitMap
        def broken_bitmap(*args,**kwargs):
            raise RuntimeError("injected serialization failure")
        monkeypatch.setattr(module,"BitMap",broken_bitmap)
        with pytest.raises(WarehouseError,match="serialization"):
            w.load(snapshot(tmp_path/"bad",[item()]),"s","2026-12-01")
        assert not w.db.in_transaction
        assert w.db.execute("SELECT count(*) FROM dim_asset").fetchone()[0] == 0
        monkeypatch.setattr(module,"BitMap",real_bitmap)
        r=w.load(snapshot(tmp_path/"good",[item()]),"s","2026-12-01")
        assert r["new"] == 1
