from test_e2e import site
from asset_harvester.crawler import collect

def test_initial_filter_request_obeys_retry_policy(tmp_path):
    with site("startup") as url:
        report = collect(url, tmp_path, interval=0, backoff=0.01)
        assert report["count"] == 30
        assert report["retries"] == 1
