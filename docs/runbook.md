# 运行与故障处理

## 安装与核验

按 README 安装依赖和 Chromium。运行 `python -m pytest -q`，再执行一次新输出目录的 demo。
测试不依赖公网网站，但首次依赖与浏览器安装需要网络。

## 固定采集线

先运行 `python -m asset_harvester.demo --port 8765 --scenario normal`。
再运行 `python -m asset_harvester collect --url http://127.0.0.1:8765 --output data/job1`。
保持站点进程运行，在另一终端重跑同一命令可恢复。
同一输出目录不要并发执行多个采集器。数据库目录应位于可靠本地磁盘，不放网络共享目录。

## 排错

| 现象 | 检查与处理 |
|---|---|
| Chromium executable not found | 使用同一 Python 执行 `python -m playwright install chromium`；如配置 PLAYWRIGHT_BROWSERS_PATH，安装和运行必须一致 |
| 连接失败 | 检查本地站点是否启动、端口是否一致；本机 127.0.0.1 不应经过代理 |
| checkpoint source differs | URL 或分类变了，使用新输出目录，不要手改游标 |
| 401 后仍失败 | 检查本地 demo 账号与登录流程；日志不输出密码或 Cookie |
| 429 | 查看 retry 事件；超过预算停止后，等待再用原目录恢复 |
| 403 | 检查授权/服务状态，人工处理；不能无限重试 |
| 字段、游标、总数变化 | 停止当前快照，保留数据库排查来源契约，用新目录重新采集 |
| database locked | 检查是否同时运行多个采集进程；保持单写者 |
| 最终 count 不匹配 | 最后一页事务回滚，不把该任务标记完成；排查漏页、跨页重复或上游数据变化 |
| demo 第二次运行提示来源不同 | demo 使用随机端口；重复实验使用新目录，续跑使用固定端口 collect |

## 观察与告警

`events.jsonl` 为追加式日志。关键事件：login、discovered、retry、page_committed、halt、finished。
`report.json` 描述本次成功退出的调用；异常时以新增 halt 事件和退出码为准，旧报告可能来自上一次调用。
数据输出是累计结果，而 report.pages/retries/logins 为本次调用统计。

CLI 遇到预期停止返回 2，可由任务调度器基于退出码触发告警。当前没有外发通知功能。
运行异常无需删除数据库；先修复原因，再用同一来源和目录恢复。更换来源或刷新完成快照要换目录。

## 能力边界

本地演示适配器只连接 localhost/127.0.0.1 HTTP，不支持外站直接传 URL。
demo 站仅用于本机，合成账号固定 demo/demo，不用于生产鉴权。
跨运行重新登录；没有磁盘会话持久化、账号池、代理池、分布式租约和对象存储。
固定快照检测总数变化，但无法检测“总数相同而内容改变”的所有情况；真实站需服务端 snapshot ID 或稳定游标。

首次发现接口时，点击/等待响应的浏览器超时直接停止；数据库初始化失败可能早于事件记录，需查看终端异常。分页传输异常与 HTTP 错误的重试范围见 README。
