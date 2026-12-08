# 测试与验证

## 环境与结果

| 环境 | 结果 |
|---|---|
| Windows / Python 3.10 / pytest 8.4.2 | 22 项测试通过，47.00 秒 |
| Ubuntu / Python 3.12 / GitHub Actions | 22 项测试通过，30.55 秒 |

浏览器自动化使用 Playwright 1.65.3 和 Chromium 159.0.8154.6。
[CI 运行记录](https://github.com/7k7kiyomi/asset-harvester/actions/runs/48003415193)

## 覆盖场景

- 浏览器表单登录、分类筛选、接口分页和 CSS/XPath 解析。
- 会话过期后重新登录，429 与 503 有限重试。
- 初次筛选请求限流恢复。
- 分页中断后续跑，重复执行保持幂等。
- 403、重试耗尽和数据格式异常时停止。
- DOM 选择器失效时禁止回退提交未经页面核验的数据。
- 数据库写入失败时整页回滚并记录停止事件。
- 终页唯一条数核对、上游总数变化和页内重复 ID 检查。
- 连续运行默认 demo 时隔离输出目录。

## 演示输出

chaos 场景完成 3 页采集，经历 3 次重试和 2 次登录，最终生成 30 条唯一记录。
示例数据、报告和事件日志见 `examples/`。数据为本地合成素材元数据。

## 已知限制

- 当前为固定快照采集；不能据此推导外部网站的生产成功率或吞吐量。
- 未执行断电与文件系统损坏测试。
- 单个输出目录不支持多个采集进程并发写入。
- 首次接口发现时的浏览器操作超时会停止；HTTP 401/429/5xx 与分页传输异常有有限重试。
- 数据库连接或初始化失败可能发生在 halt 日志初始化之前。
- Dockerfile 已提供，尚未执行容器构建验证；Ubuntu CI 直接运行 Python 测试。

## 复现

```bash
python -m pip install --upgrade pip
python -m pip install -e ".[test]"
python -m playwright install chromium
python -m pytest -q
python -m asset_harvester demo
```
