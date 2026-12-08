"""One local snapshot per output directory; no tokens in logs."""
import json
import random
import sqlite3
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, Error as BrowserError
from .store import Store, DataError

class Halt(RuntimeError):
    pass

def retry_delay(value, attempt, base):
    try:
        seconds = float(value)
    except (ValueError, TypeError):
        try:
            seconds = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            seconds = base * 2 ** attempt + random.uniform(0, base)
    if seconds > 60:
        raise Halt("Retry-After exceeds local run budget; resume later")
    return max(0, seconds)

def collect(url, output, *, mode="api", category="all", max_pages=None,
            retries=4, interval=0.1, backoff=0.1, headed=False):
    parsed = urlsplit(url)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost"} or parsed.path not in {"", "/"}:
        raise ValueError("This demo adapter supports local HTTP targets only")
    if mode not in {"api", "dom"} or category not in {"all", "furniture", "nature"}:
        raise ValueError("invalid mode or category")
    if retries < 0 or interval < 0 or backoff < 0 or (max_pages is not None and max_pages < 1):
        raise ValueError("invalid execution budget")
    url = url.rstrip("/")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    source = url if category == "all" else url + "|category=" + category
    stats = {"pages": 0, "retries": 0, "logins": 0}
    started = time.monotonic()

    def event(name, **data):
        record = {"time": datetime.now(timezone.utc).isoformat(), "event": name, **data}
        with (output / "events.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record) + "\n")

    with Store(output / "assets.db", source) as store:
        try:
            if store.next_page is not None:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(headless=not headed)
                    context = browser.new_context()
                    context.set_default_timeout(10000)
                    page = context.new_page()

                    def login():
                        page.goto(url + "/login")
                        page.get_by_label("Username").fill("demo")
                        page.get_by_label("Password").fill("demo")
                        page.get_by_role("button", name="Sign in").click()
                        page.wait_for_url(url + "/app")
                        page.get_by_label("Category").select_option(category)
                        stats["logins"] += 1
                        event("login", count=stats["logins"])

                    login()
                    # Observe the API request caused by a real form/filter interaction.
                    for attempt in range(retries + 1):
                        with page.expect_response(lambda r: "/api/assets?" in r.url) as observed:
                            page.get_by_role("button", name="Apply filter").click()
                        initial = observed.value
                        if initial.status == 200:
                            break
                        if initial.status == 403:
                            raise Halt("403 access denied during discovery")
                        if initial.status not in {401, 429, 500, 502, 503, 504} or attempt == retries:
                            raise Halt("initial catalog retry budget exhausted")
                        stats["retries"] += 1
                        event("retry", page=1, status=initial.status, attempt=attempt+1)
                        if initial.status == 401:
                            login()
                        else:
                            time.sleep(retry_delay(initial.headers.get("retry-after"), attempt, backoff))
                    event("discovered", method=initial.request.method, endpoint="/api/assets")
                    while store.next_page is not None:
                        n = store.next_page
                        for attempt in range(retries + 1):
                            status, headers, payload = None, {}, None
                            try:
                                if mode == "api":
                                    response = context.request.get(url + "/api/assets", params={"page": n, "category": category})
                                    try:
                                        status, headers = response.status, response.headers
                                        if status == 200:
                                            payload = response.json()
                                    finally:
                                        response.dispose()
                                else:
                                    with page.expect_response(lambda r: "/api/assets?" in r.url) as pending:
                                        page.evaluate("n => loadPage(n)", n)
                                    response = pending.value
                                    status, headers = response.status, response.headers
                                    if status == 200:
                                        payload = response.json()
                                        cards = page.locator("article.asset")
                                        items = []
                                        for card in cards.all():
                                            items.append({"id": card.get_attribute("data-id"),
                                                "name": card.locator("xpath=.//h2").inner_text(),
                                                "category": card.get_attribute("data-category"),
                                                "license": card.get_attribute("data-license"),
                                                "triangles": int(card.get_attribute("data-triangles"))})
                                        if items != payload["items"]:
                                            raise DataError("DOM/API result mismatch")
                                        payload["items"] = items
                            except BrowserError as exc:
                                if mode == "dom" and status == 200:
                                    raise DataError("DOM extraction failed; selectors need review") from exc
                                status, payload = None, None
                                event("transport_error", page=n)
                            if status == 200:
                                break
                            if status == 403:
                                raise Halt("403 access denied: manual review required")
                            if status is not None and status not in {401, 429, 500, 502, 503, 504}:
                                raise Halt(f"non-retryable HTTP {status}")
                            if attempt == retries:
                                raise Halt(f"retry budget exhausted at page {n}")
                            stats["retries"] += 1
                            event("retry", page=n, status=status, attempt=attempt+1)
                            if status == 401:
                                login()
                            else:
                                time.sleep(retry_delay(headers.get("retry-after"), attempt, backoff))
                        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list) or type(payload.get("total")) is not int or payload["total"] < 0:
                            raise DataError("invalid API schema")
                        nxt = payload.get("next_page", "missing")
                        if nxt is not None and (type(nxt) is not int or nxt != n + 1):
                            raise DataError("non-monotonic page cursor")
                        if not payload["items"] and nxt is not None:
                            raise DataError("empty intermediate page")
                        store.save(payload["items"], nxt, payload["total"], raw_payload=payload)
                        stats["pages"] += 1
                        event("page_committed", page=n, records=len(payload["items"]), next_page=nxt)
                        if max_pages is not None and stats["pages"] >= max_pages:
                            break
                        if nxt is not None:
                            time.sleep(interval)
                    context.close()
                    browser.close()
            stats.update(count=store.count(), complete=store.next_page is None,
                         duration_seconds=round(time.monotonic() - started, 3))
            store.export(output / "assets.json")
            store.export_snapshot(output, scope=category)
            (output / "report.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
            event("finished", **stats)
            return stats
        except (DataError, BrowserError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
            event("halt", reason=type(exc).__name__)
            raise Halt(f"collection stopped: {exc}") from exc
        except (Halt, KeyboardInterrupt) as exc:
            event("halt", reason=type(exc).__name__)
            raise
