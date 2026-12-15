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

需要 Node 20 以上。生产构建后由后端直接托管；当前部署在 API 前增加了 Caddy HTTPS + Basic Auth 反向代理，浏览器访问 `https://43.166.134.9:18475/`（自签证书需确认一次安全提示，账号密码见服务器 `AUTH-CREDENTIALS.txt`）。本地直连 API 仍为 `127.0.0.1:18476`：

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
  1. `backend-tests`：Python 3.12 安装依赖并运行 76 项 pytest
  2. `frontend-build`：Node 24 执行 `npm ci && npm run build`
  3. `integration-and-publish`：`docker compose build` → 启动 api/worker → 等待健康 → `scripts/smoke_test.sh` → 校验前端静态资源；`main` 分支通过后把镜像推送到 GHCR
- 镜像：`ghcr.io/qinggua123/paperhub-os:latest` 与 `ghcr.io/qinggua123/paperhub-os:sha-<完整提交>`（已公开，服务器当前运行的就是 GHCR 镜像）
- 服务器部署（拉取 GitHub Actions 构建的镜像）：

```bash
cd paperhub-os
cp .env.example .env        # 首次配置
docker compose pull
docker compose up -d --no-build
bash scripts/smoke_test.sh http://127.0.0.1:18476
```

> 说明：GitHub Pages 只能托管静态文件，无法运行 FastAPI + SQLite + 下载 Worker，因此运行环境仍在服务器上；GitHub 负责源码、CI 测试验证与容器镜像构建发布（GHCR）。当前生产形态：Caddy 在 `0.0.0.0:18475` 提供 HTTPS + Basic Auth，API 仅绑定 `127.0.0.1:18476`。


## 公网访问（HTTPS + Basic Auth）

当前服务器实例地址：**https://43.166.134.9:18475/**

- 前面由 Caddy 反向代理提供 HTTPS（自签证书，首次打开浏览器需点击“继续访问”）+ HTTP Basic Auth
- API 只绑定 `127.0.0.1:18476`，不直接对外
- 账号密码由 `bash scripts/setup-auth.sh [用户名] [密码]` 生成并写入 `.env`（bcrypt 哈希）和服务器本地 `AUTH-CREDENTIALS.txt`（600 权限，不入库）
- 证书位于 `proxy/certs/`（不入库）；重新生成证书可删除该目录后重跑 `setup-auth.sh`
- 云安全组仅需放行 TCP 18475；建议来源限制为使用者的公网 IP/32
- 若需要浏览器完全信任的 HTTPS，需要绑定域名并在安全组放行 80/443，再把 `proxy/Caddyfile` 换成 Caddy 自动 HTTPS 配置

首次部署：

```bash
cp .env.example .env
bash scripts/setup-auth.sh paperhub '你的强密码'
docker compose up -d --build
```

验证：

```bash
curl -k https://127.0.0.1:18475/health                 # 无认证 -> 401
curl -k -u paperhub:'你的强密码' https://127.0.0.1:18475/health  # -> 200
bash scripts/smoke_test.sh http://127.0.0.1:18476      # 内部 API 冒烟 5/5
```

## 数据源配置

在 `.env` 中设置后执行 `docker compose up -d`，再查看 `/api/v1/sources`：

| 变量 | 说明 |
| --- | --- |
| `ENABLE_ARXIV=true` | arXiv 检索（无需 key） |
| `ENABLE_CROSSREF=true` | Crossref 检索与 DOI 解析（无需 key） |
| `CONTACT_EMAIL=you@example.com` | 真实联系邮箱；同时启用 Unpaywall 开放版本识别并进入 Crossref polite pool |
| `ENABLE_UNPAYWALL=true` | 是否启用 Unpaywall；未配置 `CONTACT_EMAIL` 时仍显示 disabled |
| `OPENALEX_API_KEY=` | OpenAlex 免费 API key；与 `ENABLE_OPENALEX=true` 一起配置后启用检索（已实现适配器） |
| `SEMANTIC_SCHOLAR_API_KEY=` | 预留，当前适配器未实现 |
| `ENABLE_PAPERDL=true` | Paperdl 槽位开关；未安装 paperdl 时如实显示 disabled |
| `ENABLE_AI=false` | 暂不启用 AI 功能 |

状态含义：`ready` 已接通；`disabled` 未启用/缺少配置；`not_implemented` 槽位预留未接线。这些状态由后端如实返回，不是假装接通。

## 自动采集（定时检索 + 自动下载）

服务器已启用 `paperhub-autocollect.timer`（每 6 小时）调用 `scripts/auto_collect.py`：

1. 按 `AUTO_COLLECT_QUERIES` 关键词调用检索 API（默认只查 arXiv 最近 `AUTO_COLLECT_DAYS=30` 天，`submittedDate` 窗口）
2. 过滤有开放 PDF 的论文并跳过 `.state/auto-collect.json` 中已尝试过的论文
3. 调用 `POST /api/v1/downloads/batch` 建下载任务，Worker 随后自动下载 PDF

关键 `.env` 配置：

```dotenv
AUTO_COLLECT_ENABLED=true
AUTO_COLLECT_QUERIES=transformer,retrieval augmented generation
AUTO_COLLECT_LIMIT_PER_QUERY=3
AUTO_COLLECT_MAX_PER_RUN=5
AUTO_COLLECT_SOURCE=arxiv
AUTO_COLLECT_DAYS=30
```

手动触发/查看：

```bash
python3 scripts/auto_collect.py --dry-run        # 只列候选，不建任务
systemctl start paperhub-autocollect.service     # 立即执行一次
journalctl -u paperhub-autocollect.service -n 50 --no-pager
systemctl list-timers paperhub-autocollect.timer --no-pager
```

安装/重装定时器：`bash scripts/install-autocollect-timer.sh`（需 root/systemd）。修改周期可编辑 `/etc/systemd/system/paperhub-autocollect.timer` 后 `systemctl daemon-reload && systemctl restart paperhub-autocollect.timer`。


## 404 与失败任务处理

- 下载遇到 HTTP 404（例如 arXiv 撤稿/撤回导致 PDF 不存在）时视为永久失败，不重试。
- 失败任务可在任务页点击「忽略」，或调用 `POST /api/v1/tasks/{id}/ignore`，状态变为 `ignored`；非 `failed` 任务返回 409。


## OpenAlex 适配器（已接入）

配置 `ENABLE_OPENALEX=true` 与 `OPENALEX_API_KEY=...` 后：

- `/api/v1/sources`：openalex → `ready`，detail 为 `OpenAlex API with API key`
- `/api/v1/search` 会并行检索 arXiv、Crossref、OpenAlex，并在 `sources` 报告中列出各源数量
- `/api/v1/resolve?doi=...` 会同时查询 Crossref / OpenAlex / Unpaywall 并合并来源
- 结果字段映射：标题、作者、年份、DOI、摘要（由 `abstract_inverted_index` 重建）、开放获取状态、`best_oa_location` PDF、arXiv id（从 `ids.arxiv` 或 `10.48550/arxiv.*` 识别）
- 需要 OpenAlex 免费 API key；未配置 key 或 `ENABLE_OPENALEX=false` 时保持 disabled，不发起匿名请求
