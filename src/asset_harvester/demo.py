"""Local synthetic asset catalog. Faults are deterministic and server-side."""
import argparse
import json
import secrets
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

ASSETS = [{"id": f"asset-{i:03}", "name": f"Demo mesh {i}", "category": "furniture" if i % 2 else "nature",
           "license": "CC0", "triangles": 500 + i * 37} for i in range(1, 31)]
LOGIN = """<!doctype html><title>AssetHarvester Login</title>
<h1>Local asset catalog</h1><p>Synthetic metadata only. Demo account: demo / demo</p>
<form method="post" action="/login">
<label>Username <input name="username" required></label>
<label>Password <input name="password" type="password" required></label>
<input type="hidden" name="csrf" value="TOKEN">
<button>Sign in</button></form>"""
APP = """<!doctype html><title>AssetHarvester Catalog</title>
<style>body{font:16px system-ui;max-width:960px;margin:40px auto;background:#f3f5f1;color:#163b30}
article{background:white;padding:12px;margin:8px;display:inline-block;width:260px;border-radius:8px}
button,select{padding:10px}h1{font-size:36px}</style>
<h1>AssetHarvester / Catalog</h1><p>30 synthetic meshes for reproducible collection tests.</p>
<label>Category <select id="category"><option value="all">All</option>
<option value="furniture">Furniture</option><option value="nature">Nature</option></select></label>
<button id="apply">Apply filter</button><button id="next">Next page</button>
<p id="status"></p><main id="assets"></main>
<script>
let current=1;
async function loadPage(p){
 current=p;
 const r=await fetch('/api/assets?page='+p+'&category='+document.querySelector('#category').value);
 document.querySelector('#status').textContent='HTTP '+r.status;
 document.querySelector('#assets').replaceChildren();
 if(!r.ok)return;
 const d=await r.json();
 for(const a of d.items){
   const el=document.createElement('article');
   el.className='asset'; el.dataset.id=a.id; el.dataset.category=a.category;
   el.dataset.license=a.license; el.dataset.triangles=a.triangles;
   const n=document.createElement('h2'); n.textContent=a.name; el.append(n);
   document.querySelector('#assets').append(el);
 }
 document.querySelector('#status').textContent='Page '+p+' / Total '+d.total;
 document.querySelector('#next').disabled=d.next_page===null;
}
document.querySelector('#apply').onclick=()=>loadPage(1);
document.querySelector('#next').onclick=()=>loadPage(current+1);
</script>"""

def make_server(host="127.0.0.1", port=8765, scenario="normal", *, assets=None):
    catalog = ASSETS if assets is None else assets
    sessions, csrf_tokens, attempts = set(), set(), {}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body, content_type="application/json", headers=None):
            data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(data)

        def cookies(self):
            cookie = SimpleCookie()
            cookie.load(self.headers.get("Cookie", ""))
            return cookie

        def do_GET(self):
            parsed = urlsplit(self.path)
            if parsed.path in ("/", "/login"):
                token = secrets.token_hex(16)
                csrf_tokens.add(token)
                return self.reply(200, LOGIN.replace("TOKEN", token), "text/html",
                                  {"Set-Cookie": f"csrf={token}; HttpOnly; SameSite=Strict; Path=/"})
            if parsed.path == "/app":
                return self.reply(200, APP.replace("30 synthetic", f"{len(catalog)} synthetic"), "text/html")
            if parsed.path == "/robots.txt":
                return self.reply(200, "User-agent: *\nAllow: /\n", "text/plain")
            if parsed.path != "/api/assets":
                return self.reply(404, {"error": "not found"})
            cookie = self.cookies()
            sid = cookie["session"].value if "session" in cookie else ""
            if sid not in sessions:
                return self.reply(401, {"error": "login required"})
            query = parse_qs(parsed.query)
            try:
                page = int(query.get("page", ["1"])[0])
                if page < 1:
                    raise ValueError()
            except ValueError:
                return self.reply(400, {"error": "invalid page"})
            category = query.get("category", ["all"])[0]
            attempts[page] = attempts.get(page, 0) + 1
            if page == 1 and scenario == "startup" and attempts[page] == 1:
                return self.reply(429, {"error": "startup rate limit"}, headers={"Retry-After": "0.01"})
            if page == 2:
                sequence = {"chaos": [401, 429, 503], "rate": [429], "server": [503],
                            "forbidden": [403], "permanent": [503] * 100}.get(scenario, [])
                hit = attempts[page] - 1
                if hit < len(sequence):
                    status = sequence[hit]
                    if status == 401:
                        sessions.discard(sid)
                    return self.reply(status, {"error": "injected fault"},
                                      headers={"Retry-After": "0.01"} if status == 429 else {})
            selected = [dict(a) for a in catalog if category == "all" or a["category"] == category]
            batch = selected[(page-1)*10:page*10]
            if scenario == "malformed" and page == 2:
                batch[0]["triangles"] = -1
            return self.reply(200, {"items": batch, "total": len(selected),
                                    "next_page": page+1 if page*10 < len(selected) else None})

        def do_POST(self):
            if self.path != "/login":
                return self.reply(404, {})
            form = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode())
            token = form.get("csrf", [""])[0]
            cookie = self.cookies()
            if token not in csrf_tokens or "csrf" not in cookie or token != cookie["csrf"].value:
                return self.reply(403, {"error": "csrf mismatch"})
            csrf_tokens.discard(token)
            if form.get("username") != ["demo"] or form.get("password") != ["demo"]:
                return self.reply(401, {"error": "wrong credentials"})
            sid = secrets.token_hex(24)
            sessions.add(sid)
            return self.reply(303, "", headers={"Location": "/app",
                "Set-Cookie": f"session={sid}; HttpOnly; SameSite=Strict; Path=/"})
    return ThreadingHTTPServer((host, port), Handler)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--scenario", choices=["normal","chaos","rate","server","forbidden","malformed","permanent","startup"], default="normal")
    args = parser.parse_args()
    server = make_server(port=args.port, scenario=args.scenario)
    print(f"Demo catalog: http://127.0.0.1:{server.server_port} ({args.scenario})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__ == "__main__":
    main()
