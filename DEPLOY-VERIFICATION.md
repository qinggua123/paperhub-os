# PaperHub OS 部署验证记录

- 验证日期：2026-12-14
- 部署包：`/home/ubuntu/data_sp/paperhub-os-deploy.tar.gz`
- SHA-256：`48419c18a67aa971a83698be2beee878a2af005d28dcc899609dd9d350a27226`
- 解压目录：`/root/zhou_sp/fuwei_sp1/paperhub-os`
- 环境：Linux x86_64，Docker 29.1.3，Docker Compose 2.40.3，内存 3.65 GB

## 1. 部署过程中的修复

| 问题 | 现象 | 修复 |
| --- | --- | --- |
| 归档文件权限 + 非 root 运行 | API 启动即崩溃：`PermissionError: [Errno 13] Permission denied: '/app/backend/app/__init__.py'` | `Dockerfile` 的 `COPY backend/app` 与 `COPY --from=frontend /build/dist` 增加 `--chown=10001:10001`；重建后 API 健康 |
| 无鉴权服务的暴露面 | 默认 compose 绑定 `0.0.0.0:8000`，V1 无登录鉴权 | `docker-compose.yml` 端口改为 `127.0.0.1:${APP_PORT:-8000}:8000`，仅本机/SSH 隧道访问 |

其余按 `DEPLOY.md` 执行：`.env` 从 `.env.example` 复制，`APP_PORT=8000`，`CONTACT_EMAIL` 留空（Unpaywall 按设计保持禁用）。

## 2. 服务状态

| 组件 | 状态 | 端口 |
| --- | --- | --- |
| `paperhub-os-api-1` | Up，**healthy** | `127.0.0.1:8000 -> 8000` |
| `paperhub-os-worker-1` | Up（running） | 无 HTTP |
| 数据卷 `paperhub-data` | 已挂载，重启后数据保留 | — |

- `/health`：200，`{"status":"ok","app":"PaperHub","env":"production","version":"0.1.0"}`，本机约 2.6 ms。
- `bash scripts/smoke_test.sh http://127.0.0.1:8000`：**5/5 PASS**（health、frontend、sources、search、papers）。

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
| 后端测试 | 镜像内 `pytest -q`：**70 passed**，1 个 Starlette/httpx 弃用警告 |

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
ssh -N -L 127.0.0.1:8000:127.0.0.1:8000 <用户名>@<服务器IP>
```

然后打开 `http://127.0.0.1:8000/`。

如需公网访问，把 `docker-compose.yml` 的端口行改为 `"${APP_PORT:-8000}:8000"` 并放行安全组；注意 V1 没有登录鉴权，公网暴露等于任何人可用。

## 6. 常用运维命令

```bash
cd /root/zhou_sp/fuwei_sp1/paperhub-os
docker compose ps
docker compose logs -f api worker
docker compose restart
docker compose down          # 数据在命名卷中，不会被删除
bash scripts/smoke_test.sh http://127.0.0.1:8000
```

## 7. 备注

- `CONTACT_EMAIL` 未填写，Unpaywall 保持禁用；填写真实邮箱后可启用（需重建/重启容器）。
- worker 没有业务日志输出，属当前实现状态；任务状态可通过 `/api/v1/tasks/{id}` 查询。
- 归档原文件未修改；本次修复仅作用于解压后的 `paperhub-os/`（Dockerfile 与 docker-compose.yml）。
