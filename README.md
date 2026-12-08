# AssetHarvester
### 可恢复的素材元数据采集与质量核验

Python · Playwright · SQLite · pytest

基于 Python 和 Playwright 的素材元数据采集工具，支持登录、筛选、接口发现、分页采集、数据校验与断点恢复。项目自带本地素材目录服务，可复现会话过期、限流和服务端故障。

## 解决什么问题

一次性脚本容易在登录过期、限流或中断后漏页、重复写入，且难以证明结果完整。本项目把**每页数据和下一页游标放进同一 SQLite 事务**，通过唯一键去重和最终数量核对保证本地演示快照完整；异常留下可恢复检查点及 JSONL 事件。

## 事务与恢复

“重试请求”与“推进业务进度”必须分开。若先保存进度再落数据，崩溃会漏采；反过来则可能重采。本项目允许页面重放，用 upsert 消除重复影响，并原子提交数据与进度。会话失效时重新经过带 CSRF 校验的表单登录，再从未提交页继续。测试会让第二页依次返回 **401 → 429 → 503 → 200**，核对最终仍为 30 条唯一素材。

## 快速运行

Python 3.10+。在项目根目录执行：

```bash
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows PowerShell 改用：.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[test]"
python -m playwright install chromium
python -m asset_harvester demo --output data/first-run
python -m pytest -q
```

一条 demo 命令自动启动本地站点、运行 Chromium、注入故障并生成：
- `assets.db`：SQLite 结果和检查点。
- `assets.json`：按 ID 排序的素材记录。
- `events.jsonl`：登录、重试、页面提交、停止事件；不记录 Cookie。
- `report.json`：本次运行页数、重试次数、登录次数、累计记录数、是否完成和耗时。

每次 `demo` 使用随机端口；不指定 `--output` 时自动创建唯一的 `data/demo-<run-id>` 目录。显式指定 `--output` 时，**请使用新的输出目录**。需要演示跨进程续跑时使用下面的固定站点命令。

## 三分钟演示：中断与恢复

终端 A 保持运行：

```bash
python -m asset_harvester.demo --scenario chaos --port 8765
```

终端 B：

```bash
# 只提交第一页，留下 page=2 的检查点
python -m asset_harvester collect --output data/resume --max-pages 1
# 重开浏览器，重新登录，从第二页继续；经历 401/429/503 后完成
python -m asset_harvester collect --output data/resume
# 完成任务再运行，直接导出已有结果，不重复采集
python -m asset_harvester collect --output data/resume
```

第二条命令预期累计 30 条，`complete: true`。输出目录绑定来源 URL 和分类，换来源或分类请换目录。目录完成后代表固定快照；刷新采集同样使用新目录。单个输出目录只支持一个采集进程。

## DOM 与接口两种模式

```bash
python -m asset_harvester demo --scenario normal --mode dom --output data/dom-run
python -m asset_harvester demo --scenario normal --category furniture --output data/furniture-run
```

接口模式：浏览器填表登录、选择分类并点击筛选；通过 `expect_response` 捕获真实请求，再使用 `context.request` 共享 Cookie 分页。
DOM 模式：在页面中执行其分页函数，使用 CSS `article.asset` 和相对 XPath `.//h2` 抽取，并逐页比对接口结果。
`--headed` 可显示浏览器窗口（需完整 Chromium 安装和图形环境）。

## 可靠性策略

| 情况 | 行为 | 检查点 |
|---|---|---|
| 401 登录失效 | 有限次数重新表单登录 | 当前页保持 |
| 429 限流 | 优先遵守 Retry-After；支持秒数/HTTP 日期 | 当前页保持 |
| 500/502/503/504、浏览器传输异常 | 指数退避加抖动，最多 4 次重试 | 当前页保持 |
| Retry-After 超过 60 秒 | 停止，交给运维稍后恢复 | 当前页保持 |
| 403 | 停止并产生 halt 事件 | 当前页保持 |
| 字段错误、重复 ID、游标倒退、总数变化 | 停止，整页不提交 | 当前页保持 |
| 最后一页去重总数不匹配 | 事务回滚并停止 | 当前页保持 |
| 任务中断 | 从最后已提交页之后恢复 | 数据和游标同事务 |

默认并发为 1；成功页面之间限速。CLI 停止时返回非零退出码，便于调度器告警。当前告警为本地事件与退出码，未接入邮件、飞书或 Prometheus。

## 适用范围

当前适配器仅支持本机 HTTP 素材服务，使用合成元数据验证采集流程。单个输出目录只支持一个采集进程；代理池、账号池、验证码处理、对象存储和分布式任务协调未实现。接入其他数据源需要新增适配器并补充对应测试。

## 工程结构

```text
src/asset_harvester/
  demo.py       # 本地动态站、CSRF 登录、故障注入
  crawler.py    # Playwright 采集与恢复策略
  store.py      # 校验、幂等写入、事务检查点、导出
  __main__.py   # 一键演示与固定目标采集 CLI
tests/          # 持久化与真实 Chromium 测试
docs/           # 运维手册与验证记录
examples/       # 实测合成数据与事件示例
```

## Docker

```bash
docker build -t asset-harvester .
docker run --rm --init --ipc=host asset-harvester
```

输出默认位于容器的 `/app/data/demo-<run-id>`，容器退出后删除。需要保留时挂载主机目录到 `/app/data`，并为不同 demo 运行指定不同子目录。Docker 配置已提供；本地未安装 Docker，构建结果以实际 CI/部署验证为准。

阅读 [运维手册](docs/runbook.md)和[验证记录](docs/validation.md)。

技术依据：[Playwright 会话共享与 API 测试](https://playwright.dev/python/docs/api-testing)、[APIRequestContext](https://playwright.dev/python/docs/api/class-apirequestcontext)、[等待网络响应](https://playwright.dev/python/docs/api/class-page#page-expect-response)。
