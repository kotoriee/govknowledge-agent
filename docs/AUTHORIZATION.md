# 用户权限与会话隔离

当前 Demo 已启用默认拒绝的 Bearer Token 认证、显式 RBAC、服务端会话归属、租户级审计读取和追加式审计日志。除 `/`、`/healthz` 和 OpenAPI 页面外，业务 API 均需要认证。

## 角色矩阵

| 能力 | citizen | staff | knowledge_admin | auditor | system_admin |
|---|---:|---:|---:|---:|---:|
| 发起问答、续写本人会话 | 是 | 是 | 是 | 否 | 否 |
| 读取本人会话 | 是 | 是 | 是 | 否 | 否 |
| 查看文档元数据 | 否 | 是 | 是 | 是 | 是 |
| 触发知识入库 | 否 | 否 | 是 | 否 | 否 |
| 读取本租户会话 | 否 | 否 | 否 | 只读 | 否 |
| 读取本租户审计 | 否 | 否 | 否 | 只读 | 否 |
| 运行系统评测 | 否 | 否 | 否 | 否 | 是 |
| 跨租户读取会话/审计 | 否 | 否 | 否 | 否 | 只读 |

权限采用显式集合，不使用“角色越大自动继承全部权限”。例如 `system_admin` 可以运行评测和读取审计，但不能写入普通用户会话；`auditor` 只能读取本租户，不能问答、入库或运行评测。

## 配置用户

API Token 必须是至少 32 字节的高熵随机值。服务端配置只保存 SHA-256 摘要，不保存明文 Token。可在本地生成一对 Token 和摘要：

```bash
python -c "import hashlib,secrets; t=secrets.token_urlsafe(32); print('token:',t); print('sha256:',hashlib.sha256(t.encode()).hexdigest())"
```

把摘要写入 `.env`。JSON 必须为单行：

```ini
AUTH_PRINCIPALS_JSON=[{"user_id":"staff-01","tenant_id":"department-a","role":"staff","token_sha256":"<64位小写十六进制摘要>"}]
AUTH_DB_PATH=./data/access.db
```

令牌明文只交给对应用户，通过密码管理器或正式密钥系统分发，不要提交到 Git、日志、截图或聊天记录。配置为空或格式错误时，受保护接口会失败关闭。

## 调用方式

新会话不接受客户端指定 ID，由服务端生成并在响应的 `thread_id` 返回：

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"question":"办理营业执照需要哪些材料？"}'
```

续问时携带服务端返回的 32 位 `thread_id`。服务端同时检查租户和所有者；猜到他人的 ID 仍会得到统一的 404，不能读取或污染会话。

## 审计

`GET /api/v1/audit/events?limit=50` 仅允许 `auditor` 和 `system_admin`。审计记录包含操作者、租户、角色、动作、资源 ID、结果和 UTC 时间，不记录 Token、问题正文、回答正文或知识全文。SQLite 触发器禁止更新和删除审计事件。

## 生产边界

这是一套完整的本地 Demo 权限闭环，不等同于生产 IAM。正式上线前仍需：

- 用 OIDC/OAuth2、短期令牌、MFA、撤销机制替换静态 API Token；
- 用 PostgreSQL/RLS 和持久 LangGraph checkpointer 替换本地 SQLite/MemorySaver；
- 若不同租户使用不同知识，给文档、chunk、缓存和向量索引增加强制租户过滤或独立 collection；当前知识库是所有已授权用户共享的公开政务知识；
- 把审计写入独立账户/WORM 存储，并接入告警、留存和备份恢复；
- 增加用户/租户限流、费用配额、账号生命周期和 break-glass 双人审批。

## 角色权限自动化测试

可执行用例位于 `tests/test_role_permissions.py`，覆盖以下验收场景：

| 测试组 | 核心断言 |
|---|---|
| 精确权限集合 | 五个角色的权限必须与矩阵完全一致，禁止隐式继承或意外扩权 |
| 角色 × 接口 | 分别验证 chat、documents、ingest、evaluate、audit 的 200/403 |
| 匿名访问 | 所有业务接口和会话接口均返回 401 |
| 会话所有者 | 本人可读、可续问 |
| 同租户非所有者 | 即使是 staff 或 knowledge_admin，也不能读取或污染他人会话，统一 404 |
| 本租户 auditor | 可只读会话和审计，不可写会话或触发控制面操作 |
| 跨租户 auditor | 不能确认会话是否存在，审计结果不包含其他租户事件 |
| system_admin | 可跨租户只读会话、运行评测和读取审计，但不能写用户会话 |
| 控制面纵深防御 | 403 时 `run_ingest`、`run_evaluation` 等昂贵函数调用次数必须为 0 |

运行角色测试：

```bash
pytest -q tests/test_role_permissions.py
```
