"""Validated records and progress are committed in the same SQLite transaction."""
import json
import sqlite3
from pathlib import Path

class DataError(ValueError):
    pass

def validate(item):
    keys = ("id", "name", "category", "license")
    if not isinstance(item, dict) or any(not isinstance(item.get(k), str) or not item[k].strip() for k in keys):
        raise DataError("missing or invalid text fields")
    if type(item.get("triangles")) is not int or item["triangles"] < 0:
        raise DataError("invalid triangle count")
    return {k: item[k] for k in (*keys, "triangles")}

class Store:
    def __init__(self, path, source):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS raw_pages(page INTEGER PRIMARY KEY, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS progress(singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                source TEXT NOT NULL, next_page INTEGER, total INTEGER);
        """)
        row = self.db.execute("SELECT source FROM progress").fetchone()
        if row and row[0] != source:
            self.db.close()
            raise DataError("checkpoint source differs; use another output directory")
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO progress VALUES(1, ?, 1, NULL)", (source,))

    @property
    def next_page(self):
        return self.db.execute("SELECT next_page FROM progress").fetchone()[0]

    def count(self):
        return self.db.execute("SELECT COUNT(*) FROM assets").fetchone()[0]

    def save(self, items, next_page, total=None, *, raw_payload=None):
        cleaned = [validate(item) for item in items]
        if len({x["id"] for x in cleaned}) != len(cleaned):
            raise DataError("duplicate IDs within page")
        with self.db:
            if raw_payload is not None:
                self.db.execute("INSERT OR REPLACE INTO raw_pages VALUES(?,?)", (self.next_page, json.dumps(raw_payload,ensure_ascii=False)))
            old_total = self.db.execute("SELECT total FROM progress").fetchone()[0]
            if total is not None and old_total is not None and total != old_total:
                raise DataError("source total changed; restart with a fresh snapshot")
            self.db.executemany("INSERT INTO assets VALUES(?, ?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",
                                [(x["id"], json.dumps(x, ensure_ascii=False)) for x in cleaned])
            if next_page is None and total is not None and self.count() != total:
                raise DataError("final unique count does not match source total")
            self.db.execute("UPDATE progress SET next_page=?, total=COALESCE(?, total)", (next_page, total))

    def export(self, path):
        records = [json.loads(row[0]) for row in self.db.execute("SELECT payload FROM assets ORDER BY id")]
        target = Path(path)
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(target)

    def export_snapshot(self, directory, scope="all"):
        directory = Path(directory)
        source, next_page, total = self.db.execute("SELECT source,next_page,total FROM progress").fetchone()
        pages = [{"page":r[0],"payload":json.loads(r[1])} for r in self.db.execute("SELECT page,payload FROM raw_pages ORDER BY page")]
        manifest = {"format_version":1,"source":source,"scope":scope,"complete":next_page is None,
                    "count":self.count(),"total":total}
        for name, data in (("raw_pages.json",pages),("manifest.json",manifest)):
            target = directory / name
            temp = target.with_suffix(".tmp")
            temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
            temp.replace(target)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.db.close()
