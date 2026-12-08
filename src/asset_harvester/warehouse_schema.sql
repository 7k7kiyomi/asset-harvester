PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS etl_batches (
 batch_id TEXT PRIMARY KEY, source TEXT NOT NULL, business_date TEXT NOT NULL,
 fingerprint TEXT NOT NULL, manifest TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('staged','failed','success')),
 created_at TEXT NOT NULL, finished_at TEXT, records INTEGER, error TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_success_per_day
 ON etl_batches(source,business_date) WHERE status='success';
CREATE TABLE IF NOT EXISTS ods_pages (
 batch_id TEXT NOT NULL REFERENCES etl_batches(batch_id), page INTEGER NOT NULL,
 raw_payload TEXT NOT NULL, PRIMARY KEY(batch_id,page)
);
CREATE TABLE IF NOT EXISTS quality_issues (
 issue_id INTEGER PRIMARY KEY, batch_id TEXT NOT NULL REFERENCES etl_batches(batch_id),
 rule TEXT NOT NULL, record_id TEXT, detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dim_asset (
 asset_key INTEGER PRIMARY KEY AUTOINCREMENT CHECK(asset_key<=4294967295),
 source TEXT NOT NULL, asset_id TEXT NOT NULL,
 first_seen_date TEXT NOT NULL, last_seen_date TEXT NOT NULL,
 latest_hash TEXT NOT NULL, UNIQUE(source,asset_id)
);
CREATE TABLE IF NOT EXISTS dim_asset_history (
 asset_key INTEGER NOT NULL REFERENCES dim_asset(asset_key), source TEXT NOT NULL,
 asset_id TEXT NOT NULL, name TEXT NOT NULL, category TEXT NOT NULL,
 license TEXT NOT NULL, triangles INTEGER NOT NULL,
 valid_from TEXT NOT NULL, valid_to TEXT,
 PRIMARY KEY(asset_key,valid_from),
 CHECK(valid_to IS NULL OR valid_to>valid_from)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_version ON dim_asset_history(asset_key) WHERE valid_to IS NULL;
CREATE TABLE IF NOT EXISTS dwd_assets_daily (
 source TEXT NOT NULL, business_date TEXT NOT NULL, asset_key INTEGER NOT NULL REFERENCES dim_asset(asset_key),
 batch_id TEXT NOT NULL REFERENCES etl_batches(batch_id),
 name TEXT NOT NULL, category TEXT NOT NULL, license TEXT NOT NULL, triangles INTEGER NOT NULL CHECK(triangles>=0),
 is_new INTEGER NOT NULL, is_updated INTEGER NOT NULL,
 PRIMARY KEY(source,business_date,asset_key)
);
CREATE INDEX IF NOT EXISTS daily_range ON dwd_assets_daily(source,business_date,category);
CREATE TABLE IF NOT EXISTS dws_category_daily (
 source TEXT NOT NULL, business_date TEXT NOT NULL, category TEXT NOT NULL,
 asset_count INTEGER NOT NULL, new_count INTEGER NOT NULL, updated_count INTEGER NOT NULL,
 total_triangles INTEGER NOT NULL, avg_triangles REAL NOT NULL,
 PRIMARY KEY(source,business_date,category)
);
CREATE TABLE IF NOT EXISTS dws_bitmap_daily (
 source TEXT NOT NULL, business_date TEXT NOT NULL,
 category TEXT NOT NULL, bitmap BLOB NOT NULL, cardinality INTEGER NOT NULL,
 PRIMARY KEY(source,business_date,category)
);
CREATE VIEW IF NOT EXISTS ads_source_daily AS
 SELECT b.source,b.business_date,b.batch_id,
 count(d.asset_key) AS asset_count,coalesce(sum(d.is_new),0) AS new_count,
 coalesce(sum(d.is_updated),0) AS updated_count,
 coalesce(sum(d.triangles),0) AS total_triangles,
 avg(d.triangles) AS avg_triangles
 FROM etl_batches b LEFT JOIN dwd_assets_daily d ON b.batch_id=d.batch_id
 WHERE b.status='success' GROUP BY b.batch_id;
