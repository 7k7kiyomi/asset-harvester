from contextlib import contextmanager
from threading import Thread
import pytest
from asset_harvester.demo import make_server
from asset_harvester.crawler import collect, Halt
from asset_harvester.store import Store

@contextmanager
def site(scenario="normal"):
    server = make_server("127.0.0.1", 0, scenario)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield "http://127.0.0.1:" + str(server.server_port)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()

@pytest.mark.parametrize("scenario", ["normal", "chaos", "rate", "server"])
def test_complete_despite_transient_faults(tmp_path, scenario):
    with site(scenario) as url:
        result = collect(url, tmp_path, interval=0, backoff=0.01)
        assert result["count"] == 30
        assert result["complete"]
        with Store(tmp_path / "assets.db", url) as s:
            assert s.next_page is None
        if scenario != "normal":
            assert result["retries"] >= 1

def test_resume_and_repeat_are_idempotent(tmp_path):
    with site() as url:
        first = collect(url, tmp_path, max_pages=1, interval=0)
        assert first["count"] == 10
        assert not first["complete"]
        assert collect(url, tmp_path, interval=0)["count"] == 30
        assert collect(url, tmp_path, interval=0)["count"] == 30

@pytest.mark.parametrize("scenario", ["forbidden", "malformed", "permanent"])
def test_halt_without_advancing_failed_page(tmp_path, scenario):
    with site(scenario) as url:
        with pytest.raises(Halt):
            collect(url, tmp_path, interval=0, backoff=0.01, retries=2)
        with Store(tmp_path / "assets.db", url) as s:
            assert s.count() == 10
            assert s.next_page == 2
        assert '"event": "halt"' in (tmp_path / "events.jsonl").read_text()

def test_dom_mode_css_xpath(tmp_path):
    with site() as url:
        assert collect(url, tmp_path, mode="dom", interval=0)["count"] == 30

def test_category_filter(tmp_path):
    with site() as url:
        assert collect(url, tmp_path, category="furniture", interval=0)["count"] == 15

def test_reject_external_target(tmp_path):
    with pytest.raises(ValueError, match="local"):
        collect("https://example.com", tmp_path)
