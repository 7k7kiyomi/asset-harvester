"""Three daily snapshots collected through real Chromium from a local fixture."""
from copy import deepcopy
from pathlib import Path
from threading import Thread
from uuid import uuid4
from .bitmap import compare_range
from .crawler import collect
from .demo import ASSETS, make_server
from .reporting import export_reports, write_json
from .warehouse import Warehouse

def demo_snapshots():
    first=deepcopy(ASSETS)
    second=[dict(r) for r in first if r["id"]!="asset-002"]
    second[0]["triangles"]+=100
    second.append({"id":"asset-031","name":"Demo mesh 31","category":"furniture","license":"CC0","triangles":1647})
    third=deepcopy(second)
    next(r for r in third if r["id"]=="asset-003")["license"]="CC-BY-4.0"
    third.append({"id":"asset-032","name":"Demo mesh 32","category":"nature","license":"CC0","triangles":1684})
    return [first,second,third]

def run_demo(output, *, headed=False):
    output=Path(output)
    run_id=uuid4().hex[:12]
    with Warehouse(output/"warehouse.db") as warehouse:
        for index,records in enumerate(demo_snapshots(),1):
            business_date=f"2026-12-0{index}"
            server=make_server(port=0,scenario="chaos" if index==2 else "normal", assets=records)
            thread=Thread(target=server.serve_forever,daemon=True)
            thread.start()
            directory=output/"collector"/run_id/business_date
            try:
                result=collect(f"http://127.0.0.1:{server.server_port}",directory,interval=0.01,headed=headed)
                if not result["complete"]:
                    raise ValueError("collection is incomplete")
                warehouse.load(directory,"demo-catalog",business_date)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
        summary=export_reports(warehouse,output/"reports")
        bitmap=compare_range(warehouse,"demo-catalog","2026-12-01","2026-12-03")
        write_json(output/"reports"/"bitmap.json",bitmap)
        result={"warehouse":str(output/"warehouse.db"),"report":str(output/"reports"/"index.html"),
                "historical_distinct":summary["historical_distinct"],
                "daily_counts":[r["asset_count"] for r in summary["daily"] if r["source"]=="demo-catalog"],
                "new_counts":[r["new_count"] for r in summary["daily"] if r["source"]=="demo-catalog"],
                "updated_counts":[r["updated_count"] for r in summary["daily"] if r["source"]=="demo-catalog"],
                "bitmap":bitmap}
        return result
