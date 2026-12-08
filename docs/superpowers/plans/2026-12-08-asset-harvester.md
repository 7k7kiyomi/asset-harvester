# AssetHarvester Implementation Plan

**Goal:** 可复现的素材采集作品及故障恢复证据。
**Architecture:** 本地标准库 HTTP 服务、Playwright 浏览器/接口共享会话、SQLite 原子检查点。
**Tech Stack:** Python 3.10+, Playwright, pytest, SQLite, Docker。

- [x] tests/test_store.py：验证幂等、坏数据整页回滚、游标绑定；pytest 观察缺失模块失败，再实现 store.py。
- [x] tests/test_e2e.py：在实际 Chromium 上验证 30 条采集、恢复、401/429/503、403 和坏数据；先失败，再实现 demo.py、crawler.py、__main__.py。
- [x] python -m pytest -q：全部通过；运行 CLI 导出并核对数量。
- [x] README、docs/interview.md、docs/runbook.md、Dockerfile 和 GitHub Actions；检查敏感文件，提交并上传。
