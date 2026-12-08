import json
import os
import subprocess
import sys

def test_default_demo_output_is_unique_across_invocations(tmp_path):
    env = dict(os.environ)
    # The installed package is used, matching the documented CLI.
    results = []
    for _ in range(2):
        p = subprocess.run([sys.executable, "-m", "asset_harvester", "demo", "--scenario", "normal"],
                           cwd=tmp_path, env=env, capture_output=True, text=True)
        assert p.returncode == 0, p.stderr
        results.append(json.loads(p.stdout))
    assert all(r["count"] == 30 for r in results)
    assert len(list((tmp_path / "data").glob("demo-*/report.json"))) == 2
