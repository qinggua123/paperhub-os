# PaperHub OS — 论文资料收集平台 SPEC

版本：V1.0（核心引擎优先）
立项：2026-12-14，小七拍板开工。部署目标为云端 2 核 4GB 服务器；API key 预留配置接口；以开源项目为核心引擎。
原始 SPEC 由小七提供（PaperHub OS SPEC V1.0），本文件是落地版，含 Phase 0 核查修正。

## 一、目标

开放学术论文的检索、下载与文献管理平台。第一阶段不接大模型，优先复用开源项目完成论文检索、下载、批量处理和文献管理；第二阶段再接 PaperQA2 做 AI 科研助手，并预留企业 Agent OS 的 MCP 集成接口。

目标用户：高校学生、科研人员、工程师、AI 开发人员及企业研发部门。

## 二、Phase 0 核查结论（2026-12-14 主代理实测）

| 项目 | 核查结果 | 处置 |
|---|---|---|
| Paperdl（CharlesPikachu/paperdl） | 存在，Apache-2.0，PyPI 0.2.0（2026-05-31 异步大改），支持 arXiv、OpenReview、ACL Anthology、bioRxiv、medRxiv、PMLR、PMC OA；同时内置 Sci-Hub 与百度文库通道。2026-12-14 执行 WO-002 时该包未通过系统执行风险检查，不得在本机安装、解包或运行；且其依赖 pypdf<7.0 与已锁定 pypdf 7.3.1 冲突 | 小七拍板降级：下载引擎改走官方开放渠道，Paperdl 只留 Adapter 槽位与禁用状态报告，部署到云服务器并由小七安装后再补实测；Sci-Hub 与百度文库路径永久禁用 |
| Paperscraper（jannisborn/paperscraper） | 存在，MIT，PyPI 1.1.0，在维护；工作方式为本地全量 dump（bioRxiv 约 800MB、medRxiv 约 200MB）后本地搜索 | 与 2核4G 及 5GB 缓存预算冲突，V1 不接；留给批量采集与元分析阶段 |
| arxiv.py（lukasschwab/arxiv.py） | PyPI 包名 arxiv，4.1.1 版，Python ≥3.11，paperscraper 亦依赖它 | WO-001 使用，版本锁定 |
| arXiv API | 实测 200，免费无 key | P0 数据源 |
| Crossref API | 实测 200，免费无 key | P0 数据源（DOI 解析与元数据） |
| Unpaywall API | 免费无 key，但请求须带真实格式联系邮箱 | P0 数据源（开放版本识别）；邮箱走配置项，未配置时优雅降级 |
| OpenAlex API | 匿名搜索已被官方暂停，须免费注册 API key | 预留 key 接口与 Adapter 槽位；小七提供 key 后再接通 |
| Semantic Scholar API | key 可选，无 key 限流严 | 预留 key 接口，V1 不接 |
| PaperQA2 | V2 目标 | V1 不安装 |
| PyMuPDF | AGPL 或商业授权 | 不用；PDF 校验用 pypdf |

本机环境：Python 3.12、Node 24，无 Docker。容器配置在 WO-005 写，部署验证在目标云服务器上做。

## 三、V1 范围与工单队列

沿用 SPEC → 工单 → 验收纪律，一单一验，主代理独立复验后才算验收。

- WO-001 工程脚手架与检索引擎：配置与 API key 槽位、SQLite 数据模型、Adapter 接口、arXiv / Crossref / Unpaywall 三个 Adapter、去重、搜索与 DOI 解析 API、测试。
- WO-002 下载引擎：官方开放渠道下载 Adapter、Paperdl 槽位（未安装禁用）、下载队列与失败重试、PDF 校验、缓存上限与自动清理。
- WO-003 批量与导出：批量下载（单批上限 `BATCH_MAX_ITEMS`，默认 100；旧槽位 `MAX_BATCH_SIZE` 保留不生效）、BibTeX 与 CSV 导出、年份与来源筛选、任务管理 API。
- WO-004 前端：Vue 3 + Vite 极简搜索页、结果筛选与详情、中英文切换。
- WO-005 部署：Docker Compose、Nginx、2核4G 资源限额、部署与备份文档、冒烟测试脚本。

V1 不做：大模型与向量库、PaperQA2、Paperscraper、GitHub Actions（小七发话再议）、公网运营所需的 HTTPS 与鉴权（部署时按服务器情况另行立单）。

功能编号沿用原始 SPEC 的 F001–F015，V2 功能 F016–F025 不在本期范围。

## 四、架构

- 后端：Python 3.11+、FastAPI、HTTPX、SQLAlchemy、SQLite（WAL）。
- 前端：Vue 3 + Vite + Element Plus，静态构建后由 Nginx 托管。
- 任务队列：SQLite 持久化队列，单 Worker，下载并发 2。
- 文件存储：本地磁盘，缓存上限 5GB、有效期 24 小时、单篇 PDF 最大 50MB。
- 数据源统一走 Adapter 接口，上层业务不与第三方项目耦合：

```python
from abc import ABC, abstractmethod

class PaperSourceAdapter(ABC):
    @abstractmethod
    async def search(self, query: str, limit: int = 20): ...
    @abstractmethod
    async def resolve_doi(self, doi: str): ...
    @abstractmethod
    async def get_open_access_url(self, paper_id: str): ...
```

统一论文对象字段：id、doi、arxiv_id、title、authors（完整名单）、abstract、year、source、is_open_access、license、pdf_url、download_status，并保留原始来源与许可证信息。对象模型后期可映射到企业 Ontology 平台。

## 五、数据模型（六张核心表）

| 数据表 | 作用 | 核心字段 |
|---|---|---|
| papers | 论文对象 | id、doi、arxiv_id、title、abstract、year |
| authors | 作者对象 | id、name、orcid |
| paper_authors | 作者关系 | paper_id、author_id |
| paper_sources | 论文来源 | paper_id、source、url、license |
| download_tasks | 下载任务 | id、paper_id、status、retry_count |
| paper_files | 文件管理 | paper_id、path、sha256、size |

去重规则：DOI 优先，其次规范化标题（小写、去标点与多余空白）。

## 六、API

| 方法 | API | 功能 | 工单 |
|---|---|---|---|
| GET | /health | 健康检查 | WO-001 |
| GET | /api/v1/search | 关键词 / 标题搜索 | WO-001 |
| GET | /api/v1/resolve | DOI 解析 | WO-001 |
| GET | /api/v1/sources | 数据源状态 | WO-001 |
| GET | /api/v1/papers/{id} | 论文详情 | WO-003 |
| POST | /api/v1/downloads | 创建下载任务 | WO-002 |
| POST | /api/v1/downloads/batch | 批量下载 | WO-003 |
| GET | /api/v1/tasks/{id} | 查询任务状态 | WO-002 |
| GET | /api/v1/files/{id} | 获取授权文件 | WO-002 |
| POST | /api/v1/export | 导出元数据 | WO-003 |

## 七、配置与 API key 接口

全部走环境变量，`.env.example` 列全槽位，真实值只放部署机器的 `.env`，不进仓库：

```bash
APP_NAME=PaperHub
APP_ENV=production
DATABASE_URL=sqlite:////app/data/db/paperhub.db
CONTACT_EMAIL=
OPENALEX_API_KEY=
SEMANTIC_SCHOLAR_API_KEY=
DOWNLOAD_CONCURRENCY=2
MAX_BATCH_SIZE=20
MAX_PDF_SIZE_MB=50
MAX_CACHE_SIZE_MB=5120
CACHE_TTL_HOURS=24
ENABLE_AI=false
ENABLE_PAPERDL=true
ENABLE_ARXIV=true
ENABLE_CROSSREF=true
ENABLE_UNPAYWALL=true
ENABLE_OPENALEX=false
```

无 key 时对应数据源自动禁用或降级，`/api/v1/sources` 如实报告状态，不许假装接通。

## 八、资源预算（2核4G）

| 模块 | 内存限额 |
|---|---|
| 操作系统与 Docker | 768 MB |
| FastAPI 后端 | 512 MB |
| 下载 Worker | 1024 MB |
| Nginx 与前端 | 128 MB |
| 数据库及缓存 | 256 MB |
| 剩余安全空间 | 1408 MB |

以上为计划预算，非实测；WO-005 部署时以 `docker stats` 实测为准，整机持续低于 3.5GB 为验收线。

## 九、合规红线

- 只获取合法开放论文，不绕过付费墙；Paperdl 的 Sci-Hub 与百度文库通道禁用，代码中不得引入。
- 下载策略优先返回合法原始 PDF 地址；仅当来源条款允许服务器下载与临时缓存时才经服务器转发。
- 遵守各数据源 API 条款与限流；请求带联系邮箱（Crossref / Unpaywall 礼貌池）。
- SSRF 防护：拒绝内网与恶意下载地址（WO-002 验收项）。
- 所有论文数据来自真实数据源；所有测试结果来自实际执行，不许伪造。

## 十、验收标准（V1 总体）

| 测试项目 | 验收目标 |
|---|---|
| 数据源接入 | 至少 3 个真实数据源 |
| DOI 精确匹配 | 测试集正确率 ≥95% |
| 开放 PDF 下载 | 可访问测试集成功率 ≥90% |
| PDF 文件校验 | 无效文件全部拒绝 |
| 论文去重 | 测试集准确率 ≥98% |
| 关键词检索 | 正常网络下 P95 ≤8 秒 |
| 下载并发 | 2 个任务稳定运行 |
| 内存占用 | 整机持续低于 3.5GB |
| 数据持久化 | 容器重启后数据不丢失 |
| 缓存清理 | 到期文件自动删除 |
| 版权控制 | 不绕过付费墙 |
| 安全测试 | 拒绝内网及恶意下载地址 |

测试集至少 100 篇、跨学科跨来源，在 WO-003 前建成。
