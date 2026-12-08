import pytest
from test_e2e import site
from asset_harvester import demo
from asset_harvester.crawler import collect, Halt
from asset_harvester.store import Store

def test_dom_selector_failure_cannot_commit_api_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(demo, "APP", demo.APP.replace("createElement('h2')", "createElement('h3')"))
    with site() as url:
        with pytest.raises(Halt):
            collect(url, tmp_path, mode="dom", interval=0, retries=0)
        with Store(tmp_path / "assets.db", url) as s:
            assert s.count() == 0
            assert s.next_page == 1

def test_database_failure_is_logged_as_halt(tmp_path):
    with site() as url:
        with Store(tmp_path / "assets.db", url) as s:
            s.db.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON assets BEGIN SELECT RAISE(ABORT, 'disk simulation'); END")
        with pytest.raises(Halt):
            collect(url, tmp_path, interval=0)
        assert '"event": "halt"' in (tmp_path / "events.jsonl").read_text()
