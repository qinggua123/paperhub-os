# PaperHub OS

[![ci](https://github.com/qinggua123/paperhub-os/actions/workflows/ci.yml/badge.svg)](https://github.com/qinggua123/paperhub-os/actions/workflows/ci.yml)

开放学术论文的检索、下载与文献管理平台。云端 2 核 4GB 部署目标，API key 走环境变量预留接口，核心引擎复用开源项目。范围与工单见 `SPEC.md` 与 `docs/WORK-ORDERS/`。

当前进度：WO-001 后端骨架与检索引擎、WO-002 下载引擎、WO-003 批量与导出、WO-004 Vue 前端、WO-005 Docker 部署包（部署步骤与验证清单见 `DEPLOY.md`，实测记录见 `DEPLOY-VERIFICATION.md`）。arXiv、Crossref 两个真实数据源可搜索，Crossref 可解析 DOI，Unpaywall 在配置 `CONTACT_EMAIL` 后提供开放版本识别。下载走官方开放渠道白名单（arXiv、OpenReview、ACL Anthology、bioRxiv、medRxiv、PMLR、PMC），SQLite 持久化队列加失败重试、pypdf 校验、缓存 TTL 与容量淘汰、SSRF 防护。已入库论文可按年份、来源、是否有 PDF、标题关键词筛选，批量建下载任务，导出 BibTeX 与 CSV。Paperdl 只留 Adapter 槽位，未安装时如实报告禁用。前端为 Vue 3 + Vite 四个视图（检索、论文库、下载任务、数据源），构建产物由 FastAPI 托管。Docker 部署包已在本服务器完成构建与实测，验证记录见 `DEPLOY-VERIFICATION.md`。

## 本地运行

需要 Python 3.11 以上。

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp ../.env.example ../.env   # 按需填 CONTACT_EMAIL 等槽位
set -a; source ../.env; set +a
DATABASE_URL=sqlite:///./data/db/paperhub.db .venv/bin/uvicorn app.main:app --port 8000
```

接口：

- `GET /health` 健康检查
- `GET /api/v1/search?q=attention+is+all+you+need&limit=20` 关键词搜索，跨源去重
- `GET /api/v1/resolve?doi=10.1038/nature12373` DOI 解析，也接受 arXiv id
- `GET /api/v1/sources` 数据源状态，未接通的源如实报告禁用原因
- `POST /api/v1/downloads` 建下载任务，body 三选一：`paper_id`、`doi`、`arxiv_id`
- `POST /api/v1/downloads/batch` 批量建下载任务，body 二选一：`paper_ids` 列表或 `filter` 筛选条件，逐项报告 created/skipped 原因，单批上限 `BATCH_MAX_ITEMS`（默认 100）
- `GET /api/v1/papers` 已入库论文列表，支持 `year_from`、`year_to`、`source`、`has_pdf`、`q` 筛选与 `limit`/`offset` 分页
- `GET /api/v1/papers/{id}` 论文详情
- `GET /api/v1/export?format=bibtex|csv` 导出筛选结果为文件下载，可带与列表相同的筛选条件
- `GET /api/v1/tasks/{id}` 查下载任务状态
- `GET /api/v1/files/{id}` 取已下载的 PDF，过期清理后返回 404

下载任务由独立 Worker 处理，API 只入队：

```bash
cd backend
.venv/bin/python -m app.workers.download_worker          # 常驻
.venv/bin/python -m app.workers.download_worker --once   # 处理当前到期任务后退出
```

## 前端

需要 Node 20 以上。生产构建后由后端直接托管，打开 `http://127.0.0.1:18475/` 即是界面：

```bash
cd frontend
npm ci
npm run build        # 产物输出 frontend/dist，后端自动托管
```

`frontend/dist` 不存在时后端只跑 API。部署时 dist 放在别处可用 `FRONTEND_DIST` 指向它。开发模式前后端分开跑，Vite 把 `/api` 代理到后端 8000 端口：

```bash
cd frontend
npm run dev          # http://127.0.0.1:5173
```

任务页列出本浏览器创建的下载任务（后端暂无任务列表接口），状态逐个向接口查询。

## 测试

```bash
cd backend
.venv/bin/python -m pytest -q
```

测试不访问网络，Adapter 解析用录制的真实响应样本。真实网络验证单独跑：

```bash
cd backend
.venv/bin/python scripts/live_check.py
.venv/bin/python scripts/live_download_check.py
.venv/bin/python scripts/live_batch_export_check.py
```

## 配置

全部槽位见 `.env.example`。无 key 或无联系邮箱时对应数据源自动禁用，`/api/v1/sources` 如实报告，不假装接通。真实值只放部署机器的 `.env`，不进仓库。


## GitHub 仓库与自动化部署

- 仓库：<https://github.com/qinggua123/paperhub-os>
- 工作流：`.github/workflows/ci.yml`（push `main` / PR / 手动触发）
  1. `backend-tests`：Python 3.12 安装依赖并运行 70 项 pytest
  2. `frontend-build`：Node 24 执行 `npm ci && npm run build`
  3. `integration-and-publish`：`docker compose build` → 启动 api/worker → 等待健康 → `scripts/smoke_test.sh` → 校验前端静态资源；`main` 分支通过后把镜像推送到 GHCR
- 镜像：`ghcr.io/qinggua123/paperhub-os:latest` 与 `ghcr.io/qinggua123/paperhub-os:sha-<完整提交>`（已公开，服务器当前运行的就是 GHCR 镜像）
- 服务器部署（拉取 GitHub Actions 构建的镜像）：

```bash
cd paperhub-os
cp .env.example .env        # 首次配置
docker compose pull
docker compose up -d --no-build
bash scripts/smoke_test.sh http://127.0.0.1:18475
```

> 说明：GitHub Pages 只能托管静态文件，无法运行 FastAPI + SQLite + 下载 Worker，因此运行环境仍在服务器上；GitHub 负责源码、CI 测试验证与容器镜像构建发布（GHCR）。本仓库的 compose 默认只绑定 `127.0.0.1:18475`，通过 SSH 隧道访问。


## 公网访问

当前服务器实例的公网访问地址为 `http://43.166.134.9:18475/`（云安全组放行 TCP 18475，服务器 `.env` 设置 `APP_BIND=0.0.0.0`）。仓库默认仍为 `127.0.0.1:18475`，需要公网访问时在部署机的 `.env` 中设置：

```dotenv
APP_BIND=0.0.0.0
APP_PORT=18475
```

注意：V1 无登录鉴权，务必在云安全组限制来源 IP；面向多人公网使用前应增加反向代理、Basic Auth 与 HTTPS。
