# PaperHub OS 部署验证记录

> 2026-12-14 更新：对外端口已从 8000 改为 **18475**（容器内仍为 8000），`docker-compose.yml`、`.env.example`、CI 与冒烟脚本已同步；旧的 8000 端口已关闭。对应提交 `8f7af1b`，CI run `49267528216` success，GHCR 最新镜像 digest `sha256:add197817b49…`，服务器已拉取并以 `127.0.0.1:18475` 运行，smoke 5/5 通过。
>
> 2026-12-14 再次更新：新增 `APP_BIND` 配置（默认仍为 `127.0.0.1`）；服务器 `.env` 设为 `APP_BIND=0.0.0.0`，云安全组已放行 TCP 18475，现可通过公网地址 `http://43.166.134.9:18475/` 访问。V1 无鉴权，安全组来源已由用户配置限制。对应提交 `0fe0726`，CI run `49436728830` success，服务器已拉取最新 GHCR 镜像（`sha256:e54aa5ea866b4ea598ab0337d43b634a30e954d4a1cb935bafc051706869d971`）并完成公网 smoke 5/5。

- 验证日期：2026-12-14
- 部署包：`/home/ubuntu/data_sp/paperhub-os-deploy.tar.gz`
- SHA-256：`48419c18a67aa971a83698be2beee878a2af005d28dcc899609dd9d350a27226`
- 解压目录：`/root/zhou_sp/fuwei_sp1/paperhub-os`
- 环境：Linux x86_64，Docker 29.1.3，Docker Compose 2.40.3，内存 3.65 GB

## 1. 部署过程中的修复

| 问题 | 现象 | 修复 |
| --- | --- | --- |
| 归档文件权限 + 非 root 运行 | API 启动即崩溃：`PermissionError: [Errno 13] Permission denied: '/app/backend/app/__init__.py'` | `Dockerfile` 的 `COPY backend/app` 与 `COPY --from=frontend /build/dist` 增加 `--chown=10001:10001`；重建后 API 健康 |
| 无鉴权服务的暴露面 | 默认 compose 绑定 `0.0.0.0:8000`，V1 无登录鉴权 | `docker-compose.yml` 端口改为 `127.0.0.1:${APP_PORT:-18475}:8000`，仅本机/SSH 隧道访问 |

其余按 `DEPLOY.md` 执行：`.env` 从 `.env.example` 复制，`APP_PORT=18475`，`CONTACT_EMAIL` 留空（Unpaywall 按设计保持禁用）。

## 2. 服务状态

| 组件 | 状态 | 端口 |
| --- | --- | --- |
| `paperhub-os-api-1` | Up，**healthy** | `127.0.0.1:18475 -> 8000` |
| `paperhub-os-worker-1` | Up（running） | 无 HTTP |
| 数据卷 `paperhub-data` | 已挂载，重启后数据保留 | — |

- `/health`：200，`{"status":"ok","app":"PaperHub","env":"production","version":"0.1.0"}`，本机约 2.6 ms。
- `bash scripts/smoke_test.sh http://127.0.0.1:18475`：**5/5 PASS**（health、frontend、sources、search、papers）。

## 3. 功能验证

| 项目 | 结果 |
| --- | --- |
| 数据源 | arxiv、crossref 为 `ready`；unpaywall（未配邮箱）、paperdl（未安装）、openalex、semantic_scholar 按设计为 `disabled` / `not_implemented` |
| 真实检索 | `q=attention+transformer` 返回 20 条；arxiv 5 条、crossref 5 条，两源均 `ok: true` |
| DOI 解析 | `10.1038/nature12373` → 200，标题 `Nanometre-scale thermometry in a living cell` |
| 单篇下载 | `POST /api/v1/downloads {"arxiv_id":"1706.03762"}` → 202；worker 处理为 `done`；`/api/v1/files/1` 返回 2,215,244 字节、`application/pdf`、`%PDF-1.5` |
| 批量下载 | `POST /api/v1/downloads/batch` → 202，total 21 / created 20 / skipped 1；随后 19 个 `done`，1 个因上游 arXiv 404 进入重试（`retrying`，非本服务故障） |
| 导出 | BibTeX 200（约 13.9 KB）；CSV 200（约 1.6 KB） |
| 前端页面 | 首页标题 `PaperHub OS 论文资料收集`；四个视图（检索 / 论文库 / 下载任务 / 数据源）正常加载 |
| 浏览器自动化 | Chromium headless：检索 20 行、论文库 20 行、数据源状态正常；无控制台错误、失败请求、外部请求或 4xx/5xx |
| 页面下载流程 | 从检索结果点「下载」→ 生成任务 → 任务页状态变为「已完成」 |
| 数据持久化 | `docker compose restart` 后论文库、任务、已下载 PDF 仍在，文件仍可下载 |
| 后端测试 | 镜像内 `pytest -q`：**76 passed**，1 个 Starlette/httpx 弃用警告 |

## 4. 资源占用

| 容器 | 空闲 CPU | 内存 / 限制 | 占比 |
| --- | --- | --- | --- |
| api | 约 0.15% | 72–82 MiB / 512 MiB | 14–16% |
| worker | 约 0.2% | 50–103 MiB / 1024 MiB | 5–10% |

- 限额已生效：api `mem=512MiB, cpus=0.5`；worker `mem=1024MiB, cpus=1.0`。
- 镜像 `paperhub-os:latest` 约 298 MB；数据卷在 20 篇批量下载后约 89 MB。
- 服务器整体：内存 1.45 GB / 3.65 GB 已用（可用约 2.2 GB），负载约 0.8–1.6，磁盘 13 GB / 59 GB（23%）。

## 5. 访问方式

默认只绑定回环地址。在本地电脑建 SSH 隧道：

```bash
ssh -N -L 127.0.0.1:18475:127.0.0.1:18475 <用户名>@<服务器IP>
```

然后打开 `http://127.0.0.1:18475/`。

如需公网访问，把 `docker-compose.yml` 的端口行改为 `"${APP_PORT:-18475}:8000"` 并放行安全组；注意 V1 没有登录鉴权，公网暴露等于任何人可用。

## 6. 常用运维命令

```bash
cd /root/zhou_sp/fuwei_sp1/paperhub-os
docker compose ps
docker compose logs -f api worker
docker compose restart
docker compose down          # 数据在命名卷中，不会被删除
bash scripts/smoke_test.sh http://127.0.0.1:18475
```

## 7. 备注

- `CONTACT_EMAIL` 未填写，Unpaywall 保持禁用；填写真实邮箱后可启用（需重建/重启容器）。
- worker 没有业务日志输出，属当前实现状态；任务状态可通过 `/api/v1/tasks/{id}` 查询。
- 归档原文件未修改；本次修复仅作用于解压后的 `paperhub-os/`（Dockerfile 与 docker-compose.yml）。

## 8. GitHub 仓库、Actions 与 GHCR 部署验证

- 仓库：<https://github.com/qinggua123/paperhub-os>
- 提交：`beb97cc`（首次推送）；工作流：`.github/workflows/ci.yml`
- 工作流运行：<https://github.com/qinggua123/paperhub-os/actions/runs/49266143549> — **success**

### GitHub Actions 结果

| Job | 结果 | 内容 |
| --- | --- | --- |
| `backend-tests` | success | Python 3.12 安装依赖，`pytest -q` 76 项通过 |
| `frontend-build` | success | Node 24 `npm ci` + `npm run build` |
| `integration-and-publish` | success | Compose 构建镜像 → 启动 api/worker → API 健康 → smoke 5/5 → 校验前端 JS 资源 → 推送 GHCR |

说明：首次运行中 `Publish image to GHCR` 在创建新包时返回 `denied`（镜像层已上传、manifest 被拒）；在包已创建并关联仓库后重跑失败任务，发布成功。这是 GHCR 首次建包的传播行为，不是代码构建失败。

发布产物：

```text
ghcr.io/qinggua123/paperhub-os:latest
ghcr.io/qinggua123/paperhub-os:sha-beb97cca6ff6ff6542e210a3fb27d0ca4d5a3d80
```

包可见性为 public，匿名 pull 可用。

### 服务器从 GHCR 拉取并运行

```bash
cd /root/zhou_sp/fuwei_sp1/paperhub-os
docker compose pull
docker compose up -d --no-build
```

- `paperhub-os-api-1`、`paperhub-os-worker-1` 均已切换为 `ghcr.io/qinggua123/paperhub-os:latest`
- 两个容器镜像 ID 一致：`sha256:08d1c1c3d8f7301ba2cfe4925b43b0ee9afe3d0224f6ca2f7847fec77bb7c951`
- RepoDigest：`ghcr.io/qinggua123/paperhub-os@sha256:08d1c1c3d8f7301ba2cfe4925b43b0ee9afe3d0224f6ca2f7847fec77bb7c951`
- 拉取重部署后：
  - `smoke_test.sh` 5/5 PASS
  - 论文库 22 篇、任务 1 为 `done`、`/api/v1/files/1` 200（2,215,244 字节 PDF），数据卷保持
  - api 内存约 68.6 MiB / 512 MiB（13.4%），worker 约 51.5 MiB / 1024 MiB（5.0%）

### 关于 GitHub Pages

本项目是 FastAPI + SQLite + 常驻 Worker 的有状态服务，GitHub Pages 只能托管静态文件，无法运行后端与下载任务，因此没有使用 Pages。GitHub 侧承担源码托管、CI 测试验证（后端单测、前端构建、Compose 集成冒烟）以及 GHCR 镜像构建发布；实际运行实例由服务器拉取该镜像。

## 9. 公网 IP 访问验证（2026-12-14）

- 配置方式：compose 端口改为 `${APP_BIND:-127.0.0.1}:${APP_PORT:-18475}:8000`；服务器 `.env` 设置 `APP_BIND=0.0.0.0`、`APP_PORT=18475`，仓库默认仍保持回环绑定。
- 云安全组：用户已在腾讯云安全组放行入站 TCP 18475。
- 监听：`0.0.0.0:18475 -> 8000`；原 8000 端口关闭。
- 服务器本机与公网地址验证：
  - `GET http://43.166.134.9:18475/health` → 200 `{"status":"ok",...}`
  - `GET http://43.166.134.9:18475/` → 200，标题 `PaperHub OS 论文资料收集`
  - `bash scripts/smoke_test.sh http://43.166.134.9:18475` → **5/5 PASS**
- 外部节点验证（check-host.net，3 个节点）：日本东京、哈萨克斯坦卡拉干达、塞尔维亚贝尔格莱德均返回 **HTTP 200 OK**，确认真实公网可达。
- 安全提示：V1 没有登录鉴权，公网暴露时务必在安全组限制来源 IP；如需对公网开放多人使用，建议加 Nginx/Caddy 反向代理 + Basic Auth + HTTPS。

## 10. HTTPS + Basic Auth、数据源与自动采集（2026-12-15）

> 对应提交 `5298d66`，CI run `49438430511` **success**（含后端测试、前端构建、内部 smoke、HTTPS 401/200 校验、前端代理资源校验与 GHCR 推送）；服务器已拉取最新镜像并重启，三项服务正常。

### 10.1 HTTPS 反向代理与访问认证

- 入口：`https://43.166.134.9:18475/`（Caddy 2.11.4，HTTPS + HTTP Basic Auth）
- 后端 API：仅绑定 `127.0.0.1:18476`，不再直接对外
- 证书：自签 RSA 2048，SAN = `IP:43.166.134.9, IP:127.0.0.1, DNS:localhost`，位于 `proxy/certs/`（不入库）
- 凭据：用户名 `paperhub`，bcrypt 哈希写入 `.env`；明文凭据仅保存在服务器 `AUTH-CREDENTIALS.txt`（chmod 600，不入库）
- 验证结果：
  - 无认证 `https://127.0.0.1:18475/health` → **401**
  - 错误密码 → **401**
  - 正确认证 → **200** `{"status":"ok",...}`
  - 无认证 `/api/v1/sources` → **401**
  - 明文 HTTP 访问 18475 → **400**（TLS 端口拒绝 HTTP）
  - 公网 IP `https://43.166.134.9:18475/`（`curl -k -u ...`）→ **200**
  - 内部 API `http://127.0.0.1:18476/health` → 200，smoke **5/5 PASS**
- 浏览器首次访问因自签证书需确认一次安全例外；如需受信任证书需域名 + 放行 80/443 并使用 ACME。
- 云安全组只需放行 TCP 18475；建议限制来源 IP/32。

### 10.2 数据源状态设置

通过 `.env` 配置并 `docker compose up -d` 重启，`GET /api/v1/sources` 查看。当前实测状态：

| 数据源 | 状态 | 说明 |
| --- | --- | --- |
| arxiv | ready | 无需 key |
| crossref | ready | 已配置 `CONTACT_EMAIL`，进入 polite pool |
| unpaywall | ready | 已配置真实 `CONTACT_EMAIL`，开放版本识别已启用 |
| paperdl | disabled | 未安装，槽位预留 |
| openalex | disabled | `ENABLE_OPENALEX=false` 且适配器待实现 |
| semantic_scholar | not_implemented | 未配置 key 且适配器待实现 |

配置真实 `CONTACT_EMAIL` 后可启用 Unpaywall 并进入 Crossref polite pool；`ENABLE_*`/`OPENALEX_API_KEY`/`SEMANTIC_SCHOLAR_API_KEY` 均在 `.env` 中设置。

### 10.3 自动采集与下载

- 脚本：`scripts/auto_collect.py`（标准库实现，无额外依赖）
- 调度：`paperhub-autocollect.timer`（systemd，已 **enabled**，每 6 小时执行一次）
- 配置：`AUTO_COLLECT_ENABLED=true`、`AUTO_COLLECT_QUERIES=transformer,retrieval augmented generation`、`AUTO_COLLECT_LIMIT_PER_QUERY=3`、`AUTO_COLLECT_MAX_PER_RUN=5`、`AUTO_COLLECT_SOURCE=arxiv`、`AUTO_COLLECT_DAYS=30`
- 逻辑：按关键词 + arXiv `submittedDate` 最近 30 天窗口检索 → 过滤有开放 PDF 的论文 → 跳过 `.state/auto-collect.json` 已尝试论文 → 调 `POST /api/v1/downloads/batch` 建任务 → Worker 自动下载
- 实测：
  - 手动 dry-run 正常列出候选（不做任何写入）
  - 手动真实运行创建任务 #22、#23；随后 systemd 触发创建任务 #24–#28
  - 任务 #22–#28 全部 `done`，PDF 文件数由 22 增至 **27**，数据卷约 112 MB
  - `systemctl list-timers paperhub-autocollect.timer` 显示下次运行约 6 小时后
- 日志：`journalctl -u paperhub-autocollect.service -n 50 --no-pager`
- 手动触发：`systemctl start paperhub-autocollect.service`

### 10.4 容器资源

| 容器 | CPU 空闲 | 内存 / 限制 | 占比 |
| --- | --- | --- | --- |
| api | ~0.2% | ~70 MiB / 512 MiB | 13.7% |
| worker | ~0% | ~84 MiB / 1024 MiB | 8.2% |
| caddy | 0% | ~11.6 MiB / 128 MiB | 9.0% |

## 11. 404 永久失败与任务忽略（2026-12-15）

- 代码修复：
  - `backend/app/services/download.py` 新增 `NotFoundError`（`permanent = True`）：HTTP 404 不再重试，直接标记 `failed`
  - `POST /api/v1/tasks/{task_id}/ignore`：仅允许把 `failed` 任务标记为 `ignored`（幂等；非 failed 返回 409；不存在返回 404）
  - 前端任务页新增「忽略」按钮并显示 `已忽略（ignored）`
- 测试：镜像内 `pytest -q` → **76 passed**
- 部署：CI run `49443569939`（commit `d325769`）success，服务器已拉取最新 GHCR 镜像
- 线上验证（任务 #15，论文 `2411.12502` 撤回导致 v4 PDF 404）：
  - 调用 `POST /api/v1/tasks/15/ignore` → 200，状态变为 `ignored`
  - 再次为该论文建任务 #29：首次下载即 `failed`，`retry_count=0`，错误 `NotFoundError: HTTP 404 fetching https://arxiv.org/pdf/2411.12502v4`（不再重试 3 次）
  - 随后将任务 #29 也标记为 `ignored`
  - 当前任务统计：`done=27`，`ignored=2`


## 12. 数据源 P0 配置（2026-12-15）

- 服务器 `.env` 已配置真实 `CONTACT_EMAIL` 并保持 `ENABLE_UNPAYWALL=true`（邮箱值只存服务器 `.env`，未写入仓库）
- 重启后 `/api/v1/sources`：
  - `crossref` → `ready`，`Crossref API, polite pool via CONTACT_EMAIL`
  - `unpaywall` → `ready`，`Unpaywall API via CONTACT_EMAIL`
- DOI 解析验证 `10.1038/nature12373`：HTTP 200，返回 `sources: ["crossref","unpaywall"]`、`is_open_access: true`
- 内部 smoke 5/5 通过；HTTPS 无认证 401、认证 200


## 13. OpenAlex 适配器接入与验证（2026-12-15）

> 对应提交 `b6b3919`，CI run `49454571303` **success**（后端 76 项测试、前端构建、Compose 集成冒烟、HTTPS 认证校验、GHCR 推送）；服务器已拉取最新镜像并重启。

- 新增 `backend/app/adapters/openalex.py`：搜索、DOI 解析、摘要重建、arXiv id/PDF 提取、API key 状态检查
- 注册到 `SourceRegistry`，`SearchService.search()` 并行查询 arxiv / crossref / openalex；`resolve` 合并 crossref / openalex / unpaywall
- 新增录制 fixture 与适配器/API 测试；镜像内 `pytest -q` → **76 passed**
- 线上配置：`ENABLE_OPENALEX=true` + `OPENALEX_API_KEY`（只存服务器 `.env`）
- 部署后验证：
  - `/api/v1/sources`: openalex `enabled=true, status=ready, detail=OpenAlex API with API key; polite pool via CONTACT_EMAIL`
  - `/api/v1/search?q=transformer&limit=5`: `sources` 包含 arxiv / crossref / openalex，openalex `ok=true, count=5`
  - `/api/v1/search?q=attention+transformer&source=openalex&limit=3`: 3 条 OpenAlex 结果，正确解析标题、DOI、arXiv id、PDF 地址与摘要（1265/849/1840 字符）
  - 混合检索 `limit=20`：`result source appearances` 含 arxiv 与 openalex（如 Dilated Neighborhood Attention Transformer 合并 sources=['arxiv','openalex']）
  - `/api/v1/resolve?doi=10.1038/nature12373`: 200，`sources=['crossref','openalex','unpaywall']`, `is_open_access=true`
  - 内部 smoke 5/5、HTTPS 认证 401/200 正常
