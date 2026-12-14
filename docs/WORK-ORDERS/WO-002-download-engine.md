# WO-002 下载引擎（官方开放渠道、队列、PDF 校验、缓存清理）

状态：已完成并验收通过（2026-12-14，主代理独立复验）
立单：2026-12-14
依据：SPEC.md 第二、三、四、六、八、九节；WO-001 已验收（commit 95c6105，验收回填 4b968ed）

## 目标

把论文 PDF 真正下载下来并管好：以官方开放渠道为下载引擎（arXiv PDF 直链及 OpenReview、ACL Anthology、bioRxiv、medRxiv、PMLR、PMC 的开放地址），Paperdl 预留 Adapter 槽位但本期不安装；SQLite 持久化下载队列、失败重试、PDF 校验、缓存上限与自动清理、SSRF 防护。这一单结束时，给一篇开放论文建下载任务，能拿到校验通过的 PDF 文件，任务状态可查，文件可取。

## 范围

1. 开放渠道下载 Adapter 与 Paperdl 槽位：下载地址解析走官方开放渠道（paper 记录的 pdf_url、arXiv 直链、各开放平台的公开 PDF 地址、Unpaywall 若已配置）。Paperdl 只留 Adapter 槽位与状态报告：未安装时 `/api/v1/sources` 如实报告禁用，代码惰性导入、不得把 paperdl 写进 requirements.txt；白名单写死开放平台（arXiv、OpenReview、ACL Anthology、bioRxiv、medRxiv、PMLR、PMC），Sci-Hub 与百度文库不在白名单内，代码中不出现相关引用，测试断言白名单。pypdf 维持 7.3.1，不降版本。
2. 下载服务：给定 paper（库内 id 或 DOI / arXiv id），解析开放 PDF 地址（优先 paper 记录的 pdf_url，其次开放渠道直链规则，其次 Unpaywall 若已配置）；httpx 流式下载，单篇上限 `MAX_PDF_SIZE_MB`（默认 50），超限中止并标记失败；下载并发 `DOWNLOAD_CONCURRENCY`（默认 2）。
3. SSRF 防护：只允许 http/https；DNS 解析后校验目标 IP，拒绝回环、私有、链路本地与保留地址；重定向逐跳校验；测试覆盖内网地址拒绝。
4. PDF 校验：pypdf 能打开、页数大于 0 才算成功；无效文件删除并标记失败；记录 sha256 与 size 到 paper_files，文件存 `data/pdf/`（路径走配置）。
5. 任务队列：download_tasks 状态机 pending → running → done / failed，retry_count 与最大重试次数（默认 3，指数退避或固定间隔，二选一写明）；Worker 入口 `python -m app.workers.download_worker`，从 SQLite 队列取任务处理；进程重启后 pending 任务不丢失。
6. 缓存清理：超过 `CACHE_TTL_HOURS`（默认 24）的文件删除；总大小超过 `MAX_CACHE_SIZE_MB`（默认 5120）时按最旧优先淘汰；清理函数可被 Worker 周期调用，也可手动触发；测试用临时目录验证。
7. API：`POST /api/v1/downloads`（建任务）、`GET /api/v1/tasks/{id}`（查状态）、`GET /api/v1/files/{id}`（取文件，文件不存在或已清理返回 404 并说明）。
8. 测试：pytest 覆盖队列状态机、重试、PDF 校验拒绝无效文件、SSRF 拒绝、缓存 TTL 与容量淘汰、Paperdl 白名单。下载网络调用在默认测试集用 mock 或本地 fixture；另提供 live 验证脚本并实际跑一次：真实下载一篇 arXiv 开放论文 PDF，pypdf 校验通过，sha256 落库，输出记进回填。WO-001 的 19 个测试不得回退。

## 不做

批量下载与导出（WO-003）、前端（WO-004）、Docker（WO-005）、OpenAlex 接通、Paperscraper。

## 验收标准

- pytest 全过（含 WO-001 旧测试），输出记进回填。
- live 验证实际跑通：真实 arXiv 论文 PDF 下载成功、校验通过、sha256 与文件大小落库、任务状态 done、文件可经 API 取回。
- SSRF 测试：内网与回环地址被拒绝；超大文件被中止；无效 PDF 被拒绝并删除。
- 缓存清理测试：过期文件被删、超容量按最旧淘汰。
- grep 合规：代码中无 Sci-Hub、百度文库引用；下载白名单只有开放平台；paperdl 不在 requirements.txt 中；无硬编码 key。
- 依赖版本锁定；Paperdl 槽位未安装时如实报告禁用，不许假装接通。

## 执行纪律

- 先读 poteto-mode（`~/workspace/custom-skills/poteto-mode/SKILL.md`）与 Feature playbook（`~/workspace/vendor/pstack/skills/poteto-mode/playbooks/feature.md`），按其方式工作；与本工单冲突时以工单为准。
- 只做本单范围；实现可以本地 commit。
- 不许改工单 header 状态、不许写验收或复验记录、不许改 SPEC.md 与 ~/MEMORY.md。验收由主代理独立复验后亲自记录。
- 汇报时给出：改动文件清单、测试命令与实际输出、live 验证实际输出、遗留问题。不要声称已验收。

## 修订记录（2026-12-14）

原范围要求集成 paperdl==0.2.0 并实际 inspect 其异步 API。执行方下载该包准备读源码时，内容未通过系统执行风险检查，按安全规则不得安装、解包或运行，主代理亦不绕行。另核实 paperdl 0.2.0 依赖 `pypdf<7.0,>=4.0`，与 WO-001 锁定的 pypdf 7.3.1 冲突。

小七 2026-12-14 拍板按降级方案继续，依据原始 SPEC 兜底条款（上游不满足安全或兼容性要求时记录原因、改用官方学术 API 实现替代 Adapter）：下载引擎改走官方开放渠道，Paperdl 只留 Adapter 槽位与禁用状态报告、部署到云服务器并由小七安装后再补实测单；pypdf 维持 7.3.1。本工单范围与验收已按此修订。

## 回填（主代理验收，2026-12-14）

执行 commits `b75f626`、`c50f9e9`、`22d4728`（20 文件、新增约 1639 行）。验收前先查纪律：工单 header、SPEC.md、MEMORY.md 均未被执行方改动，工作树干净；paperdl 未下载、未安装、未运行。

主代理独立复验数字：
- 新建 venv 按 requirements.txt 安装后重跑 pytest：51 passed（WO-001 的 19 项无回退，新增 32 项）。
- 重跑 `scripts/live_download_check.py`：paperdl 槽位如实报告 disabled；真实下载 arXiv 1706.03762，任务 done，文件 2,215,244 字节、pypdf 校验 15 页、sha256 `bdfaa68d…df697` 与执行方报告逐字一致。
- 主代理自写探针 20/20 PASS：SSRF 拒绝回环/私有/localhost/file 协议、代理模式下 IP 字面量与 localhost 仍拒绝、DNS 解析到云元数据地址 169.254.169.254 被拒绝；白名单恰为七个开放平台，子域名放行、仿冒域名与出版商与聚合站拒绝；建任务 202、任务可查、缺失任务与文件 404。
- grep 合规：源码无 Sci-Hub、百度文库引用；paperdl 不在 requirements.txt；pypdf 维持 7.3.1。

裁决两处，均接受并记录：
1. 最终下载地址必须落在白名单主机，Unpaywall 返回的出版商 OA 链接也拒绝。V1 以覆盖率换合规与安全；日后要放宽 OA 覆盖另行立单。
2. 配置代理时跳过主机名解析校验（本机出口代理 fake-IP DNS 会误拦），localhost 与非公网 IP 字面量在代理模式下仍拒绝，探针已验；云服务器无代理时全量校验照常。限制已写进 ssrf.py 文档字符串。DNS 重绑定时间窗为已知限制，白名单把可达主机压到七个平台。

遗留：Paperdl 未经真实运行验证，部署到云服务器并由小七安装后补实测单；Unpaywall 真实调用等 CONTACT_EMAIL；OpenAlex 等 key；Docker 与 2核4G 资源验证在 WO-005。
