import pytest
from asset_harvester.store import Store, DataError
from test_store import item

def test_final_count_mismatch_rolls_back_last_page(tmp_path):
    with Store(tmp_path / "db", "source") as s:
        s.save([item()], 2, 3)
        with pytest.raises(DataError, match="count"):
            s.save([item(2)], None, 3)
        assert s.count() == 1
        assert s.next_page == 2

def test_source_total_change_does_not_commit(tmp_path):
    with Store(tmp_path / "db", "source") as s:
        s.save([item()], 2, 3)
        with pytest.raises(DataError, match="total changed"):
            s.save([item(2)], 3, 4)
        assert s.count() == 1
        assert s.next_page == 2

def test_duplicate_ids_in_page_are_rejected(tmp_path):
    with Store(tmp_path / "db", "source") as s:
        with pytest.raises(DataError, match="duplicate"):
            s.save([item(), item()], 2)
        assert s.count() == 0
