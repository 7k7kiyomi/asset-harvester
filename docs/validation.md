# 实测与能力边界

日期：2026-12-08（北京时间）
环境：Windows、Python 3.10、Playwright 1.65.3、Chromium Headless Shell 159.0.8154.6、pytest 8.4.2。

## 已执行

- 实现前运行测试：采集包缺失，测试收集失败。
- 初次实现：15 项测试通过。
- 独立代码审查发现 DOM 选择器失败仍提交 API 数据、demo 目录冲突、SQLite 错误缺失 halt 事件、首次筛选 HTTP 错误未重试。
- 新增 4 项回归测试，确认全部失败；修复后全套 19 项通过（47.55 秒）。
- 新增 3 项数据完整性核验全部通过：终页数量不符回滚、上游总数变化停止、页内重复 ID 拒绝。
- 可编辑安装成功，实际 CLI 完成：3 页、3 次重试、2 次登录、30 条唯一结果、complete=true。
- 最终完整测试：22 passed in 47.00s。
- 第二轮代码审查未发现新增阻塞问题。
- 示例数据和事件复制自实际合成站采集，见 examples/。

## 结果解释

每次重试和登录次数属于本地故障实验，不能推导生产成功率或吞吐量。
持续进程浏览器重启恢复已验证；未做断电/文件系统损坏测试。
当前只支持单个采集进程写一个输出目录，不提供多 worker 协调。
首次接口发现时的浏览器操作超时会停止，HTTP 401/429/5xx 有有限重试；分页传输异常有有限重试。
数据库连接/初始化失败会返回异常和非零退出，可能早于 halt 日志初始化。
Dockerfile 与 Ubuntu CI 配置已提供；本机无 Docker，未在本机验证 Linux 容器。
远端 CI 是否通过应以 GitHub Actions 实际运行结果为准。

## 复现

```bash
python -m pip install --upgrade pip
python -m pip install -e ".[test]"
python -m playwright install chromium
python -m pytest -q
python -m asset_harvester demo
```
