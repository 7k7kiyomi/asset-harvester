import pytest
from asset_harvester.warehouse import Warehouse, WarehouseError
from asset_harvester.bitmap import compare_range
from test_warehouse import snapshot
from test_store import item

@pytest.mark.parametrize("operation,expected", [("union",["1","2","3","4"]),("intersection",["2"]),("difference",["3","4"])])
def test_bitmap_matches_sql_exact_members(tmp_path,operation,expected):
    with Warehouse(tmp_path/"w.db") as w:
        for day,ids in [(1,[1,2]),(2,[2,3]),(3,[2,3,4])]:
            w.load(snapshot(tmp_path/str(day),[item(i) for i in ids]),"s",f"2026-12-0{day}")
        result=compare_range(w,"s","2026-12-01","2026-12-03",operation=operation)
        assert result["match"] and result["asset_ids"] == expected
        assert result["bitmap_count"] == result["sql_count"] == len(expected)

def test_category_absent_on_a_loaded_day_is_empty_set(tmp_path):
    with Warehouse(tmp_path/"w.db") as w:
        w.load(snapshot(tmp_path/"1",[item()]),"s","2026-12-01")
        w.load(snapshot(tmp_path/"2",[dict(item(),category="nature")]),"s","2026-12-02")
        r=compare_range(w,"s","2026-12-01","2026-12-02",category="furniture",operation="intersection")
        assert r["match"] and r["bitmap_count"] == 0

def test_missing_day_is_rejected_instead_of_silent_undercount(tmp_path):
    with Warehouse(tmp_path/"w.db") as w:
        w.load(snapshot(tmp_path/"1",[item()]),"s","2026-12-01")
        w.load(snapshot(tmp_path/"3",[item()]),"s","2026-12-03")
        with pytest.raises(WarehouseError, match="missing"):
            compare_range(w,"s","2026-12-01","2026-12-03")

def test_bitmap_corruption_is_detected_by_sql_comparison(tmp_path):
    from pyroaring import BitMap
    with Warehouse(tmp_path/"w.db") as w:
        w.load(snapshot(tmp_path/"1",[item()]),"s","2026-12-01")
        w.db.execute("UPDATE dws_bitmap_daily SET bitmap=?",(BitMap().serialize(),))
        w.db.commit()
        with pytest.raises(WarehouseError, match="mismatch"):
            compare_range(w,"s","2026-12-01","2026-12-01")
