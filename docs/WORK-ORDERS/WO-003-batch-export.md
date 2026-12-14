# WO-003 批量与导出

状态：已完成并验收通过（2026-12-14，主代理独立复验）
立单：2026-12-14
前置：WO-001、WO-002 已验收（pytest 51 项）

## 目标

让论文库能成批用起来：按年份、来源筛选已入库论文，批量建下载任务（复用 WO-002 队列），把筛选结果导出为 BibTeX 与 CSV。这一单结束时，能查一批、下一批、导一份引用文件。

## 范围

1. 论文列表与筛选：`GET /api/v1/papers`，支持 `year_from`、`year_to`、`source`（arxiv/crossref/unpaywall 等来源名）、`has_pdf`（是否已有校验通过的文件）、`q`（标题关键词）、分页 `limit`/`offset`。响应含总数与列表，字段与搜索结果一致（标题、作者、年份、DOI、arXiv id、pdf_url、来源、是否有文件）。
2. 批量下载：`POST /api/v1/downloads/batch`，入参为 paper id 列表，或筛选条件（二选一）；为每篇建任务，复用 WO-002 的去重与状态机：已有文件或已有进行中任务的跳过并在响应中逐项说明（created / skipped_existing_file / skipped_active_task / not_found）。单批上限走配置（新增 `BATCH_MAX_ITEMS`，默认 100），超限返回 422 并说明。
3. 导出：`GET /api/v1/export?format=bibtex|csv`，可带与列表相同的筛选条件。BibTeX 条目类型按来源与字段推断（有期刊名用 article，否则 misc），citekey 由第一作者姓 + 年份 + 标题首个实词生成并去重冲突；字段转义正确（花括号、&、% 等）。CSV 含标题、作者、年份、DOI、arXiv id、来源、pdf_url、是否有文件。响应为文件下载（Content-Disposition），编码 UTF-8。
4. 配置：新增配置项进 `.env.example` 并注明用途；其余沿用 WO-001/002 配置体系。

## 不做

前端、Docker、OpenAlex 接通、Paperscraper、Paperdl 安装、全文检索、引用格式 CSL、Zotero 同步。

## 硬约束

- 只用库内真实数据导出，不编造字段；缺失字段在 BibTeX 中省略、CSV 中留空。
- 批量下载不绕过 WO-002 的白名单与 SSRF 规则；无开放地址的论文建任务后由 Worker 按永久失败处理，或建任务时即标记跳过并说明，二选一并在回填写明。
- 默认测试集网络调用用 mock/fixture；live 验证脚本用真实检索入库一批论文后跑筛选、批量建任务、导出两种格式并校验内容。
- WO-001/002 的 51 个测试不得回退。
- 不改工单 header 状态、不写验收记录、不改 SPEC.md 与 MEMORY.md。验收由主代理独立复验后亲自记录。

## 验收标准

- pytest 全过，新增测试覆盖：筛选组合、分页、批量去重四种结果、批量超限、BibTeX 转义与 citekey 冲突、CSV 字段与空值、导出筛选生效。
- live 脚本实际跑通：真实检索入库 → 筛选 → 批量建任务 → Worker 处理 → 导出 BibTeX 与 CSV 并打印校验结果（条目数、文件大小）。
- 依赖版本锁定，无硬编码 key。

## 回填（主代理验收，2026-12-14）

执行 commits `23c0fbf`、`3ce4af3`、`373ee99`（9 文件、新增 1070 行）。验收前先查纪律：工单 header、SPEC.md、MEMORY.md 均未被执行方改动，工作树干净。

主代理独立复验数字：
- 新建 venv 按 requirements.txt 安装后重跑 pytest：64 passed（旧 51 项无回退，新增 13 项）。
- 重跑 `scripts/live_batch_export_check.py`：真实检索去重入库 20 篇，批量建 3 个任务全 done，导出 BibTeX 33,727 字节 20 条、CSV 4,013 字节 20 行，与执行方报告逐项一致，转义 `1.6\%` 可见。
- 主代理自写探针 19/19 PASS：年份/来源/has_pdf/关键词筛选、分页、详情与 404、批量四种结果（created/skipped_existing_file/skipped_active_task/not_found）、超限 422、BibTeX 转义与 citekey 冲突后缀、CSV 筛选与表头、非法格式拒绝。探针初版三处猜错响应键名与模型字段（papers/results/outcome、size），修正探针后全过，代码无问题。
- grep 合规：源码无 Sci-Hub、百度文库引用。

裁决四处，均接受并记录：
1. 批量上限以工单 `BATCH_MAX_ITEMS=100` 为准，SPEC 旧槽位 `MAX_BATCH_SIZE=20` 保留但不生效，SPEC §三口径已同步修订。
2. 导出不设条数上限，V1 接受；库长大后如需限额另行立单。
3. 库内无期刊名字段，BibTeX 实际全为 `@misc`，不编造期刊名；`@article` 推断逻辑已实现待数据。Crossref container-title 入库需给 papers 表加列，列为后续工单候选。
4. `GET /api/v1/papers/{id}` 工单未列但 SPEC API 表指派给本单，已做，接受。

遗留：Unpaywall 真实调用等 CONTACT_EMAIL；OpenAlex 等 key；Paperdl 槽位仍禁用；Docker 与 2核4G 资源验证在 WO-005。
