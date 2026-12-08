"""Auditable raw staging and atomic daily warehouse publication."""
import hashlib
import json
import sqlite3
from datetime import date, datetime, timezone
from importlib.resources import files
from pathlib import Path
from pyroaring import BitMap
from .store import validate, DataError

class WarehouseError(ValueError):
    pass

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

def utc_now():
    return datetime.now(timezone.utc).isoformat()

class Warehouse:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript(files("asset_harvester").joinpath("warehouse_schema.sql").read_text(encoding="utf-8"))

    def load(self, directory, source, business_date):
        source = source.strip()
        if not source:
            raise WarehouseError("source must be a nonempty stable catalog identifier")
        if date.fromisoformat(business_date).isoformat() != business_date:
            raise WarehouseError("date must use YYYY-MM-DD")
        directory = Path(directory)
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        pages = json.loads((directory / "raw_pages.json").read_text(encoding="utf-8"))
        if not isinstance(manifest, dict) or not isinstance(pages, list):
            raise WarehouseError("snapshot manifest/pages must be an object/list")
        identity = {"manifest": {k:v for k,v in manifest.items() if k != "source"}, "pages": pages}
        fingerprint = hashlib.sha256(canonical(identity).encode()).hexdigest()
        batch_id = hashlib.sha256(canonical([source,business_date,fingerprint]).encode()).hexdigest()
        # ODS is retained even when validation or publication fails.
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO etl_batches(batch_id,source,business_date,fingerprint,manifest,status,created_at) VALUES(?,?,?,?,?,'staged',?)",
                            (batch_id,source,business_date,fingerprint,canonical(manifest),utc_now()))
            for index,page in enumerate(pages,1):
                payload = page.get("payload") if isinstance(page,dict) else page
                self.db.execute("INSERT OR IGNORE INTO ods_pages VALUES(?,?,?)",(batch_id,index,canonical(payload)))
        try:
            self.db.execute("BEGIN IMMEDIATE")
            batch = self.db.execute("SELECT status FROM etl_batches WHERE batch_id=?",(batch_id,)).fetchone()
            if batch["status"] == "success":
                self.db.rollback()
                return {"status":"already_processed","batch_id":batch_id}
            prior = self.db.execute("SELECT business_date FROM etl_batches WHERE source=? AND status='success' ORDER BY business_date DESC LIMIT 1",(source,)).fetchone()
            if prior and prior["business_date"] == business_date:
                raise WarehouseError("same-day snapshot conflict; rebuild into a new warehouse for corrections")
            if prior and prior["business_date"] > business_date:
                raise WarehouseError("loads must be chronological per source; rebuild for backfills")
            records = self._validate_snapshot(manifest,pages)
            previous_keys = {r[0] for r in self.db.execute(
                "SELECT asset_key FROM dwd_assets_daily WHERE source=? AND business_date=?",
                (source,prior["business_date"] if prior else ""))}
            new_count,updated_count = 0,0
            current_keys = set()
            for record in records:
                value_hash = hashlib.sha256(canonical(record).encode()).hexdigest()
                existing = self.db.execute("SELECT * FROM dim_asset WHERE source=? AND asset_id=?",(source,record["id"])).fetchone()
                is_new = existing is None
                changed = existing is not None and existing["latest_hash"] != value_hash
                if is_new:
                    cursor = self.db.execute("INSERT INTO dim_asset(source,asset_id,first_seen_date,last_seen_date,latest_hash) VALUES(?,?,?,?,?)",
                        (source,record["id"],business_date,business_date,value_hash))
                    key = cursor.lastrowid
                else:
                    key = existing["asset_key"]
                    self.db.execute("UPDATE dim_asset SET last_seen_date=?,latest_hash=? WHERE asset_key=?",(business_date,value_hash,key))
                if changed:
                    self.db.execute("UPDATE dim_asset_history SET valid_to=? WHERE asset_key=? AND valid_to IS NULL",(business_date,key))
                if is_new or changed:
                    self.db.execute("INSERT INTO dim_asset_history VALUES(?,?,?,?,?,?,?,?,NULL)",
                        (key,source,record["id"],record["name"],record["category"],record["license"],record["triangles"],business_date))
                self.db.execute("INSERT INTO dwd_assets_daily VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (source,business_date,key,batch_id,record["name"],record["category"],record["license"],record["triangles"],int(is_new),int(changed)))
                current_keys.add(key)
                new_count += is_new
                updated_count += changed
            self.db.execute("""
                INSERT INTO dws_category_daily
                SELECT source,business_date,category,count(*),sum(is_new),sum(is_updated),sum(triangles),avg(triangles)
                FROM dwd_assets_daily WHERE batch_id=? GROUP BY source,business_date,category
            """,(batch_id,))
            for category_row in self.db.execute("SELECT DISTINCT category FROM dwd_assets_daily WHERE batch_id=?",(batch_id,)).fetchall():
                category = category_row[0]
                ids = [r[0] for r in self.db.execute("SELECT asset_key FROM dwd_assets_daily WHERE batch_id=? AND category=?",(batch_id,category))]
                bm = BitMap(ids)
                self.db.execute("INSERT INTO dws_bitmap_daily VALUES(?,?,?,?,?)",(source,business_date,category,bm.serialize(),len(bm)))
            if self.db.execute("SELECT count(*) FROM dwd_assets_daily WHERE batch_id=?",(batch_id,)).fetchone()[0] != len(records):
                raise WarehouseError("DWD row count reconciliation failed")
            summary_total = self.db.execute("SELECT coalesce(sum(asset_count),0) FROM dws_category_daily WHERE source=? AND business_date=?",(source,business_date)).fetchone()[0]
            bitmap_total = self.db.execute("SELECT coalesce(sum(cardinality),0) FROM dws_bitmap_daily WHERE source=? AND business_date=?",(source,business_date)).fetchone()[0]
            if summary_total != len(records) or bitmap_total != len(records):
                raise WarehouseError("DWS count reconciliation failed")
            self.db.execute("UPDATE etl_batches SET status='success',finished_at=?,records=?,error=NULL WHERE batch_id=?",(utc_now(),len(records),batch_id))
            self.db.commit()
            return {"status":"success","batch_id":batch_id,"records":len(records),"new":new_count,
                    "updated":updated_count,"missing_since_previous":len(previous_keys-current_keys)}
        except BaseException as exc:
            self.db.rollback()
            with self.db:
                self.db.execute("UPDATE etl_batches SET status='failed',finished_at=?,error=? WHERE batch_id=?",(utc_now(),str(exc),batch_id))
                self.db.execute("INSERT INTO quality_issues(batch_id,rule,detail) VALUES(?,?,?)",(batch_id,"snapshot_publication",str(exc)))
            if not isinstance(exc, Exception):
                raise
            raise WarehouseError(str(exc)) from exc

    def _validate_snapshot(self, manifest, pages):
        if manifest.get("format_version") != 1 or manifest.get("complete") is not True:
            raise WarehouseError("only complete version-1 snapshots can be published")
        if manifest.get("scope") != "all":
            raise WarehouseError("warehouse loads require an all-category snapshot")
        if not pages:
            raise WarehouseError("raw page evidence is missing")
        total = manifest.get("total")
        if type(total) is not int or total < 0 or type(manifest.get("count")) is not int:
            raise WarehouseError("invalid snapshot total/count")
        records,seen = [],set()
        for expected,page in enumerate(pages,1):
            if not isinstance(page,dict) or type(page.get("page")) is not int or page["page"] != expected:
                raise WarehouseError("raw page sequence is not contiguous")
            payload = page.get("payload")
            if not isinstance(payload,dict) or not isinstance(payload.get("items"),list) or type(payload.get("total")) is not int or payload["total"] != total:
                raise WarehouseError("invalid raw page schema or total drift")
            target = expected+1 if expected<len(pages) else None
            if payload.get("next_page","missing") != target or (target is not None and not payload["items"]):
                raise WarehouseError("raw page cursor mismatch")
            for raw in payload["items"]:
                record = validate(raw)
                if record["triangles"] > 2**63-1:
                    raise WarehouseError("triangle count exceeds SQLite INTEGER range")
                record = {k:(v.strip() if isinstance(v,str) else v) for k,v in record.items()}
                if record["id"] in seen:
                    raise WarehouseError("duplicate asset identity in snapshot")
                seen.add(record["id"])
                records.append(record)
        if len(records) != total or manifest["count"] != total:
            raise WarehouseError("raw/DWD snapshot count mismatch")
        return records

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.db.close()
