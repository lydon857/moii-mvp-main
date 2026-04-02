# LangGraph Server 优化点与扩展计划

> 基于 v9 当前实现 + Dify Knowledge API 官方文档

---

## 一、Dify 知识库对接优化

### 当前实现（tools.py `_dify_retrieve`）

```python
resp = await client.post(
    f"{DIFY_API_BASE}/datasets/{dataset_id}/retrieve",
    headers={"Authorization": f"Bearer {DIFY_DATASET_API_KEY}"},
    json={"query": query, "retrieval_model": {...}},
)
```

### 问题与优化

| # | 当前问题 | 优化方案 |
|---|---------|---------|
| 1 | `reranking_enable: True` 但未配置 reranking_model | 补全 `reranking_model` 或关闭 reranking |
| 2 | 缺少 `reranking_mode` 字段（官方文档要求 reranking 开启时必填） | 添加 `reranking_mode: "reranking_model"` |
| 3 | KB ID 硬编码在环境变量 | 启动时通过 `GET /datasets` 自动发现知识库 ID |
| 4 | 只提取 `content` 字段 | 同时提取 `document.name`（来源文档名）和 `score`，给 Agent 更多上下文 |
| 5 | 检索结果未缓存 | 相同 query 短期内缓存（TTL 60s），减少重复调用 |
| 6 | `hybrid_search` 未配置 weights | 添加 `weights` 配置优化混合搜索比例 |

### 优化后的检索配置

```python
retrieval_model = {
    "search_method": "hybrid_search",
    "reranking_enable": True,
    "reranking_mode": "reranking_model",
    "reranking_model": {
        "reranking_provider_name": "langgenius/ollama/ollama",  # 使用本地模型
        "reranking_model_name": "qwen2.5:7b",
    },
    "top_k": 5,
    "score_threshold_enabled": True,
    "score_threshold": 0.4,
    "weights": {
        "weight_type": "customized",
        "vector_setting": {
            "vector_weight": 0.7,
            "embedding_provider_name": "langgenius/ollama/ollama",
            "embedding_model_name": "qwen2.5:7b",
        },
        "keyword_setting": {
            "keyword_weight": 0.3,
        },
    },
}
```

### 知识库自动发现

```python
# 启动时自动获取知识库 ID，不再依赖环境变量硬编码
async def discover_datasets():
    resp = await client.get(
        f"{DIFY_API_BASE}/datasets",
        headers={"Authorization": f"Bearer {DIFY_DATASET_API_KEY}"},
        params={"limit": 100},
    )
    datasets = resp.json()["data"]
    kb_map = {}
    for ds in datasets:
        name = ds["name"].lower()
        if "游戏" in name or "game" in name:
            kb_map["game"] = ds["id"]
        elif "faq" in name or "电竞" in name:
            kb_map["faq"] = ds["id"]
    return kb_map
```

---

## 二、LangGraph Server 整体优化点

### A. 性能优化

| # | 优化点 | 当前 | 优化后 | 影响 |
|---|--------|------|--------|------|
| 1 | LLM 调用次数 | router→planner→executor→responder 每步都调 LLM | router 用规则引擎，简单意图不走 planner | 响应速度 ×2 |
| 2 | RAG 检索缓存 | 无缓存，每次都查 | LRU 缓存 + 60s TTL | 相同问题秒回 |
| 3 | 工具调用并行 | planner 输出的无依赖步骤串行执行 | asyncio.gather 并行执行 | 多工具场景快 50% |
| 4 | 模型路由 | 所有节点用同一模型 | 简单任务用 Ollama，复杂任务用 DeepSeek | 降本 + 降延迟 |

### B. 功能扩展

| # | 扩展点 | 说明 | 优先级 |
|---|--------|------|--------|
| 1 | 对话历史持久化 | 当前 conversation 在内存中，重启丢失 | P0 |
| 2 | 多轮上下文窗口管理 | 超过 N 轮自动摘要压缩 | P1 |
| 3 | 团购核销 Agent | 新增 coupon Agent + 3 个工具（verify/redeem/history） | P1 |
| 4 | 充值下单 Agent | 新增 recharge Agent + 支付链接生成 | P1 |
| 5 | 留言反馈 Agent | 新增 feedback Agent + 分类上报 | P2 |
| 6 | 主动推送 | 余额低/通宵时段 → 主动推荐（WebSocket） | P2 |
| 7 | A/B 测试框架 | 不同 prompt/模型/检索策略对比 | P2 |

### C. 可靠性

| # | 问题 | 方案 |
|---|------|------|
| 1 | 单点 LLM 故障 | DeepSeek 挂了 → 自动切 Ollama，反之亦然 |
| 2 | 工具调用超时 | 当前 10s 硬超时 → 改为可配置 + 重试 1 次 |
| 3 | 知识库不可用 | RAG 检索失败 → 降级为 LLM 自身知识回答 |
| 4 | 状态一致性 | card_id 跨轮丢失 → PostgreSQL 持久化 conversation state |

---

## 三、架构演进路线

```
v9（当前）                    v10（下一步）                 v11（远期）
┌─────────────┐            ┌─────────────┐            ┌─────────────┐
│ Dify 入口    │            │ Dify 入口    │            │ 独立入口     │
│ + LangGraph │            │ + LangGraph │            │ (无 Dify)   │
│   5 Agent   │            │   7 Agent   │            │  10+ Agent  │
│   4 Mock API│   ───→     │   真实8圈API │   ───→     │  全真实API  │
│   Dify RAG  │            │   Dify RAG  │            │  自建向量库  │
│   DeepSeek  │            │   DS + Ollama│            │  多模型路由  │
└─────────────┘            └─────────────┘            └─────────────┘

v10 关键变化：
- billing: Mock → 真实 8 圈（已完成 ✅）
- +coupon Agent: 团购核销
- +recharge Agent: 充值下单
- 对话持久化: PostgreSQL
- RAG 优化: hybrid_search + reranking

v11 关键变化：
- 脱离 Dify，LangGraph 完全自主
- 自建向量库（pgvector 或 Qdrant）
- 多模型路由（按任务复杂度选模型）
- WebSocket 主动推送
```

---

## 四、当前需要立即做的

| 优先级 | 事项 | 估时 |
|--------|------|------|
| **P0** | 修复 `_dify_retrieve` 的 reranking 配置 | 10min |
| **P0** | 知识库自动发现（不再硬编码 KB ID） | 30min |
| **P0** | 对话历史 PostgreSQL 持久化 | 2h |
| P1 | RAG 检索结果缓存（LRU + TTL） | 30min |
| P1 | 无依赖工具步骤并行执行 | 1h |
| P1 | 团购核销 Agent 骨架 | 2h |
| P2 | 多轮上下文压缩 | 2h |
| P2 | 模型智能路由 | 2h |
