# GovKnowledge Agent 开发者指南

本文面向需要安装、运行、测试或继续开发项目的工程人员。面向客户和面试官的项目说明见 [README.md](README.md)。文档状态快照为 2026-07-22，当前自动化测试基线为 93 项。

## 1. 环境要求

- Python 3.11+
- Windows、Linux 或 macOS
- 可访问 Hugging Face 模型仓库，或已缓存所需本地模型
- DeepSeek OpenAI-compatible API Key

主要依赖由 `pyproject.toml` 管理：FastAPI、LangChain、LangGraph、Chroma、sentence-transformers、Pydantic Settings 和 pytest。

## 2. 安装

建议使用独立虚拟环境：

```bash
python -m venv .venv
```

Windows PowerShell：

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
python -m pip install -e ".[test]"
```

Linux / macOS：

```bash
source .venv/bin/activate
python -m pip install -U pip
python -m pip install -e ".[test]"
```

ModelScope 全量数据转换属于可选能力：

```bash
python -m pip install -e ".[data]"
```

## 3. 配置环境变量

复制示例配置：

```powershell
Copy-Item .env.example .env
```

至少配置：

```ini
DEEPSEEK_API_KEY=<your-api-key>
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-v4-flash
SAFETY_REVIEW_MODEL=
```

`SAFETY_REVIEW_MODEL` 留空时复用生成模型名称，但内容安全审核仍使用独立客户端实例和独立审核提示。真实系统建议使用独立审核模型或服务。

不要把 `.env`、明文 Token、API Key、Cookie 或真实问答内容提交到版本库。任何曾经出现在聊天、截图或日志中的密钥都应在交付前轮换。

## 4. 配置认证用户

业务 API 默认失败关闭。`AUTH_PRINCIPALS_JSON=[]` 时，受保护接口返回 `503 Authentication unavailable`。

先为每个用户生成高熵 Token 和 SHA-256 摘要：

```bash
python -c "import hashlib,secrets; t=secrets.token_urlsafe(32); print('token:',t); print('sha256:',hashlib.sha256(t.encode()).hexdigest())"
```

明文 Token 只交给用户，服务端 `.env` 只保存摘要。示例：

```ini
AUTH_PRINCIPALS_JSON=[{"user_id":"staff-01","tenant_id":"department-a","role":"staff","token_sha256":"<64位小写十六进制摘要>"},{"user_id":"kb-admin-01","tenant_id":"department-a","role":"knowledge_admin","token_sha256":"<64位小写十六进制摘要>"}]
AUTH_DB_PATH=./data/access.db
```

可用角色：`citizen`、`staff`、`knowledge_admin`、`auditor`、`system_admin`。完整矩阵见 [docs/AUTHORIZATION.md](docs/AUTHORIZATION.md)。

## 5. 启动服务

```bash
python -m uvicorn app.main:app --reload
```

默认入口：

- Web UI：`http://localhost:8000`
- Swagger：`http://localhost:8000/docs`
- 健康检查：`http://localhost:8000/healthz`

Web UI 中输入 Bearer Token 后即可创建会话。Token 只保存在当前页面内存，不写入 `localStorage`。

## 6. 初始化知识库

入库接口仅允许 `knowledge_admin`：

```bash
curl -X POST http://localhost:8000/api/v1/ingest \
  -H "Authorization: Bearer <knowledge-admin-token>"
```

首次运行会下载中文 Embedding 和 Reranker 模型，耗时取决于网络和本地缓存。重复执行入库使用内容哈希去重，不应重复增加相同 chunk。

默认路径：

- 示例知识文档：`docs/source/`
- Chroma：`data/chroma/`
- 会话归属与审计元数据：`data/access.db`

## 7. 调用问答 API

### 创建新会话

新会话不接受客户端指定 ID，服务端返回 32 位随机 `thread_id`：

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Authorization: Bearer <citizen-or-staff-token>" \
  -H "Content-Type: application/json" \
  -d '{"question":"办理营业执照需要哪些材料？","category":"market_supervision"}'
```

响应示例：

```json
{
  "thread_id": "0123456789abcdef0123456789abcdef",
  "answer": "……",
  "status": "grounded",
  "citations": [
    {
      "doc_id": "example-doc",
      "chunk_id": "example-doc-0000",
      "title": "示例文档"
    }
  ],
  "trace": {
    "retrieved_count": 10,
    "reranked_count": 4,
    "attempt_count": 0,
    "latency_ms": 1200
  }
}
```

### 继续会话

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Authorization: Bearer <same-user-token>" \
  -H "Content-Type: application/json" \
  -d '{"thread_id":"<server-returned-thread-id>","question":"那办理周期多久？"}'
```

只有会话所有者能够续写。`auditor` 和 `system_admin` 即使具有只读权限，也不能向用户会话追加消息。

## 8. API 权限表

| 方法 | 路径 | 权限 |
|---|---|---|
| GET | `/healthz` | 公开最小健康检查 |
| POST | `/api/v1/chat` | `chat:use` + 会话所有权 |
| GET | `/api/v1/sessions/{thread_id}` | 本人、本租户审计只读或系统只读 |
| GET | `/api/v1/documents` | `documents:read` |
| POST | `/api/v1/ingest` | `knowledge:ingest` |
| POST | `/api/v1/evaluate` | `evaluation:run` |
| GET | `/api/v1/audit/events` | 本租户或全局审计只读 |

未认证返回 401，已认证但无接口权限返回 403，无权访问具体会话统一返回 404。

## 9. LangGraph 执行逻辑

图的主要节点包括：

1. 路由和多轮问题改写；
2. 调用知识库检索工具；
3. 检索候选重排；
4. 用户输入与知识片段联合安全审核；
5. 证据充分性判断；
6. 带引用答案生成；
7. 独立输出安全审核；
8. 引用合法性校验；
9. 最多一次生成重试；
10. 安全拒答或证据不足拒答。

LangGraph 当前使用 `MemorySaver`。会话归属保存在 SQLite，但图状态仍是单进程内存状态；多 Worker 或服务重启后的会话一致性不是当前原型的能力。

## 10. 数据管线

### 示例 Markdown 文档

Loader 从 `docs/source/` 读取 Markdown，Splitter 使用递归切分并生成：

- `doc_id`
- `chunk_id`
- `category`
- `content_hash`
- `title`
- `content`

### ModelScope 政务问答数据

原始数据只作为候选语料。准备统一 JSONL：

```bash
python -m scripts.prepare_modelscope_dataset <问答数据目录> \
  data/processed/modelscope_qa.jsonl \
  --sample-output data/processed/modelscope_qa_sample_300.jsonl
```

执行数据质量审计、筛选 grounding 候选和生成报告：

```bash
python -m scripts.audit_modelscope_dataset \
  data/processed/modelscope_qa.jsonl \
  data/processed/modelscope_qa_audited.jsonl \
  data/processed/modelscope_grounding_candidates_150.jsonl \
  reports/modelscope_data_audit.json \
  --eval-output data/eval/modelscope_pipeline_smoke.jsonl \
  --limit 150
```

将候选导出为可入库 Markdown 文档：

```bash
python -m scripts.export_grounding_documents \
  data/processed/modelscope_grounding_candidates_150.jsonl \
  docs/modelscope_candidates
```

具体来源、许可、信任级别和已知异常见 [docs/DATASET_SOURCE.md](docs/DATASET_SOURCE.md)。未经业务专家逐条核验的数据不能标记为正式政策事实。

## 11. 测试与评测

### 全量测试

```bash
python -m pytest -q
```

当前基线：**93 passed**。

GitHub Actions 默认运行其中 87 项不依赖本地模型缓存的确定性测试；`tests/test_ingest.py` 的 6 项 Embedding / Chroma 集成测试在已缓存模型的本地环境单独运行，避免 CI 每次重复下载大模型文件。

若 Hugging Face 模型已经缓存，可在 Windows PowerShell 使用离线模式运行模型相关测试：

```powershell
$env:HF_HUB_OFFLINE="1"
$env:TRANSFORMERS_OFFLINE="1"
python -m pytest -q tests/test_ingest.py
```

### 角色权限测试

```bash
python -m pytest -q tests/test_role_permissions.py
```

覆盖五角色接口矩阵、匿名 401、权限 403、对象 404、跨租户审计和“被拒绝时昂贵服务调用次数为 0”。

### 提示注入回归

```bash
python scripts/run_prompt_injection_eval.py
```

### 100 条回答 Reviewer

```bash
python scripts/run_answer_review.py --help
```

Reviewer 结果用于定位闭集一致性、引用和完整性问题，不应解释为真实政策正确率或独立泛化性能。

### 覆盖率

```bash
python -m pytest tests/test_authorization.py tests/test_api.py tests/test_role_permissions.py \
  --cov=app.security --cov=app.api --cov-report=term-missing
```

## 12. 项目结构

```text
app/
├── api/          FastAPI 路由：chat、session、documents、ingest、evaluate、audit
├── graph/        LangGraph State、节点、条件路由和工具
├── rag/          Loader、Splitter、Embedding、Chroma、Reranker
├── schemas/      Pydantic 请求与响应模型
├── security/     双重内容审核、Bearer 认证、RBAC、会话归属和审计
└── services/     问答、入库和评测服务

data/
├── eval/         基线、多轮和提示注入评测集
├── processed/    数据转换与审计产物
└── security/     隔离的恶意知识库测试数据

docs/
├── source/       示例知识文档
├── AUTHORIZATION.md
└── DATASET_SOURCE.md

reports/          自动评测、Reviewer、安全审查和生产化核查报告
scripts/          数据准备、审计、导出和评测脚本
tests/            单元、集成、安全、权限和数据质量测试
web/              无构建依赖的演示 UI
```

## 13. 常见问题

### API 返回 503 Authentication unavailable

`AUTH_PRINCIPALS_JSON` 为空或格式错误。确认 JSON 是单行、角色名称合法、摘要为 64 位小写十六进制字符串。

### API 返回 401

检查 `Authorization: Bearer <token>`，确保传入的是生成时的明文 Token，而不是 SHA-256 摘要。

### API 返回 403

身份有效，但角色没有接口权限。例如 `staff` 不能入库，`auditor` 不能发起问答。

### 会话返回 404

会话不存在，或当前用户无对象级读取/写入权限。系统故意使用相同响应，避免泄露对象是否存在。

### Embedding / Reranker 下载失败

确认网络可访问 Hugging Face，或预先缓存 `BAAI/bge-small-zh-v1.5` 和 `BAAI/bge-reranker-base`。不要在模型未缓存时开启离线模式。

### 回答总是 error

检查 DeepSeek Key、Base URL、模型名称和网络；客户端只会收到通用错误，详细异常应在受控服务日志中排查。

## 14. 开发边界

当前实现适合本地单机原型，不应直接扩容或公开上线。生产改造至少包括：OIDC/MFA、短期令牌、PostgreSQL RLS、持久化 Checkpointer、租户级向量索引、知识版本发布与回滚、限流配额、结构化监控、独立 WORM 审计和盲测业务验收。

详细计划见：

- [RAG / Agent 生产化核查](reports/team_launch/02_rag_agent_engineer.md)
- [后端、安全与 SRE 历史核查](reports/team_launch/03_backend_security_sre.md)（认证、固定默认会话和会话 IDOR 等 P0 已被后续改造修复）
- [业务、QA 与合规核查](reports/team_launch/04_business_qa_compliance.md)
- [联合执行计划](reports/team_launch/05_integrated_launch_plan.md)
