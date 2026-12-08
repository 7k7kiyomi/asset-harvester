# AssetHarvester
### 素材元数据采集、增量数仓与质量分析

Python · Playwright · SQLite · Roaring Bitmap · SQL

AssetHarvester 将浏览器采集、原始快照、数仓分层、属性历史和统计报表串成可恢复的数据流水线。支持接口与 DOM 两种采集路径，使用本地动态素材服务复现会话失效、限流和服务端故障。

## 数据流程

```text
Playwright 登录 / 筛选 / 分页
           ↓
原始页与采集检查点同事务落盘
           ↓
ODS  原始响应、批次、来源、业务日期
           ↓ 完整性 / 字段 / 唯一键校验
DWD  每日素材明细 + 稳定 ID 字典 + SCD2 属性历史
           ↓ SQL 聚合 / Roaring 每日集合
DWS  每日分类指标与素材集合
           ↓
ADS  来源日指标、JSON / CSV / HTML 报表
```

数仓使用 SQLite 本地运行。数仓分层是数据模型，运行时不依赖 Hive、Spark 或 Hadoop 集群。

## 快速开始

Python 3.10+。在项目根目录执行：

```bash
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[test]"
python -m playwright install chromium
python -m asset_harvester pipeline-demo --output data/warehouse-demo
python -m pytest -q
```

`pipeline-demo` 会启动三次本地素材服务，通过真实 Chromium 采集三份日快照，依次入仓并生成报表。业务日期固定为 2026-12-01 至 2026-12-03，用于确定性测试；实际采集时间保留在事件日志和批次元数据中。

| 指标 | 第一天 | 第二天 | 第三天 |
|---|---:|---:|---:|
| 当日观测素材 | 30 | 30 | 31 |
| 历史首次发现 | 30 | 1 | 1 |
| 属性发生变化 | 0 | 1 | 1 |

三天累计观测 91 条，去重后共有 32 个素材；三天都出现的有 29 个。第二天移除素材 002、新增 031、修改素材 001 面数；第三天新增 032、修改素材 003 许可证。第二天采集注入 401、429、503 故障。

## 输出

```text
data/warehouse-demo/
  warehouse.db                      # ODS、DWD、DWS、ADS 与批次审计
  collector/<run-id>/<business-date>/
    assets.db                       # 采集结果、原始页和恢复检查点
    assets.json                     # 标准字段导出
    raw_pages.json                  # 原始响应页，保留额外字段
    manifest.json                   # 来源、范围、完整状态、数量
    events.jsonl                    # 登录、重试、页面提交、停止事件
    report.json                     # 本次采集统计
  reports/
    index.html                      # 可直接打开的分析报表
    daily.csv                       # 来源每日指标
    summary.json                    # 分层汇总与批次状态
    bitmap.json                     # SQL / Bitmap 集合核对
```

重复运行同一 `pipeline-demo --output` 会重新采集并校验内容指纹，已成功入仓的相同日快照不会重复发布。每次采集尝试保存在独立 run-id 目录。

## 独立采集与入仓

终端 A：

```bash
python -m asset_harvester.demo --scenario chaos --port 8765
```

终端 B：

```bash
python -m asset_harvester collect --output data/day1 --max-pages 1
python -m asset_harvester collect --output data/day1
python -m asset_harvester warehouse-load --input data/day1 --warehouse data/catalog.db --source local-catalog --date 2026-12-01
python -m asset_harvester warehouse-report --warehouse data/catalog.db --output data/catalog-report
```

只有完整的全分类快照可发布。部分采集或分类筛选快照会保留原始审计记录，但不会进入分析层。`--source` 是稳定业务来源标识，与临时 HTTP 端口分离；不同数据源使用不同标识。

DOM 路径与浏览器可视化：

```bash
python -m asset_harvester demo --scenario normal --mode dom --output data/dom
python -m asset_harvester pipeline-demo --output data/visible --headed
```

接口路径使用 `expect_response` 观察筛选请求，通过 `context.request` 复用会话；DOM 路径使用 CSS 与相对 XPath 提取，并与接口数据核对。DOM 解析失败会停止当前页提交。

## 跨天集合查询

```bash
python -m asset_harvester warehouse-bitmap --warehouse data/warehouse-demo/warehouse.db --source demo-catalog --start 2026-12-01 --end 2026-12-03 --operation union
python -m asset_harvester warehouse-bitmap --warehouse data/warehouse-demo/warehouse.db --source demo-catalog --start 2026-12-01 --end 2026-12-03 --operation intersection
python -m asset_harvester warehouse-bitmap --warehouse data/warehouse-demo/warehouse.db --source demo-catalog --start 2026-12-01 --end 2026-12-03 --operation difference
```

- `union`：区间内至少出现一次；演示结果 32。
- `intersection`：区间每天都出现；演示结果 29。
- `difference`：末日集合减首日集合；演示结果 2，不代表历史首次发现。
- `--category furniture`：按每日观测分类筛选；每天必须存在成功快照，缺日会拒绝查询。

每次查询均比较 SQL 与 Bitmap 的完整成员集合，返回成员、数量、序列化读取字节数和两条查询路径耗时。小规模样例不保证 Bitmap 更快，不据此推导生产性能。

## 可靠性与质量

| 环节 | 处理 |
|---|---|
| 采集分页 | 数据、原始页与下一页游标同一事务提交 |
| 401 | 有限重登，不推进失败页 |
| 429 / 5xx | Retry-After 或指数退避；重试预算耗尽后停止 |
| 403 / DOM 失效 | 停止，保留已提交进度 |
| 原始入仓 | ODS 与批次元数据先持久化；校验失败保留审计 |
| 分层发布 | ID 字典、历史、DWD、DWS 与成功状态同事务提交 |
| 重跑 | 同源、同日、同指纹幂等；同日不同内容拒绝 |
| 日期与补数 | 按来源递增入仓；迟到更正需重建独立仓库 |
| 数量核对 | 原始条数、去重条数、明细条数、分类汇总与集合数量一致 |

详见[数据模型与指标](docs/warehouse.md)、[运维手册](docs/runbook.md)、[验证记录](docs/validation.md)。

## 实现范围

本地采集适配器仅连接 localhost / 127.0.0.1，演示素材为合成元数据。字段历史只表达属性变化：当天未观测到某素材不等于删除，是否出现应查询每日明细。

当前没有外站适配、账号池、代理池、分布式 worker、对象存储和实时 CDC。SQLite 为单写者架构；首次接口发现时的浏览器操作超时会停止，数据库初始化失败可能发生在事件日志建立之前。旧采集目录若缺少原始页证据，需要使用新目录重新采集。

## 代码结构

```text
src/asset_harvester/
  crawler.py / store.py       # 浏览器采集、原始页、断点
  demo.py / pipeline.py       # 本地动态服务与三日流水线
  warehouse_schema.sql        # 分层表、约束与应用视图
  warehouse.py                # 批次入库、校验、增量与属性历史
  bitmap.py                   # 每日集合与 SQL 对照
  reporting.py                # JSON、CSV、HTML 输出
  __main__.py                 # 命令行入口
tests/                        # 采集、数仓、集合与报表测试
examples/warehouse/           # 合成演示的实际输出
```

## Docker

```bash
docker build -t asset-harvester .
docker run --rm --init --ipc=host asset-harvester python -m asset_harvester pipeline-demo
```

容器输出位于 `/app/data`。保留结果需挂载该目录。Dockerfile 已提供，容器构建验证状态见验证记录。

技术参考：[Playwright API testing](https://playwright.dev/python/docs/api-testing)、[SQLite transactions](https://www.sqlite.org/lang_transaction.html)、[PyRoaring API](https://pyroaringbitmap.readthedocs.io/en/latest/)。
