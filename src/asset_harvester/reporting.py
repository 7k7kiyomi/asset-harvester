"""Portable SQL-backed JSON, CSV and self-contained HTML reports."""
import csv
import html
import json
from pathlib import Path

def export_reports(warehouse, directory):
    output=Path(directory)
    output.mkdir(parents=True,exist_ok=True)
    db=warehouse.db
    daily=[dict(r) for r in db.execute("SELECT * FROM ads_source_daily ORDER BY source,business_date")]
    categories=[dict(r) for r in db.execute("SELECT * FROM dws_category_daily ORDER BY source,business_date,category")]
    batches=[dict(r) for r in db.execute("SELECT source,business_date,status,records,error FROM etl_batches ORDER BY source,business_date,created_at")]
    summary={"historical_distinct":db.execute("SELECT count(*) FROM dim_asset").fetchone()[0],
             "history_versions":db.execute("SELECT count(*) FROM dim_asset_history").fetchone()[0],
             "successful_batches":sum(r["status"]=="success" for r in batches),
             "failed_batches":sum(r["status"]=="failed" for r in batches),
             "daily":daily,"categories":categories,"batches":batches}
    write_json(output/"summary.json",summary)
    fields=["source","business_date","asset_count","new_count","updated_count","total_triangles","avg_triangles"]
    with (output/"daily.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=fields)
        writer.writeheader()
        for row in daily:
            values={k:row[k] for k in fields}
            if values["source"].startswith(("=","+","-","@")):
                values["source"]="'"+values["source"]
            writer.writerow(values)
    def esc(value):
        return html.escape(str(value)) if value is not None else "—"
    def table(rows, columns):
        header="".join("<th>"+esc(label)+"</th>" for _,label in columns)
        body="".join("<tr>"+"".join("<td>"+esc(row[key])+"</td>" for key,_ in columns)+"</tr>" for row in rows)
        return "<div class='scroll'><table><thead><tr>"+header+"</tr></thead><tbody>"+body+"</tbody></table></div>"
    daily_table=table(daily,[("source","来源"),("business_date","业务日期"),("asset_count","当日素材"),("new_count","首次发现"),("updated_count","字段更新"),("avg_triangles","平均面数")])
    category_table=table(categories,[("source","来源"),("business_date","业务日期"),("category","分类"),("asset_count","数量"),("new_count","首次发现"),("updated_count","字段更新")])
    batch_table=table(batches,[("source","来源"),("business_date","业务日期"),("status","状态"),("records","记录数"),("error","失败原因")])
    maximum=max((r["asset_count"] for r in daily),default=1) or 1
    bars="".join(f"<div class='bar-row'><span>{esc(r['source'])}<br>{esc(r['business_date'])}</span><div class='track'><div class='bar' style='width:{r['asset_count']/maximum*100:.2f}%'></div></div><b>{r['asset_count']}</b></div>" for r in daily)
    cards="".join(f"<div class='card'><small>{label}</small><strong>{value}</strong></div>" for label,value in [
        ("历史唯一素材",summary["historical_distinct"]),("属性历史版本",summary["history_versions"]),
        ("已发布批次",summary["successful_batches"]),("失败批次",summary["failed_batches"])])
    page=f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>AssetHarvester · 数据质量与素材分析</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f3f5f2;color:#19382f;font:15px/1.6 system-ui,"Microsoft YaHei",sans-serif}}
main{{max-width:1160px;margin:auto;padding:42px 24px 70px}}header{{border-bottom:2px solid #294e40;padding-bottom:24px;margin-bottom:26px}}
.eyebrow{{font:12px monospace;letter-spacing:2px;color:#527965}}h1{{font-size:34px;line-height:1.3;margin:12px 0}}h2{{font-size:21px;margin:0 0 16px}}
p{{color:#586961}}.cards{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:24px}}
.card{{background:#214d3d;color:white;padding:20px;border-radius:5px}}small{{display:block;color:#d2dfd7}}strong{{font-size:36px;font-weight:500}}
section{{background:white;border:1px solid #dfe6df;padding:24px;margin-top:20px;border-radius:5px}}
.scroll{{overflow:auto}}table{{width:100%;border-collapse:collapse;white-space:nowrap;text-align:left}}th{{background:#edf2ec;font-size:13px}}td,th{{padding:11px 13px;border-bottom:1px solid #e5eae4}}td:last-child{{white-space:normal;min-width:100px}}
.bar-row{{display:grid;grid-template-columns:185px 1fr 42px;gap:12px;align-items:center;margin:14px 0}}.bar-row span{{overflow-wrap:anywhere;font-size:12px}}.track{{height:20px;background:#edf2ec}}.bar{{height:100%;background:#487f65}}b{{text-align:right}}
footer{{font-size:12px;margin-top:24px;color:#687c6f}}
@media(max-width:650px){{.cards{{grid-template-columns:repeat(2,1fr)}}h1{{font-size:26px}}section{{padding:16px}}.bar-row{{grid-template-columns:120px 1fr 30px}}}}
</style><main><header><div class="eyebrow">ASSETHARVESTER / WAREHOUSE</div><h1>素材数据与采集质量</h1>
<p>ODS 原始快照 → DWD 每日明细与属性历史 → DWS 分类汇总与集合 → ADS 分析报表</p></header>
<div class="cards">{cards}</div><section><h2>每日素材规模</h2>{bars}<p>每日快照数量不可直接相加作为跨天唯一素材数。</p></section>
<section><h2>每日指标</h2>{daily_table}</section><section><h2>分类分布</h2>{category_table}</section>
<section><h2>批次状态</h2>{batch_table}</section><footer>首次发现按来源全历史计算；字段更新与上一次观察值比较。当前快照缺失不等同于素材已删除。</footer></main></html>"""
    (output/"index.html").write_text(page,encoding="utf-8")
    return summary

def write_json(path,data):
    path=Path(path)
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    temp.replace(path)
