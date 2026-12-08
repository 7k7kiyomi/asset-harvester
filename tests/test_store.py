import sqlite3
import pytest
from asset_harvester.store import Store, DataError

def item(i=1):
    return {"id": str(i), "name": "Chair", "category": "furniture", "license": "CC0", "triangles": 100}

def test_idempotent_page(tmp_path):
    with Store(tmp_path / "db", "source") as s:
        s.save([item()], 2)
        s.save([item()], 2)
        assert s.count() == 1
        assert s.next_page == 2

def test_invalid_page_does_not_move_cursor_or_partially_commit(tmp_path):
    with Store(tmp_path / "db", "source") as s:
        bad = item(2)
        bad["triangles"] = -1
        with pytest.raises(DataError):
            s.save([item(), bad], 2)
        assert s.count() == 0
        assert s.next_page == 1

def test_source_binding(tmp_path):
    with Store(tmp_path / "db", "first"):
        pass
    with pytest.raises(DataError, match="source"):
        Store(tmp_path / "db", "second")

def test_database_failure_rolls_back_records_and_cursor(tmp_path):
    with Store(tmp_path / "db", "source") as s:
        s.db.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON assets WHEN NEW.id='2' BEGIN SELECT RAISE(ABORT, 'disk simulation'); END")
        with pytest.raises(sqlite3.IntegrityError):
            s.save([item(), item(2)], 2)
        assert s.count() == 0
        assert s.next_page == 1
