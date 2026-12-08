import argparse
import json
from pathlib import Path
from threading import Thread
from uuid import uuid4
from .crawler import collect, Halt
from .demo import make_server

def main():
    p = argparse.ArgumentParser(description="Local Playwright asset collection and reliability lab")
    p.add_argument("command", choices=["demo", "collect"])
    p.add_argument("--url", default="http://127.0.0.1:8765")
    p.add_argument("--output", type=Path, default=None)
    p.add_argument("--mode", choices=["api", "dom"], default="api")
    p.add_argument("--category", choices=["all", "furniture", "nature"], default="all")
    p.add_argument("--scenario", choices=["normal","chaos","rate","server","forbidden","malformed","permanent","startup"], default="chaos")
    p.add_argument("--max-pages", type=int)
    p.add_argument("--headed", action="store_true")
    args = p.parse_args()
    server = None
    try:
        url = args.url
        if args.command == "demo":
            server = make_server(port=0, scenario=args.scenario)
            # A fresh demo server uses a fresh directory because its origin has a new port.
            url = f"http://127.0.0.1:{server.server_port}"
            Thread(target=server.serve_forever, daemon=True).start()
        output = args.output or Path("data") / ("demo-" + uuid4().hex[:12] if server else "collect")
        result = collect(url, output, mode=args.mode, category=args.category,
                         max_pages=args.max_pages, headed=args.headed)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (Halt, ValueError) as exc:
        p.exit(2, f"Stopped: {exc}\n")
    finally:
        if server:
            server.shutdown()
            server.server_close()

if __name__ == "__main__":
    main()
