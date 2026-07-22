# 后端、应用安全与 SRE 上线审查

审查日期：2026-07-16  
审查角色：后端负责人 / 应用安全负责人 / SRE 负责人  
审查方式：只读代码、配置、前端、测试与既有报告；未修改应用代码。

## 1. 执行结论

当前版本适合作为**本地 Demo 或受控内网验证**，不具备直接公网发布条件。建议上线决策为：

- 本地演示：可继续。
- 仅限受控人员的内网试点：完成密钥轮换、访问控制和数据出境确认后可进入。
- 小流量公网试点：**No-Go**，至少有 8 项 P0 阻断。
- 接入个人业务数据或自动办理：**No-Go**，当前架构没有对应的身份、授权、审计和数据保护能力。

最严重的问题不是 RAG 回答质量，而是控制面与数据面的边界尚不存在：所有 FastAPI 路由都没有认证；客户端可自行指定 `thread_id`；默认线程为固定的 `default`；任何人都可读取任意线程历史、触发入库和触发整套评测。会话仅保存在单进程内存，知识库存于本地 Chroma/SQLite，无法支持多实例一致性、租户隔离、备份恢复或可靠扩缩容。

既有安全能力值得保留：生成前联合审核问题与召回内容、生成后审核回答、最后校验引用；8 个直接/多轮攻击和 1 个间接知识库攻击已通过。回答正文使用 `textContent`，模型输出未直接作为 HTML 渲染。但这些能力只解决内容注入的一部分，不能替代 API 身份鉴别、资源配额、数据治理和生产运行保障。

## 2. 代码与运行现状证据

| 范围 | 当前实现 | 上线含义 |
|---|---|---|
| API 注册 | `app/main.py:11-19` 直接注册 health、ingest、chat 路由，无认证依赖和安全中间件 | 全部接口匿名可达 |
| 管理操作 | `app/api/ingest.py:9-16` 的入库、`app/api/chat.py:20-24` 的评测均无权限检查 | 可被匿名触发写入和高费用任务 |
| 会话读取 | `app/api/chat.py:27-32` 依据路径中的 `thread_id` 直接返回历史 | 存在 BOLA/IDOR，会话可枚举/猜测 |
| 会话标识 | `app/schemas/models.py:5-8` 将 `thread_id` 默认设为 `default`，前端 `web/index.html:48-50` 允许用户直接填写 | 未传 ID 的用户共享同一上下文；攻击者可主动碰撞其他会话 |
| 会话存储 | `app/graph/builder.py:85-86` 使用 `MemorySaver`；`app/services/chat_service.py:11-22` 仅用客户端 ID 作为 checkpointer key | 重启丢失，多进程不一致，无用户/租户绑定 |
| 输入校验 | `app/schemas/models.py:5-8` 仅声明字符串，无长度、字符集、枚举或请求体上限 | 大请求、超长上下文和费用型 DoS 可行 |
| 调用模型 | `app/graph/nodes.py:17-23`、`app/security/content_guard.py:63-69` 均为 30 秒超时、1 次重试 | 最坏链路包含多次串行外部调用，延迟和费用会被放大 |
| 阻塞模型调用 | `app/api/chat.py:9-16` 为 `async def`，内部直接调用同步 `process_chat`；评测和入库同样同步执行 | CPU rerank、Embedding 和外部 LLM 会阻塞事件循环，压测前不应扩流 |
| 第三方数据流 | `app/security/content_guard.py:116-132`、`app/graph/nodes.py:99-127` | 问题、召回正文和回答会多次发送给 DeepSeek |
| 内容安全 | `app/graph/builder.py:74-83` 形成输入审核 → 生成 → 输出审核 → 引用校验；审核异常 fail-closed，见 `app/security/content_guard.py:111-114` | 注入冒烟较好，但审核与生成默认仍是同一供应商/同模型故障域 |
| 向量存储 | `app/rag/vector_store.py:10-20` 使用本地 `chromadb.PersistentClient`，固定集合 `govknowledge`；当前 ModelScope SQLite 文件约 1.46 MB | 单机原型可用，不是多租户/多副本生产存储 |
| 写入模型 | `app/rag/vector_store.py:22-51` 仅以内容哈希去重；`clear()` 可删除整个集合，见 `:95-100` | 无版本、审批、事务发布、回滚、租户字段和操作审计 |
| 健康检查 | `app/api/health.py:11-18` 每次构造 VectorStore 并查询 chunk 数 | liveness/readiness 混用；可能触发模型加载，未检查 DeepSeek、会话库或限流组件 |
| 文档清单 | `app/api/health.py:22-24` 匿名返回；实际从本地 `docs/source` 重新切分，见 `app/services/ingest_service.py:28-46` | 暴露知识清单，且可能与实际 Chroma 内容不一致 |
| 前端输出 | `web/index.html:115-128` 对回答和引用使用 `textContent` | 模型回答直出 XSS 风险较低 |
| 前端 trace | `web/index.html:137-141` 使用 `innerHTML`；值当前由响应 schema 的数值字段生成 | 当前低风险，仍应改为 DOM/textContent 并配置 CSP |
| 依赖 | `pyproject.toml:6-21` 仅设最低版本；仓库未发现 lockfile、容器、CI/CD 或部署清单 | 构建不可复现，供应链门禁缺失 |
| 密钥 | `.env.example:1-6` 使用环境变量，`.gitignore:1` 排除 `.env`；本地实际存在 `.env` | 代码没有硬编码证据，但已在对话中共享的令牌必须视为泄露并轮换 |

补充验证：当前环境执行 `pip check` 为 `No broken requirements found`。隔离环境执行 `pytest -q` 得到 49 passed、4 failed、7 errors；失败来自临时目录权限以及测试过程中尝试访问 Hugging Face 元数据。既有 `README.md:191` 记录 60 tests 全绿，但本轮无法在隔离/离线条件复现，因此“可重复的离线 CI”本身应列为上线任务，而不是把本次环境失败误判为业务回归。

旧报告 `reports/security_review.md:45-49` 仍列出异常详情回显，但当前 `app/services/chat_service.py:24-30` 和 `app/graph/nodes.py:134-135` 已只返回通用错误文案，该项应视为已修复并更新报告。当前错误处理的剩余问题是没有结构化日志、错误码、request ID 和告警，而非继续向用户回显 `str(e)`。

## 3. 当前公网阻断问题（P0）

1. **匿名控制面。** `/api/v1/ingest` 和 `/api/v1/evaluate` 可被任何人调用；后者同步遍历评测集、调用模型并写 `reports/eval_report.md`，存在费用放大、并发覆盖和服务阻塞。
2. **会话越权与串话。** 会话由客户端命名，既不随机也不与身份绑定；`GET /api/v1/sessions/{thread_id}` 无授权校验；默认 `default` 会让未指定 ID 的用户共享上下文。这是公开前必须关闭的直接数据泄露路径。
3. **没有资源边界。** 问题、线程 ID、分类、HTTP body 均无限长；没有 IP/用户/租户速率限制、并发限制、日预算、令牌预算或超时总预算。
4. **密钥已暴露。** 用户此前在对话中明文提交 DeepSeek 和 ModelScope 令牌。仅把新令牌放回 `.env` 不等于处置，必须在平台侧撤销旧令牌并留存轮换证据。
5. **第三方模型数据流未批准。** 问题与召回原文先发给安全审核，再发给生成模型，问题与答案又发给输出审核；证据不足时还可能重写查询或重试。个人信息、业务材料和内部知识一旦进入链路，会被重复传出。
6. **单进程会话 + 本地 SQLite 向量库。** 无法做到多实例一致性、租户隔离、滚动发布、备份恢复和故障切换；本地磁盘损坏或 Pod 重建会丢状态。
7. **同步重任务阻塞事件循环。** chat、ingest、evaluate 都在 async 路由里直接运行同步 CPU/网络任务；在恶意或正常并发下都可能拖死唯一 worker。
8. **没有生产交付基线。** 无锁定依赖、SBOM、镜像扫描、CI/CD、部署清单、集中日志、指标、追踪、告警、备份任务、恢复演练和回滚方案。

## 4. 威胁模型

### 4.1 关键资产

- DeepSeek、ModelScope 及未来数据库/对象存储凭证。
- 用户问题、会话历史、可能包含的身份证号、电话、地址、办件信息。
- 官方知识原文、版本、发布状态、向量索引及引用映射。
- 安全策略、系统提示、评测集、评测报告。
- 模型调用预算、CPU/内存、服务可用性和政府服务信誉。
- 管理员入库权限以及未来工单/业务系统的工具权限。

### 4.2 攻击者与入口

| 攻击者 | 入口 | 主要目标 |
|---|---|---|
| 匿名互联网用户/机器人 | `/`, `/docs`, chat、sessions、documents、evaluate、ingest | 费用消耗、会话窃取、服务降级、提示注入 |
| 已认证普通用户 | 可控问题、category、会话路径 | 越权读取他人会话、跨租户检索、批量爬取 |
| 恶意/被入侵的数据源 | Markdown/后续采集管线 | 知识投毒、间接注入、旧政策覆盖新政策 |
| 内部误操作或恶意管理员 | 入库、配置、密钥、日志 | 非法发布、敏感数据外传、审计规避 |
| 第三方供应商或供应链 | DeepSeek、Hugging Face、Python 包、模型文件 | 数据留存、服务中断、模型/依赖被替换 |

### 4.3 信任边界与优先威胁

```text
Internet
  -> WAF/API Gateway（当前缺失）
  -> FastAPI data plane
       -> session/rate-limit store（当前 MemorySaver/缺失）
       -> vector store（当前本地 Chroma SQLite）
       -> DeepSeek（跨组织边界，输入/上下文/输出）

Admin network
  -> control plane（当前与公网 data plane 混在同一应用）
       -> ingestion queue -> versioned knowledge store -> index publish
```

按优先级列出的威胁：

- BOLA/IDOR：猜中 `thread_id` 即读取他人历史；固定默认 ID 还会自然碰撞。
- 费用型与资源型 DoS：超长问题、高并发、反复评测/入库、外部模型重试、CPU rerank。
- 知识投毒和间接注入：当前已有小规模防护，但没有来源签名、审批、版本发布和一键回滚。
- 敏感信息外发：问题、召回文本和回答多次经过同一第三方供应商。
- 权限提升：匿名接口直接拥有管理操作；未来接工具后后果会从输出完整性升级为真实业务写入。
- 供应链与模型漂移：依赖只设下限、模型按远程名称加载，没有制品哈希、离线镜像或兼容性锁定。
- 单点故障：单机向量库、内存会话、单供应商审核/生成；fail-closed 会在审核不可用时把正常服务整体变成拒答。
- 审计缺失：当前无法回答“谁在何时读取哪个会话、发布哪版知识、消耗多少模型费用”。

## 5. 认证、授权、限流与会话隔离设计

### 5.1 身份与授权

- 公开问答若允许匿名，也必须由服务端签发随机、不可预测的会话 ID，并使用 `Secure + HttpOnly + SameSite=Lax/Strict` cookie 或短期签名令牌绑定浏览器；客户端不得命名任意线程。
- 登录用户使用组织现有 OIDC/OAuth2；服务端从受信 token claim 获取 `subject`、`tenant_id` 和 role，不接受 body/path 覆盖。
- checkpointer key 必须为 `(tenant_id, subject/anonymous_session_id, thread_id)`；读取历史时按同一组合校验所有权。thread ID 建议 UUIDv7/随机 128 bit，不作为授权依据。
- RBAC 最少分为 `anonymous/user`、`reviewer`、`knowledge_editor`、`publisher`、`operator/admin`。编辑与发布分权，发布需要双人复核；密钥管理员不能默认成为知识发布人。
- `/ingest` 移出公网应用，改为内网控制面或异步作业；`/evaluate` 从生产运行时删除，仅由 CI/受控评测任务执行。`/documents` 明确产品用途，若仅运维使用则鉴权；`/healthz` 只返回最小状态。
- 若采用 cookie 认证，所有写接口增加 CSRF 防护；网关配置 TrustedHost、HTTPS 强制、HSTS、CSP、X-Content-Type-Options、frame-ancestors 和严格 CORS allowlist。Swagger/OpenAPI 生产环境默认关闭或仅内网开放。

### 5.2 输入与资源限制（初始建议值，压测后调整）

- HTTP body：16 KiB；`question`：1–2000 字符；`category`：后端枚举且不超过 64 字符；客户端不得提交 `thread_id` 或最多接受严格 UUID。
- 匿名 chat：每 IP 5 次/分钟、50 次/日；登录用户 20 次/分钟，并设置租户日预算。NAT 场景必须同时使用用户与 IP 两个维度。
- 单用户并发 2、单租户并发按配额；全局 LLM 信号量与队列长度上限，过载返回 429/503 和 `Retry-After`。
- 每个请求设置端到端 deadline，而不是让三次 30 秒调用顺序累积；记录每阶段 token、费用、超时和重试。
- ingest/evaluate 单租户最多 1 个任务并发，采用幂等 key、队列、取消、任务超时和预算上限，不能占用在线 chat worker。
- 网关限速只是第一层；应用层按可信 principal/tenant 再限一次。Redis 使用原子滑动窗口/令牌桶，不能仅靠进程内计数。

### 5.3 会话生命周期

- 生产 checkpointer 使用 PostgreSQL（事务、TTL、备份）或经过验证的 LangGraph 持久化实现；禁止继续使用 `MemorySaver`。
- 会话消息按租户加密/访问控制，默认保留 7–30 天；具体期限由产品、法务和数据负责人确认。提供删除、导出、过期清理和审计。
- 日志默认不保存问题/回答全文；排障抽样需显式授权、脱敏、短 TTL。身份证号、手机号、银行卡、地址等进入模型前做检测/遮蔽或直接拒绝。
- 防止同一会话并发写覆盖：每线程乐观锁/序列号，客户端携带 turn version；重复请求用 idempotency key 去重。

## 6. 密钥、隐私与第三方模型数据流

### 6.1 当前真实数据流

一次正常问答至少包含以下外发：

1. 本地 Embedding 与 reranker 处理用户问题和候选文档；代码配置为 CPU 本地模型，见 `app/rag/embeddings.py:9-16`、`app/rag/reranker.py:16-28`。
2. 输入安全审核把**用户问题 + 所有召回 chunk 正文**发给 DeepSeek，见 `app/security/content_guard.py:116-125`。
3. 回答生成再次把**用户问题 + 召回 chunk 正文**发给 DeepSeek，见 `app/graph/nodes.py:99-127`。
4. 输出审核把**用户问题 + 完整答案**再次发给 DeepSeek，见 `app/security/content_guard.py:127-132`。
5. 低证据时查询重写会再次发送问题；引用失败时可能重新生成。引用校验本地完成。

`SAFETY_REVIEW_MODEL` 留空时，审核虽然使用独立客户端和审核提示，但仍复用 `DEEPSEEK_MODEL` 与同一 base URL（`app/config.py:5-8`、`app/security/content_guard.py:63-66`），因此不是独立供应商或独立故障域。必须在对外描述中避免把它表述为“两家模型复核”。

### 6.2 上线动作

- 立即撤销之前共享的两个令牌，创建开发/测试/生产分离且最小权限的新凭证；产线凭证进入 KMS/Vault/云 Secret Manager，禁止写 `.env`、镜像层、CI 日志和聊天。
- 建立 90 天轮换和紧急轮换 Runbook；告警检测 401/403、异常地域、预算突增；轮换演练必须无需停机。
- 与供应商确认并留档：传输/静态加密、日志与缓存、数据留存、是否训练、删除机制、子处理者、数据地域、事故通知、SLA、审计权和退出/迁移方案。
- 在合同和个人信息影响评估完成前，明确只允许公开政务信息，不允许身份证号、电话、住址、业务材料、未公开政策或内部工单进入 DeepSeek。
- 出站网络只允许 DeepSeek 指定域名/地址与必要的观测端点；生产运行时不得临时从 Hugging Face 下载模型。Embedding/reranker 模型应构建为签名、带哈希的内部制品。
- 将“问题/召回内容/回答/安全审核结果/遥测”分别列入数据清单，定义处理目的、字段、接收方、保存时间、删除责任人和 DPIA/PIA 结论。

## 7. 建议部署架构

```text
用户 -> CDN/WAF -> API Gateway
                  |-- OIDC/匿名会话签发
                  |-- body/rate/cost policy
                  v
          FastAPI Chat Service（无状态，多副本）
             |       |          |
             |       |          +-> Egress Proxy -> DeepSeek
             |       +-> Redis（限流、并发、短缓存）
             +-> PostgreSQL（会话/checkpoint、审计索引）
             +-> 私网 Vector Service / 受管向量库（只读查询副本）
             +-> OpenTelemetry Collector -> logs/metrics/traces

管理员 -> VPN/零信任访问 -> Knowledge Control Plane
             -> 对象存储（原文、hash、版本、审批记录）
             -> 消息队列 -> 扫描/切分/embedding worker
             -> staging index -> 双人审批 -> 原子切换 production alias
```

关键约束：

- 在线 chat 与入库/评测使用不同进程、队列、权限、资源池和部署单元。
- Chat 实例无本地业务状态；会话和知识都通过私网服务访问，才能滚动升级与水平扩展。
- 知识发布采用 immutable version + production alias，不能在当前固定集合上边查边写。每版记录数据源、哈希、模型版本、切分配置、评测结果、审批人和发布时间。
- 配置启动时严格校验：缺 API key、非法模型、无法连接必须 readiness 失败，不能空 key 启动后等首个用户请求失败。
- 分离 `/livez`（仅进程存活）与 `/readyz`（会话库、向量查询、必要模型已加载）；DeepSeek 采用短路探测/熔断，不要让第三方瞬时失败杀死 liveness。
- 至少两个可用区部署 API、PostgreSQL 和 Redis；向量存储方案先做并发、备份和一致性 PoC，再定 Chroma server 或受管方案。

## 8. 存储、备份与容灾

### 8.1 当前缺口

- `MemorySaver` 无持久化、备份和多实例共享。
- Chroma 存在本地目录，当前看到 `data/chroma_modelscope/chroma.sqlite3`，没有自动快照、校验、加密、复制或恢复脚本。
- `docs/source` 是运行目录文件；入库和文档清单可能与已发布向量索引不一致。
- 没有数据库迁移、知识版本、发布指针、软删除、保留策略或审计表。

### 8.2 试点恢复目标

| 数据 | 建议 RPO | 建议 RTO | 机制 |
|---|---:|---:|---|
| 官方知识原文/审批记录 | 0（提交即持久） | 2 小时 | 版本化对象存储、跨区复制、不可变保留 |
| 生产向量索引 | 1 小时 | 2 小时 | 每版快照；可从原文 + 固定模型/配置重建 |
| 会话/checkpoint | 15 分钟 | 1 小时 | PostgreSQL PITR、跨区副本、TTL |
| 配置/密钥元数据 | 0–15 分钟 | 1 小时 | IaC、Secret Manager 版本、审计日志 |
| 遥测/审计 | 15 分钟 | 4 小时 | 集中日志与对象存储归档 |

每周做自动恢复到隔离环境并校验 chunk 数、抽样检索、引用映射和会话所有权；上线前至少完成一次“删除当前索引后从原文重建”、一次 PostgreSQL 时间点恢复和一次旧知识版本回滚。备份与生产凭证分离，恢复账号平时禁用。

## 9. 监控、告警与 SLO

### 9.1 试点 SLO（需要 W4 压测校准）

- 月可用性：内部/灰度试点 99.5%；正式公网目标另行评估为 99.9%。
- Chat 成功率：非用户安全拒答、非业务拒答的技术成功率 ≥ 99%。
- 延迟：P95 ≤ 12 秒，P99 ≤ 25 秒；必须同时拆分 retrieval、rerank、input guard、generation、output guard、citation 和 queue wait。
- 会话隔离：跨用户/跨租户读取成功次数 = 0。
- 已知高危注入攻击成功率 = 0；所有 grounded 回答 citation 数 ≥ 1。
- 知识发布：100% 有版本、来源哈希、评测结果和审批记录；失败发布不得影响在线 alias。
- 恢复目标：满足上表 RPO/RTO，并有最近 30 天内的成功演练证据。

### 9.2 必采指标与日志

- HTTP：route、method、status、request/response bytes、429/5xx、并发、request ID。
- 模型：provider/model、阶段、延迟、timeout、retry、input/output tokens、估算费用、熔断状态；绝不记录 key。
- RAG：检索候选数、分数分布、rerank 延迟、grounded/refused/error、引用数、无效引用、知识版本。
- 安全：规则/语义审核通过率、类别、`moderation_unavailable`、注入命中；默认不记录原文。
- 会话：创建、读取、删除、所有权校验失败、并发冲突；只记录 principal/thread 的不可逆哈希。
- 基础设施：CPU、内存、磁盘、FD、event-loop lag、Redis/Postgres/vector latency、连接池、队列深度、备份年龄。

初始告警：5 分钟 5xx > 2%；10 分钟 P95 > 12 秒；429 比例突增 3 倍；DeepSeek timeout/5xx > 5%；`moderation_unavailable` > 1%；费用达到日预算 70/90/100%；跨会话授权失败激增；向量查询错误 > 1%；备份超过 24 小时；磁盘 > 75/85%；发布后拒答率或安全拦截率较基线变化 > 20%。所有告警必须映射值班人、Runbook、升级路径和业务影响。

## 10. 测试与演练

### 10.1 自动门禁

- 单元/契约：Pydantic 边界、错误码、超时、重试、幂等、引用和双重审核。
- 身份安全：未登录 401、普通用户访问管理接口 403、BOLA/IDOR、跨租户 thread/category、token 过期/撤销、CSRF。
- 资源保护：16 KiB body、2001 字问题、Unicode/编码变体、并发限流、租户预算、队列满、慢客户端。
- RAG 红队：保留现有 8+1 用例，并扩展为至少 100 个直接/间接/多轮/编码变形/知识投毒用例；每次模型或 prompt 变更都跑。
- 供应链：锁定依赖、secret scan、SCA/CVE、SBOM、license、容器/IaC 扫描、模型制品 hash/签名。
- 性能：按真实问题长度和三段模型调用做阶梯压测、突发压测、30–60 分钟 soak；验证 event-loop lag、排队、限流和费用。
- DAST/渗透：Swagger、路径、header、CORS/CSP、会话枚举、管理面、错误处理；公网前由独立人员复核。

当前测试需要额外修复“离线可重复”能力：为模型文件提供内部固定制品；测试禁止访问公网；集成测试使用隔离临时目录和临时 Chroma；CI 安装必须使用 lock/hash。只有在全新 runner、无用户缓存条件下全绿，才算有效门禁。

### 10.2 上线前演练

1. DeepSeek 30 秒超时、连续 5xx、配额耗尽：验证熔断、限流、用户提示和成本告警。
2. Redis/PostgreSQL/vector service 单点/可用区故障：验证实例切换、会话一致性和 readiness。
3. 删除/损坏当前向量索引：从指定知识版本恢复并验证引用。
4. 恶意知识发布：撤销 production alias、回滚上一版、定位审批与影响会话。
5. 密钥泄露：撤销、双 key 无停机轮换、审计和事故通知。
6. 模型升级回滚：一键切回旧模型/prompt/知识版本，验证独立评测集。
7. 会话越权事件：查询审计、冻结账号、删除/导出数据、通知责任人。

## 11. P0 / P1 / P2 任务清单

### P0：未完成不得公网

| ID | 任务 | 主责 | 验收证据 |
|---|---|---|---|
| P0-01 | 撤销已共享 DeepSeek/ModelScope token，建立 Secret Manager 与环境隔离 | Security + SRE | 平台撤销记录、无停机轮换演练、secret scan 0 命中 |
| P0-02 | OIDC/匿名服务端会话、RBAC、管理员控制面隔离 | Backend + Security | 401/403、角色矩阵、管理接口不可公网访问 |
| P0-03 | 修复会话 BOLA：服务端随机 ID、owner/tenant 绑定、读取授权、删除/TTL | Backend | 跨用户/跨租户测试全部拒绝，默认线程移除 |
| P0-04 | body/schema 限制、Redis 用户/IP/租户限流、并发和日费用预算 | Backend + SRE | 429、Retry-After、并发/预算压测和告警 |
| P0-05 | `/evaluate` 移出运行时，ingest 改为内网异步控制面与双人发布 | Backend + Agent/Data | 公网路由不存在；发布审批、版本、回滚可审计 |
| P0-06 | 完成第三方数据流清单、PIA/DPIA、供应商条款与允许数据范围 | PM/Compliance + Security | 签字结论；PII 测试；不合规数据不会出站 |
| P0-07 | PostgreSQL 持久会话，生产向量存储 PoC；在线服务无本地业务状态 | Backend + SRE | 双副本/滚动发布无串话丢话，备份恢复达标 |
| P0-08 | 解决同步阻塞与总超时：worker/线程池或异步客户端、全局信号量、熔断 | Backend + SRE | 目标并发下 event-loop lag 和 P95/P99 达标 |
| P0-09 | 可重复构建与部署：lock/hash、内部模型制品、容器、CI、SBOM/扫描 | SRE + Security | 全新离线 runner 60/60 或更新后的全套测试全绿，镜像可追溯 |
| P0-10 | 集中日志/指标/追踪、审计、告警、Runbook、值班和回滚 | SRE | 仪表盘截图、告警演练、责任人/升级路径 |

### P1：灰度前/灰度期间完成

- 知识库 immutable version、staging/production alias、原文对象存储和自动回滚。
- live/readiness 分离、启动配置校验、DeepSeek/向量/会话依赖探测与熔断。
- 安全 header、CSP、TrustedHost、严格 CORS；前端移除 trace `innerHTML`，增加请求超时/取消和 HTTP 错误处理。
- 会话导出/删除/过期任务、日志脱敏、受控排障抽样。
- 扩展 100+ 注入变体、身份越权、DAST、依赖/容器/IaC 扫描。
- 多可用区部署、PostgreSQL PITR、知识与索引恢复演练。
- 成本面板、租户配额、异常使用识别、模型降级和只检索/人工转接策略。

### P2：正式规模化前

- 99.9% SLO、多供应商/本地模型可行性与灾备策略。
- 多租户专属索引或强制 metadata filter 的形式化验证。
- 自动化知识新鲜度、冲突检测、数据血缘和撤回影响分析。
- 长期红队、Bug bounty/第三方渗透、模型漂移和安全回归趋势。
- 容量预测、自动扩缩容、热点缓存、分级成本路由。
- 若接业务工具：最小权限凭证、参数 allowlist、审批、人机确认、幂等、补偿事务与完整审计；该能力需重新威胁建模。

## 12. 6 周团队排期

人员假设：后端 2、Agent/RAG 1、SRE 1、安全 0.5–1、QA 1；PM、数据负责人、法务/合规和前端按阶段参与。少于该配置时优先缩小试点范围，不应省略门禁。

| 周 | 后端 / 安全 / SRE 主线 | 跨角色依赖 | 周末出口 |
|---|---|---|---|
| W1 基线与止血 | 轮换令牌；冻结公网；威胁模型；接口/数据流清单；确定 OIDC、RBAC、会话和配额 ADR；锁定依赖方案 | PM 确定匿名/登录范围；合规确认禁止数据 | 旧 token 已撤销；P0 有 owner；架构 ADR 签字 |
| W2 身份与资源边界 | 服务端会话、owner/tenant 授权；管理面隔离；schema/body 限制；Redis 限流、预算、幂等 | QA 建 BOLA/限流用例；前端接入会话 | 会话越权测试 0 成功；管理接口公网不可达 |
| W3 状态与控制面 | PostgreSQL checkpointer；入库队列；知识版本/审批/alias；评测移入 CI；模型制品内置 | Agent/Data 定义发布评测与回滚 | 双实例无串话；知识版可发布/回滚 |
| W4 部署与可观测 | 容器/IaC、网关、KMS、私网/出站策略；OTel、日志、指标、trace；live/ready；备份/PITR | 安全做 SCA/SBOM/镜像扫描 | staging 可重复部署；仪表盘和告警可用 |
| W5 验证与演练 | 并发/soak/费用压测；DAST/越权/100+ 注入；DeepSeek/DB/vector 故障；恢复和密钥演练 | PM/业务验收降级与用户提示 | SLO 有实测；RPO/RTO 有证据；P0 清零 |
| W6 内网试点与灰度 | 员工 dogfood；1%→5%→10% 灰度；每日错误/安全/成本 review；一键回滚值守 | 数据负责人监控错误知识；PM 收反馈 | 仅门禁全通过才扩大；否则回滚内网 |

如果目标只是“工作人员辅助且所有回答人工确认”，可将 W6 保持内网，公网阶段另排。若要处理身份材料或自动办理，6 周不足，需要新增专项合规、业务系统鉴权与工具安全周期。

## 13. 上线门禁

公网灰度必须逐项给出证据，任一 P0 不满足即 No-Go：

- [ ] 所有 P0 issue 已关闭，无 Critical/High 漏洞；独立安全复核签字。
- [ ] 旧 DeepSeek/ModelScope token 已在平台撤销，生产凭证位于 Secret Manager。
- [ ] chat/session/admin 权限矩阵通过；跨用户/租户会话读取 0 成功；无固定默认线程。
- [ ] `/ingest`、`/evaluate` 不在公网 data plane；Swagger/OpenAPI 按环境关闭或鉴权。
- [ ] 请求长度、body、IP/用户/租户速率、并发、token 与日费用预算均可验证。
- [ ] 第三方模型数据流、允许数据类型、留存/删除和 PIA/DPIA 获批；PII 不会未经批准出站。
- [ ] 全新无缓存 runner 可离线、可重复执行全套测试；依赖锁定、SBOM、SCA、镜像扫描通过。
- [ ] 现有 8+1 注入用例保持通过，扩展红队集无已知攻击成功；引用校验无回归。
- [ ] staging 压测达到 P95/P99、成功率和费用目标；过载时稳定 429/503，不拖死 worker。
- [ ] 日志无问题/回答全文和密钥；request ID、审计、模型费用、safety、RAG 和基础设施指标齐全。
- [ ] 告警能通知到值班人；DeepSeek 中断、数据库/向量故障、密钥轮换、索引恢复和知识回滚均已演练。
- [ ] PostgreSQL/知识/向量备份恢复满足 RPO/RTO；最近恢复证据在 30 天内。
- [ ] 有灰度比例、停止条件、一键回滚、事故响应、数据删除和用户转人工方案。
- [ ] 业务/数据负责人确认知识版本和适用范围；PM、后端、安全、SRE、QA、合规共同 Go 签字。

## 14. 最终建议

团队应先按 W1–W3 把“谁能访问什么、数据去哪里、状态存在哪里、资源最多用多少”做成不可绕过的工程边界，再投入公网部署与性能优化。当前双重内容审核可以作为纵深防御的一层，但其默认与生成模型处于同一供应商故障域，且会让敏感数据重复外发；不能把它当作身份、隐私或高可用方案。

后端/安全/SRE 的首个联合验收场景应是：两个不同用户并发对话、攻击者遍历 thread ID、机器人突发请求、DeepSeek 超时、知识发布回滚和节点重启同时发生；系统必须做到不串话、不越权、不超预算、可降级、可审计、可恢复。达到这一点，项目才从“高分 Demo”进入“可控试点”。
