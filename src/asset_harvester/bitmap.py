"""Daily Roaring sets compared with independent SQL membership queries."""
from datetime import date, timedelta
from time import perf_counter
from pyroaring import BitMap
from .warehouse import WarehouseError

def compare_range(warehouse, source, start, end, *, category="all", operation="union"):
    first,last = date.fromisoformat(start),date.fromisoformat(end)
    if first>last or (last-first).days>365:
        raise WarehouseError("range must be ordered and at most 366 days")
    if operation not in {"union","intersection","difference"}:
        raise WarehouseError("unknown bitmap operation")
    days=[(first+timedelta(days=i)).isoformat() for i in range((last-first).days+1)]
    db=warehouse.db
    available={r[0] for r in db.execute("SELECT business_date FROM etl_batches WHERE source=? AND status='success' AND business_date BETWEEN ? AND ?",(source,start,end))}
    if set(days)!=available:
        raise WarehouseError("missing successful daily snapshots in requested range")
    t=perf_counter()
    by_day={day:BitMap() for day in days}
    rows=db.execute("SELECT business_date,bitmap FROM dws_bitmap_daily WHERE source=? AND business_date BETWEEN ? AND ? AND (?='all' OR category=?)",
                    (source,start,end,category,category)).fetchall()
    stored_bytes=0
    for row in rows:
        by_day[row[0]] |= BitMap.deserialize(row[1])
        stored_bytes += len(row[1])
    result=by_day[days[0]].copy()
    if operation=="union":
        for day in days[1:]:
            result |= by_day[day]
    elif operation=="intersection":
        for day in days[1:]:
            result &= by_day[day]
    else:
        result=by_day[days[-1]] - by_day[days[0]]
    bitmap_seconds=perf_counter()-t
    condition="source=? AND business_date BETWEEN ? AND ? AND (?='all' OR category=?)"
    params=(source,start,end,category,category)
    t=perf_counter()
    if operation=="union":
        query=f"SELECT DISTINCT asset_key FROM dwd_assets_daily WHERE {condition}"
        sql_keys={r[0] for r in db.execute(query,params)}
    elif operation=="intersection":
        query=f"SELECT asset_key FROM dwd_assets_daily WHERE {condition} GROUP BY asset_key HAVING count(DISTINCT business_date)=?"
        sql_keys={r[0] for r in db.execute(query,(*params,len(days)))}
    else:
        query="""SELECT asset_key FROM dwd_assets_daily WHERE source=? AND business_date=? AND (?='all' OR category=?)
                 EXCEPT SELECT asset_key FROM dwd_assets_daily WHERE source=? AND business_date=? AND (?='all' OR category=?)"""
        sql_keys={r[0] for r in db.execute(query,(source,end,category,category,source,start,category,category))}
    sql_seconds=perf_counter()-t
    if set(result)!=sql_keys:
        raise WarehouseError("SQL/Bitmap exact membership mismatch")
    id_map={r[0]:r[1] for r in db.execute("SELECT asset_key,asset_id FROM dim_asset WHERE source=?",(source,))}
    return {"source":source,"start":start,"end":end,"category":category,"operation":operation,
            "bitmap_count":len(result),"sql_count":len(sql_keys),"match":True,
            "asset_ids":sorted(id_map[k] for k in result),
            "bitmap_seconds":round(bitmap_seconds,9),"sql_seconds":round(sql_seconds,9),
            "serialized_bytes_read":stored_bytes}
