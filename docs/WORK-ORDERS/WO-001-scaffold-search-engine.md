# WO-001 工程脚手架与检索引擎

状态：已完成并验收通过（2026-12-14，主代理独立复验）
立单：2026-12-14
依据：SPEC.md 第二、三、四、五、六、七节

## 目标

把 PaperHub 的后端骨架和真实检索引擎跑通：配置与 API key 槽位、SQLite 数据模型、统一 Adapter 接口、arXiv / Crossref / Unpaywall 三个真实数据源、去重、搜索与 DOI 解析 API。这一单结束时，用真实关键词能搜到真实论文，用真实 DOI 能解析到正确论文。

## 范围

1. 工程脚手架：`backend/` 下 FastAPI 应用、配置模块（环境变量读取，含 SPEC 第七节全部槽位）、`.env.example`、`requirements.txt`（版本锁定）、`README.md`（本地运行方法）。
2. 数据模型：SPEC 第五节六张表，SQLAlchemy + SQLite WAL，建表脚本或自动初始化。
3. Adapter 接口：按 SPEC 第四节的 `PaperSourceAdapter`，统一论文对象结构。
4. 三个 Adapter：
   - arXiv：用 PyPI `arxiv` 包（4.1.1）或直接调 arXiv API，二选一并在工单回填里说明理由；关键词与标题搜索。
   - Crossref：关键词搜索与 DOI 解析，请求带联系邮箱（配置项，未配置时用占位并在 sources 状态里注明）。
   - Unpaywall：按 DOI 查开放版本与 PDF 地址；未配置 `CONTACT_EMAIL` 时该源自动禁用并如实报告，不许用假邮箱冒充。
5. 去重服务：DOI 优先、规范化标题其次，跨源合并时保留各来源记录。
6. API：`GET /health`、`GET /api/v1/search`、`GET /api/v1/resolve`、`GET /api/v1/sources`。
7. 测试：pytest，覆盖去重、Adapter 解析（用录制的真实响应样本做 fixture）、API 行为、Unpaywall 未配置邮箱时的降级。真实网络调用不进默认测试集，另提供一个手动 live 验证脚本并实际跑一次，把输出记进回填。

## 不做

下载队列与 Paperdl 集成（WO-002）、批量与导出（WO-003）、前端（WO-004）、Docker（WO-005）、OpenAlex 接通（等小七提供 key，只留槽位与禁用状态报告）。

## 验收标准

- pytest 全过，输出记进回填。
- live 验证实际跑通：真实关键词搜索返回真实论文（含标题、作者、年份、来源）；真实 DOI 解析返回正确论文；`/api/v1/sources` 如实报告三源状态。
- `.env.example` 含 SPEC 第七节全部槽位；代码中无硬编码 key、无假邮箱。
- 代码中不出现 Sci-Hub、百度文库相关引用。
- 依赖版本锁定；第三方 API 用法与真实文档一致，不虚构接口。

## 执行纪律

- 先读 poteto-mode（`~/workspace/custom-skills/poteto-mode/SKILL.md`）与 Feature playbook（`~/workspace/vendor/pstack/skills/poteto-mode/playbooks/feature.md`），按其方式工作；与本工单冲突时以工单为准。
- 只做本单范围；实现可以本地 commit。
- 不许改工单 header 状态、不许写验收或复验记录、不许改 SPEC.md 与 MEMORY.md。验收由主代理独立复验后亲自记录。
- 汇报时给出：改动文件清单、测试命令与实际输出、live 验证实际输出、遗留问题。

## 回填（主代理验收，2026-12-14）

执行 commit `95c6105`（34 文件、新增约 1544 行）。验收前先查纪律：工单 header、SPEC.md、MEMORY.md 均未被执行方改动，工作树干净。

主代理独立复验数字：
- 新建 venv 按 requirements.txt 安装后重跑 pytest：19 passed。
- 重跑 `scripts/live_check.py`：sources 五源状态如实（arxiv、crossref ready；unpaywall、openalex disabled；semantic_scholar not_implemented）；真实搜索 arXiv 与 Crossref 各返回 5 篇；DOI 10.1038/nature12373 解析正确；arXiv id 1706.03762 解析为 Attention Is All You Need。
- 主代理自写探针 18/18 PASS：/health、/api/v1/sources、/api/v1/resolve、/api/v1/search 行为正确，六表齐全、papers 实际落库、SQLite WAL 生效、.env.example 槽位齐全。探针首跑 2 项 FAIL 是探针自己猜错响应字段名（实际为 results 与顶层论文对象），修正探针后全过，代码无问题。
- grep 合规：无 Sci-Hub、百度文库引用，无硬编码 key，无假邮箱。

裁决一处：工单原文写 Crossref 未配置邮箱时「用占位」，与硬约束「不许假邮箱」冲突；执行方按硬约束执行（不发送 mailto、sources 注明 public pool），裁决接受，工单口径以硬约束为准。

遗留：arXiv API 从本机共享出口间歇 429，Adapter 有重试与限速、单源失败降级并如实报告，云服务器独立 IP 应缓解；Unpaywall 真实调用等 CONTACT_EMAIL 后补验；OpenAlex 等 key；Docker 与 2核4G 资源验证在 WO-005。
