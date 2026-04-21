# Langfuse 接入指南

> 对象:陈洪印
> 目的:把 Dify Workflow 的每次对话 trace 发到 Langfuse,方便追查 LLM 调用/token/延迟
> 更新:2026-04-08

---

## 1. Langfuse 访问入口

- **Web UI**:http://localhost:3010(本机)/ http://<3090-IP>:3010
- **API Host**(Dify / SDK 填这个):`http://langfuse:3000`(容器网络内)
- 已 self-host 在 docker-compose 的 `langfuse` 服务,无需自己起

## 2. 登录 + 拿 Key

1. 浏览器打开 http://localhost:3010
2. 首次访问会让你注册账号(本地 self-host 任意邮箱即可)
3. 进入 project → Settings → API Keys → **Create new API keys**
4. 记下 `Public Key`(pk-lf-xxx) 和 `Secret Key`(sk-lf-xxx),**Secret 只显示一次**

> 当前邓晖已创建的 key 写在 `.env` 的 `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY`,
> LangGraph Server 已自动接入,不用再配。

## 3. Dify Workflow 接入(你要做的)

### 3.1 全局监控开关(推荐,一次配置全部生效)

Dify → 右上角头像 → **Settings** → **Monitoring** → Langfuse:

```
Public Key: <见 .env 的 LANGFUSE_PUBLIC_KEY,格式 pk-lf-xxxxxxxx>
Secret Key: <见 .env 的 LANGFUSE_SECRET_KEY,格式 sk-lf-xxxxxxxx>
Host:       http://langfuse:3000
```

> **⚠️ 不要把真实 key 粘到文档/代码里**,所有 key 以 `.env` 为准。
> 如果你在 Dify UI 需要填真实值,请从服务器 `.env` 读取或联系运维。

保存后 **对当前 workspace 所有 App 生效**,每次对话会自动 trace。

### 3.2 App 级监控(覆盖全局)

进入 v9.4 app → **监控(Monitoring)** tab → 选 Langfuse → 填同样 3 个字段 → 启用。

## 4. 验证是否打通

1. 在 Dify Webapp 或 Chatflow Debug 发一条消息:「PC017 余额」
2. 打开 Langfuse UI → **Traces**
3. 能看到一条新 trace,点进去展开树状结构:
   - Dify workflow 节点
   - LangGraph `/v1/agent/chat` 调用
   - 内部 `node:router / node:dispatcher / tool:execute / skill:billing_agent` 全部可见
4. 每个 span 有 input / output / latency / (如果是 LLM)token 数

## 5. 全链路追踪 ID(重要)

- Dify 侧 `conversation_id` 会通过 tool 参数 `{{conversation_id}}` 注入 LangGraph
- LangGraph 日志里所有行都带 `[rid=<conversation_id>]`
- Langfuse trace 的 `sessionId` 也会是这个 id
- **一条 Dify 对话的 conversation_id 在 Dify UI/LangGraph 日志/Langfuse trace 三处都一致**,可以互相跳

例:在 LangGraph 日志看到某次报错行:
```
[rid=smoke-test-1775640108] tools ERROR HTTP 500
```
拿 `smoke-test-1775640108` 去 Langfuse 搜 sessionId,或 Dify 历史对话里找,立刻定位到那次对话。

## 6. 常见问题

| 症状 | 排查 |
|---|---|
| Dify 保存 Langfuse 配置报连接失败 | Dify 容器必须能访问 `langfuse:3000`,确认两个容器在同一个 docker network |
| Langfuse UI 打不开 | `docker compose ps` 看 `langfuse` / `langfuse-db` 是否 Up |
| Trace 里看不到 LangGraph 内部节点 | 确认 `.env` 里 LANGFUSE_* 三个变量都设置,且 langgraph-server 启动日志有 "Langfuse client 已启用" |
| Trace 有 Dify 节点但没 LangGraph span | 确认 Dify 的 Agent Tool 里 `agent_chat` 参数 `conversation_id` 默认值是 `{{conversation_id}}` |

## 7. 联系人

- Langfuse/LangGraph/追踪方案问题:找邓晖
- Dify Workflow/节点编排问题:自己先试,搞不定再问
