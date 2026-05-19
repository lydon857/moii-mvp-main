# RAG Backend 迁移：Dify → LightRAG

> **现状**（2026-04-27）：MOII 用 Dify Knowledge Base（`rag.game` / `rag.faq` 工具），目录 `knowledge-base/{game,faq}/*.md` 是源数据，运营通过 Dify 后台手动 reimport。
>
> **目标**：将 KB backend 切到 [LightRAG](https://github.com/HKUDS/LightRAG)（向量 + 知识图谱双索引），由 ingest 脚本自动从 `knowledge-base/` 同步。

## 为什么迁

| 维度 | Dify KB（现状） | LightRAG（目标）|
|---|---|---|
| 部署 | 重（自带前端/后端/数据库）| 轻（Python 库 + 一个 vector DB + 一个 graph DB）|
| 检索 | 向量 / 关键词 / 混合三选一 | **向量召回 + 图遍历**双路召回，复杂多跳查询更准 |
| ingest | 手动 Web UI 上传 | 命令行/脚本批量 ingest |
| 经济模式无 embedding | RAG 全挂（`HTTP 400 "Default model not found"`） | 自带 embedding 选择灵活 |
| 数据可移植 | KB 内容存 Dify 数据库，迁出要导 | 文件系统 + DB，迁移容易 |
| 自定义 chunking | 受限于 Dify 配置 | 可代码层定制（按 frontmatter 切片等）|

迁移**不是为了换技术而换**，是为了：
1. 经济模式 KB 不挂（去年 v0.3.26 部署时 `rag.game/faq` 全 400 一周）
2. 大文档（rpg_games 819 行）chunking 后能保留语义边界（按 ## 标题切，每个游戏一段）
3. 元数据 filter 检索：`category=fps AND tier=primary` 这种结构化查询

## 现在能做什么（不依赖 LightRAG 真上线）

✅ **frontmatter 标准化**：所有 `knowledge-base/{game,faq}/*.md` 已加统一 YAML frontmatter
✅ **总索引** `knowledge-base/_INDEX.md` 列出所有文档 + 元信息
✅ **校验脚本** `scripts/check-kb-consistency.py` 跑一次，确保：
   - 每个文档 frontmatter 字段齐全
   - `_INDEX.md` 引用的文档都存在
   - `catalog.json` 引用的游戏在 game/ 文档中能找到至少一处提及

## 切换 backend 的代码改动点

### 入口：`apps/moii/tools/rag.py`

```python
# 现状（Dify）
async def _dify_retrieve(dataset_id, query, client) -> dict:
    data = await request_upstream(client, "POST", DIFY_API_BASE,
        f"/datasets/{dataset_id}/retrieve",
        headers={"Authorization": f"Bearer {DIFY_DATASET_API_KEY}"},
        json={"query": query, "retrieval_model": ...})
    chunks = [...]
    return {"chunks": chunks, "total": len(chunks)}
```

切 LightRAG 后：

```python
# 目标（LightRAG）
from lightrag import LightRAG, QueryParam

# 启动时初始化（每个 KB 一个 instance）
_lightrag_game = LightRAG(working_dir="./lightrag_data/game", ...)
_lightrag_faq  = LightRAG(working_dir="./lightrag_data/faq", ...)

async def _lightrag_retrieve(rag_instance, query) -> dict:
    result = await rag_instance.aquery(query, param=QueryParam(mode="hybrid"))
    chunks = [...]  # 解析 result 成 chunks 格式
    return {"chunks": chunks, "total": len(chunks)}
```

接口契约（chunks list）保持不变，上层 `_prefetch_context` 和 `_single_shot` 不动。

### env 切换

```bash
# .env / .env.production
RAG_BACKEND=dify       # 现在
# RAG_BACKEND=lightrag # 切换后

LIGHTRAG_DATA_DIR=/data/lightrag
LIGHTRAG_EMBEDDING_MODEL=bge-m3   # 经济模式可用本地 ollama 模型
```

`tools/rag.py` 启动时按 `RAG_BACKEND` env 选 backend。

## ingest 脚本（待写）

`scripts/ingest_lightrag.py`：

```python
"""把 knowledge-base/{game,faq}/*.md 同步到 LightRAG 索引。"""
import asyncio
from pathlib import Path
import frontmatter
from lightrag import LightRAG

async def ingest(kb_root: Path, lightrag_instance: LightRAG):
    for md in kb_root.rglob("*.md"):
        if md.name.startswith("_"):
            continue  # 跳过 _index/_INDEX/_template
        post = frontmatter.load(md)
        # 把 frontmatter 关键字段拼到内容头，让 LightRAG entity 抽取能用上
        header = (
            f"# {post.get('title', md.stem)}\n"
            f"category: {post.get('category', post.get('domain', ''))}\n"
            f"keywords: {', '.join(post.get('keywords', []))}\n\n"
        )
        await lightrag_instance.ainsert(header + post.content)
        print(f"  ingested {md.relative_to(kb_root.parent)}")

# 用法: python scripts/ingest_lightrag.py knowledge-base/game ./lightrag_data/game
```

待 LightRAG 真正上线时实现并跑一次。

## 切换路线图

| 阶段 | 时间 | 内容 |
|---|---|---|
| Phase 0（现在）| 已完成 | frontmatter 标准化 + 索引 + 校验 + 迁移文档（**不切 backend**）|
| Phase 1 | 半天 | `tools/rag.py` 加 `RAG_BACKEND` 分支；写 `_lightrag_retrieve` 占位 |
| Phase 2 | 1 天 | 部署 LightRAG（docker-compose 加 service）；写 ingest 脚本；本地小集 ingest 验证检索 |
| Phase 3 | 1 周 | 全量 ingest；线下对比 Dify vs LightRAG 召回精度；调优 chunking/embedding |
| Phase 4 | 1 天 | 灰度切流：开 `RAG_BACKEND=lightrag` 测试服跑一周；不行就切回 dify |
| Phase 5 | 半天 | 生产切流；Dify KB 数据保留作冷备 |

总时间：~10-12 工作日（含运营/调优）。

## 风险与回退

- **风险 1**：LightRAG 召回不如 Dify 在中文场景的成熟度
  - **缓解**：Phase 3 离线对比，量化精度差距；不行就 stay Dify
- **风险 2**：LightRAG 部署/运维成本（vector DB + graph DB 一对组件）
  - **缓解**：单机 docker-compose 起，不引入外部托管服务
- **回退**：env `RAG_BACKEND=dify` 一键切回，KB 数据双轨同步期间不丢

## 维护责任

- KB 内容（`knowledge-base/{game,faq}/*.md`）：**邓晖** + **运营**
- backend 代码（`tools/rag.py` / ingest 脚本）：**邓晖**
- LightRAG 部署调优：**陈洪印**（per project memory：LightRAG 主线已转他）

## 实际存储后端（2026-05-19 task #497 cleanup）

LightRAG 1.4.15 在 naive 模式下默认使用本地文件存储，**docker-compose 早期声明的
`VECTOR_STORAGE=PGVectorStorage` / `KV_STORAGE=PGKVStorage` /
`DOC_STATUS_STORAGE=PGDocStatusStorage` 这些 env 被忽略**（PR #122 验证发现，
`moii_rag` Postgres DB 始终空表）。

实际运行的存储后端（看 lightrag 容器启动日志的 `Storage Configuration` 段）：

| 类别 | 实际类 | 数据位置 |
|---|---|---|
| KV Storage | `JsonKVStorage` | `./volumes/lightrag/data/rag_storage/kv_store_*.json` |
| Vector Storage | `NanoVectorDBStorage` | `./volumes/lightrag/data/rag_storage/vdb_*.json` |
| Doc Status Storage | `JsonDocStatusStorage` | `./volumes/lightrag/data/rag_storage/kv_store_doc_status.json` |
| Graph Storage | `NetworkXStorage` | `./volumes/lightrag/data/rag_storage/graph_chunk_entity_relation.graphml` |

E4 cleanup 删除了：

- `docker-compose.yaml` lightrag service 里的 `POSTGRES_*` / `*_STORAGE` env 共 8 行
- `lightrag` 对 `db_postgres` 的 `depends_on`（实际无依赖）
- `postgres-init/03-create-moii-rag-db.sql`（建空 DB 的 init 脚本）

如未来切到 PG 后端（替换 NetworkXStorage 走真知识图谱 + pgvector 召回），按官方
[Storages 文档](https://github.com/HKUDS/LightRAG/blob/main/docs/rerank_integration.md)
重新声明 env，并重建 init 脚本 + DB。

---

**TL;DR**：当前 Dify 不动，先把 KB 内容标准化（已完成），LightRAG 切换是 1-2 周的独立工程，等陈洪印这边推。
