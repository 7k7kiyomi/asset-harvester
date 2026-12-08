from asset_harvester.warehouse import Warehouse
from asset_harvester.reporting import export_reports
from test_warehouse import snapshot
from test_store import item

def test_report_escapes_source_and_produces_queryable_outputs(tmp_path):
    with Warehouse(tmp_path/"w.db") as w:
        w.load(snapshot(tmp_path/"input",[item()]),"<script>alert(1)</script>","2026-12-01")
        export_reports(w,tmp_path/"report")
    text=(tmp_path/"report"/"index.html").read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in text
    assert "&lt;script&gt;" in text
    assert (tmp_path/"report"/"summary.json").exists()
    assert (tmp_path/"report"/"daily.csv").exists()
