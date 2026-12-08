import argparse
import json
import sqlite3
from pathlib import Path
from threading import Thread
from uuid import uuid4
from .crawler import collect, Halt

def main():
    p=argparse.ArgumentParser(description="Asset metadata collection, daily warehouse and quality analysis")
    p.add_argument("command",choices=["demo","collect","pipeline-demo","warehouse-load","warehouse-report","warehouse-bitmap"])
    p.add_argument("--url",default="http://127.0.0.1:8765")
    p.add_argument("--output",type=Path)
    p.add_argument("--input",type=Path,help="collector directory containing manifest.json and raw_pages.json")
    p.add_argument("--warehouse",type=Path,default=Path("data/warehouse.db"))
    p.add_argument("--source",default="demo-catalog",help="stable source identity, independent of transport URL")
    p.add_argument("--date",help="business date YYYY-MM-DD for warehouse-load")
    p.add_argument("--start")
    p.add_argument("--end")
    p.add_argument("--operation",choices=["union","intersection","difference"],default="union")
    p.add_argument("--mode",choices=["api","dom"],default="api")
    p.add_argument("--category",default="all")
    p.add_argument("--scenario",choices=["normal","chaos","rate","server","forbidden","malformed","permanent","startup"],default="chaos")
    p.add_argument("--max-pages",type=int)
    p.add_argument("--headed",action="store_true")
    args=p.parse_args()
    server=None
    try:
        if args.command=="pipeline-demo":
            from .pipeline import run_demo
            result=run_demo(args.output or Path("data")/("pipeline-"+uuid4().hex[:12]),headed=args.headed)
        elif args.command.startswith("warehouse-"):
            from .warehouse import Warehouse
            with Warehouse(args.warehouse) as warehouse:
                if args.command=="warehouse-load":
                    if args.input is None or args.date is None:
                        raise ValueError("warehouse-load requires --input and --date")
                    result=warehouse.load(args.input,args.source,args.date)
                elif args.command=="warehouse-report":
                    from .reporting import export_reports
                    summary=export_reports(warehouse,args.output or Path("data/reports"))
                    result={"historical_distinct":summary["historical_distinct"],
                            "report":str((args.output or Path("data/reports"))/"index.html")}
                else:
                    if not args.start or not args.end:
                        raise ValueError("warehouse-bitmap requires --start and --end")
                    from .bitmap import compare_range
                    result=compare_range(warehouse,args.source,args.start,args.end,
                                         category=args.category,operation=args.operation)
        else:
            from .demo import make_server
            url=args.url
            if args.command=="demo":
                server=make_server(port=0,scenario=args.scenario)
                url=f"http://127.0.0.1:{server.server_port}"
                Thread(target=server.serve_forever,daemon=True).start()
            output=args.output or Path("data")/("demo-"+uuid4().hex[:12] if server else "collect")
            result=collect(url,output,mode=args.mode,category=args.category,
                           max_pages=args.max_pages,headed=args.headed)
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (Halt,ValueError,OSError,sqlite3.Error) as exc:
        p.exit(2,f"Stopped: {exc}\n")
    finally:
        if server:
            server.shutdown()
            server.server_close()

if __name__=="__main__":
    main()
