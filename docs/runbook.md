# 运行与故障处理

## 安装与入口

在项目目录安装 `python -m pip install -e ".[test]"`，执行 `python -m playwright install chromium`。
完整演示：`python -m asset_harvester pipeline-demo --output data/warehouse-demo`。
报表：打开 `data/warehouse-demo/reports/index.html`。
测试：`python -m pytest -q`。首次依赖和浏览器安装需要网络，测试数据源位于本地。

## 固定采集线与恢复

终端 A：`python -m asset_harvester.demo --port 8765 --scenario chaos`。
终端 B：`python -m asset_harvester collect --output data/job1 --max-pages 1`，随后去掉 max-pages 重跑。
保持站点进程和端口一致。采集目录绑定传输来源与分类；数据和检查点位于本地 SQLite，单目录不应并发运行采集器。

每次独立 demo 采用随机端口；默认自动创建新目录。三日 pipeline-demo 为每次采集创建独立 run-id；重复使用同一数仓目录时，已成功批次按指纹幂等。

## 调度与发布

采集完成后执行 warehouse-load，只有成功发布后再执行 warehouse-report。
CLI 预期停止返回 2；可由外部调度器检查退出码。当前没有邮件或消息通知。
未提供常驻调度服务，所有任务通过 CLI 顺序执行。

仓库成功日快照按来源递增。历史补数或更正：准备保留的原始日快照，按日期导入新的数据库，核对每层指标后切换报表路径。不要手工修改进度、ID 字典或历史有效期。

ODS 在分析事务前保存。质量失败可查询 etl_batches 和 quality_issues。临时数据库写入失败解除后，可用同一输入重跑。失败历史记录仍保留；重试成功后批次状态更新，已有质量问题作为尝试审计保留。

## 常见故障

| 现象 | 检查与处置 |
|---|---|
| Chromium executable not found | 用同一 Python 安装 Chromium；PLAYWRIGHT_BROWSERS_PATH 在安装和运行时必须一致 |
| localhost 连接失败 | 检查服务、端口和本机代理规则 |
| checkpoint source differs | 使用原服务端口续跑，或新目录重新采集 |
| 429 / 503 重试耗尽 | 等待来源恢复，使用原采集目录重跑 |
| 403 / DOM 选择器失效 | 人工检查访问状态或适配器；失败页不提交 |
| snapshot incomplete | 补全采集后重新入仓；不能将部分结果当完整日快照 |
| raw page evidence missing | 旧版本输出不含原始页，使用新目录重新采集 |
| same-day snapshot conflict | 检查日期与来源；需要更正则重建独立仓库 |
| loads must be chronological | 先补齐早期日期，或按日期重建新库 |
| missing successful daily snapshots | 补齐查询区间每一天，不能静默忽略缺日 |
| SQL/Bitmap mismatch | 停止使用该集合结果；检查数据完整性并从原始快照重建 |
| database locked | 排除并发写者，使用本地磁盘 |
| 报表未更新 | 数据库提交与文件导出分离；重新执行 warehouse-report |

## 日志与文件

采集事件为追加 JSONL，关键事件包括 login、discovered、retry、page_committed、halt、finished。
report.json 是成功调用的统计；异常时检查新事件和退出码，旧报告可能是上次调用结果。
业务日期由入仓参数指定，实际处理时间为 UTC 批次时间；合成三日演示采用固定业务日期。

数仓提交后导出文件若失败，不回滚已发布数据。重新导出即可恢复。
备份仓库应关闭所有写连接后复制，或使用 SQLite backup API；WAL 活跃时不要只复制主数据库文件。

## 运行边界

适配器只连接本地 HTTP，演示账号 demo/demo 不用于生产鉴权。
单写者本地仓库，无分布式租约、代理池、磁盘会话状态与源端 CDC。
首次接口发现的浏览器超时直接停止；数据库初始化失败可能早于 halt 日志建立。
Dockerfile 已提供；镜像构建尚未验证。跨日属性版本不表示素材在线或删除状态。
