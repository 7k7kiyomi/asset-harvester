import json
import sqlite3
import subprocess
import sys
from asset_harvester.pipeline import run_demo

def test_three_day_browser_pipeline_and_rerun(tmp_path):
    result=run_demo(tmp_path)
    assert result["historical_distinct"] == 32
    assert result["daily_counts"] == [30,30,31]
    assert result["new_counts"] == [30,1,1]
    assert result["updated_counts"] == [0,1,1]
    assert result["bitmap"]["match"] and result["bitmap"]["bitmap_count"] == 32
    assert (tmp_path/"reports"/"index.html").exists()
    assert (tmp_path/"reports"/"daily.csv").exists()
    again=run_demo(tmp_path)
    assert again["historical_distinct"] == 32
    db=sqlite3.connect(tmp_path/"warehouse.db")
    assert db.execute("SELECT count(*) FROM etl_batches WHERE status='success'").fetchone()[0] == 3
    assert db.execute("SELECT count(*) FROM ods_pages").fetchone()[0] == 10
    db.close()

def test_pipeline_cli(tmp_path):
    p=subprocess.run([sys.executable,"-m","asset_harvester","pipeline-demo","--output",str(tmp_path)],text=True,capture_output=True)
    assert p.returncode == 0,p.stderr
    assert json.loads(p.stdout)["historical_distinct"] == 32
