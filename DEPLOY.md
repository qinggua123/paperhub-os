# PaperHub OS 部署说明（2核4G 云服务器）

把部署包上传到服务器，解压、配 `.env`、一条命令构建启动，然后按第 5 节清单逐项打勾验证。

> 2026-12-15 更新：当前生产形态为 **Caddy HTTPS + HTTP Basic Auth 反向代理（公网 18475）→ FastAPI（仅本机 18476）**。首次部署先执行 `bash scripts/setup-auth.sh [用户名] [密码]` 生成自签证书与 bcrypt 口令哈希，再 `docker compose up -d --build`。Nginx/Caddy 配置见 `proxy/Caddyfile`，自动采集见 `scripts/auto_collect.py` 与 `deploy/systemd/`。实测记录见 `DEPLOY-VERIFICATION.md`。

## 1. 服务器准备

需要 Docker Engine 与 Compose V2 插件。先查有没有：

```bash
docker --version
docker compose version
```

都没有就装。Debian/Ubuntu 可用官方源安装（命令以 Docker 官方文档为准）：

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER   # 重新登录后生效，之后 docker 命令不用 sudo
```

云服务器还要在安全组/防火墙放行要用的端口（默认 18475，或你在 `.env` 里改的 `APP_PORT`）。只想自己用、不想公网暴露时，把端口只绑本机再走 SSH 隧道，见第 6 节。

## 2. 上传与解压

在本机把部署包传上去（把地址换成你的服务器）：

```bash
scp paperhub-os-deploy.tar.gz <user>@<server>:~/
```

服务器上核对校验和、解压：

```bash
sha256sum paperhub-os-deploy.tar.gz   # 与交付时报告的 sha256 一致才继续
tar xzf paperhub-os-deploy.tar.gz
cd paperhub-os
ls   # 应看到 Dockerfile、docker-compose.yml、.env.example、DEPLOY.md、backend/、frontend/
```

## 3. 配置 .env

```bash
cp .env.example .env
```

按需改这几项，其余保持默认：

| 配置 | 说明 |
|---|---|
| `APP_PORT` | 对外端口，默认 18475，被占用就换一个 |
| `CONTACT_EMAIL` | 你的真实联系邮箱。填了 Unpaywall 才启用（开放版本识别）；不填它保持禁用，不影响 arXiv/Crossref。不要填假邮箱 |
| `OPENALEX_API_KEY` | 暂不填。OpenAlex 匿名搜索已被官方暂停，注册免费 key 后填这里，后续工单接通 |
| `SEMANTIC_SCHOLAR_API_KEY` | 暂不填，V1 未接 |

不要改 `DATABASE_URL`、`PDF_DIR`、`FRONTEND_DIST`：容器内路径由 docker-compose.yml 写死，数据落在命名卷 `paperhub-data` 里，改了也无效。真实 `.env` 只留在服务器上，不要回传、不要进任何包。

## 4. 构建与启动

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f api worker   # Ctrl+C 退出看日志，不停服务
```

首次构建要拉基础镜像、装依赖、构建前端，2核4G 上几分钟属正常。`docker compose ps` 里 api 应为 `healthy`，worker 应为 `running`（worker 等 api 健康后才启动）。

## 5. 验证清单（逐项打勾）

把下面命令里的 18475 换成你的 `APP_PORT`。也可以先跑冒烟脚本覆盖前四项：

```bash
bash scripts/smoke_test.sh http://127.0.0.1:18476
```

- [ ] 健康检查：`curl http://127.0.0.1:18476/health` 返回 `{"status":"ok",...}`；公网入口 `curl -k -u 用户名:密码 https://<服务器IP>:18475/health`
- [ ] 打开页面：浏览器访问 `https://<服务器IP>:18475/`（自签证书确认例外），输入 Basic Auth 账号密码后看到 PaperHub OS 四个视图
- [ ] 数据源状态：`curl http://127.0.0.1:18476/api/v1/sources`。预期：arxiv、crossref 为 ready；unpaywall 未填邮箱时 disabled；paperdl disabled（槽位预留，见第 9 节）；openalex disabled（待 key）。这些 disabled 是设计状态，不是故障
- [ ] 检索一篇：页面检索页搜 `attention transformer`，或 `curl 'http://127.0.0.1:18476/api/v1/search?q=attention+transformer&limit=5'`，返回真实论文列表
- [ ] 建下载任务：页面上对一篇有开放 PDF 的论文点下载，或 `curl -X POST http://127.0.0.1:18476/api/v1/downloads -H 'Content-Type: application/json' -d '{"arxiv_id":"1706.03762"}'`，返回 202 与任务 id
- [ ] Worker 处理：`docker compose logs worker` 能看到任务处理记录；`curl http://127.0.0.1:18476/api/v1/tasks/<任务id>` 状态最终变 `done` 并带 `file_id`
- [ ] 取文件：页面下载任务视图点下载 PDF，或 `curl -o paper.pdf http://127.0.0.1:18476/api/v1/files/<file_id>`，文件能打开
- [ ] 导出：论文库视图导出 BibTeX 与 CSV，或 `curl 'http://127.0.0.1:18476/api/v1/export?format=bibtex'`
- [ ] 数据持久化：`docker compose restart` 后刷新页面，论文库与任务还在
- [ ] 资源占用：`docker stats --no-stream`，api 与 worker 内存应在限额内（512MB / 1024MB），整机持续低于 3.5GB

全部打勾后把结果发回来，部署实测就此补记。哪项不过，附上该命令的完整输出和 `docker compose logs --tail=100`。

## 6. 常见问题

- **端口被占用**：`docker compose up` 报 bind 失败。改 `.env` 的 `APP_PORT` 换一个端口，再 `docker compose up -d`；云安全组同步放行新端口。
- **页面打不开但 health 正常**：先查安全组是否放行端口；再 `curl http://127.0.0.1:<端口>/` 在服务器本机试，本机通、外网不通就是安全组或防火墙。
- **访问方式**：公网入口由 Caddy 提供 HTTPS + Basic Auth（`${APP_BIND:-127.0.0.1}:${APP_PORT:-18475}:18475`）；API 仅绑定 `127.0.0.1:${API_PORT:-18476}:8000`。公网访问时在 `.env` 设置 `APP_BIND=0.0.0.0`，云安全组放行 TCP 18475，并建议限制来源 IP；不再直接暴露 API 端口。
- **权限错误**：容器以非 root 用户（uid 10001）运行，数据卷首次创建时自动带正确属主。若手动改过卷内容属主导致写不进，`docker compose down` 后用 `docker run --rm -v paperhub-data:/data alpine chown -R 10001:10001 /data` 修正再启动。
- **arXiv 检索偶发失败**：arXiv API 对共享出口 IP 有限流（429），单源失败会降级并在响应里说明，稍后再试。服务器是独立 IP，一般比开发机稳定。
- **任务一直 pending**：查 `docker compose ps` worker 是否 running、`docker compose logs worker` 有无报错。无开放地址的论文任务会变 failed 并写明原因，那是预期行为。

## 6.1 GitHub Actions 与 GHCR（替代本机构建）

仓库：<https://github.com/qinggua123/paperhub-os>；工作流 `.github/workflows/ci.yml` 会运行后端测试、前端构建、Docker Compose 集成冒烟，并在 `main` 通过后把镜像推送到：

```text
ghcr.io/qinggua123/paperhub-os:latest
ghcr.io/qinggua123/paperhub-os:sha-<commit>
```

服务器拉取镜像部署（无需在本机编译）：

```bash
docker compose pull
docker compose up -d --no-build
bash scripts/smoke_test.sh http://127.0.0.1:18476
```

注意：GitHub Pages 无法运行本项目的 API/Worker/SQLite，故不使用 Pages。

## 6.2 访问认证与 HTTPS（当前默认）

```bash
bash scripts/setup-auth.sh paperhub '你的强密码'
docker compose up -d
```

- 生成 `proxy/certs/{cert,key}.pem`（自签，SAN 含公网 IP 与 localhost）与 `.env` 中的 `BASIC_AUTH_USER/BASIC_AUTH_HASH`
- 账号密码保存在服务器 `AUTH-CREDENTIALS.txt`（600，不入库）
- 无认证访问 `https://<服务器IP>:18475/health` 返回 401；带 Basic Auth 返回 200
- 日志：`docker compose logs -f caddy`

## 6.3 数据源状态配置

在 `.env` 中设置并重启：`CONTACT_EMAIL`（真实邮箱，启用 Unpaywall 与 Crossref polite pool）、`ENABLE_ARXIV`、`ENABLE_CROSSREF`、`ENABLE_UNPAYWALL`、`ENABLE_OPENALEX`、`ENABLE_PAPERDL`、`OPENALEX_API_KEY`、`SEMANTIC_SCHOLAR_API_KEY`。查看状态：

```bash
curl http://127.0.0.1:18476/api/v1/sources
```

## 6.4 自动采集论文

```bash
python3 scripts/auto_collect.py --dry-run
systemctl start paperhub-autocollect.service
journalctl -u paperhub-autocollect.service -n 50 --no-pager
bash scripts/install-autocollect-timer.sh   # 安装/重装每 6 小时 timer
```

配置项：`AUTO_COLLECT_ENABLED`、`AUTO_COLLECT_QUERIES`、`AUTO_COLLECT_LIMIT_PER_QUERY`、`AUTO_COLLECT_MAX_PER_RUN`、`AUTO_COLLECT_SOURCE=arxiv`、`AUTO_COLLECT_DAYS=30`。已尝试的论文记录在 `.state/auto-collect.json`，不会重复建任务。

## 7. 更新与回滚

更新：上传新部署包，解压覆盖（保留服务器上的 `.env` 不要覆盖），然后：

```bash
docker compose up -d --build
```

数据在命名卷里，不受重建影响。回滚：保留旧部署包，解压旧包覆盖源码后同样 `docker compose up -d --build`。数据库结构由代码启动时自动补列，旧版本读新库一般无碍，但大版本回滚前先按第 8 节备份。

## 8. 备份与恢复数据卷

备份（论文库 + 已下载 PDF 都在卷里）：

```bash
docker run --rm -v paperhub-data:/data -v "$PWD":/backup alpine \
  tar czf /backup/paperhub-data-$(date +%F).tar.gz -C /data .
```

恢复到空卷：

```bash
docker compose down
docker volume rm paperhub-data
docker volume create paperhub-data
docker run --rm -v paperhub-data:/data -v "$PWD":/backup alpine \
  tar xzf /backup/<备份文件>.tar.gz -C /data
docker compose up -d
```

## 9. Paperdl 槽位（服务器上自行安装的位置）

现状：Paperdl 未安装、未进 requirements.txt，`/api/v1/sources` 里 paperdl 显示 disabled 是正确状态。下载引擎走官方开放渠道白名单（arXiv、OpenReview、ACL Anthology、bioRxiv、medRxiv、PMLR、PMC），功能完整。

槽位代码在 `backend/app/adapters/paperdl_slot.py`。它只探测包是否存在：装上 paperdl 后状态会变 `not_implemented`（已安装、客户端未接线），不会假装接通。正式接通是后续实测工单的事，届时把 paperdl 写进 requirements.txt、重构建镜像、在槽位后接真实客户端。

两个注意：

- 不要只往运行中的容器里 `pip install paperdl` 就当部署完成，容器重建即丢失；那只能做临时冒烟。
- paperdl 0.2.0 依赖 `pypdf<7.0`，与当前锁定的 pypdf 7.3.1 冲突。接通工单要先裁决降 pypdf 还是等 paperdl 更新，不要在服务器上强行降版。
- Paperdl 内置的 Sci-Hub 与百度文库通道永久禁用，接通时也只允许开放平台白名单。

## 10. 可选：HTTPS 与域名

已内置 Caddy HTTPS 反向代理 + Basic Auth（见第 6.1/6.2 节与 `proxy/Caddyfile`）。默认使用自签证书；如需浏览器完全信任的证书，请绑定域名、放行 80/443 并改用 Caddy 自动 HTTPS（ACME），同时保留 Basic Auth。
