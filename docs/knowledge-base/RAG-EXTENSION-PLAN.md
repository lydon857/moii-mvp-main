# 其他类目接入 RAG 设计

> 目前 LangGraph 只挂了 2 个 RAG 工具：`rag.game` / `rag.faq`。
> `knowledge-base/` 下还有 7 个目录有内容但**没接 RAG**：
> - `billing/` `menu/` `stores/` `troubleshooting/` `operations/` `promotions/` `coupon/`
>
> 这些目前用别的方式（API 调用 / skill prompt 兜底 / 完全没用），本文档列出哪些**值得接 RAG**、哪些**不该接**，并给出接入 plan。

## 决策矩阵

| 类目 | 内容性质 | 当前接入方式 | 接 RAG 收益 | 决定 |
|---|---|---|---|---|
| **billing** | 计费规则 / 会员权益 | skill prompt 硬编码部分规则 | ⭐⭐⭐ 用户问"金卡怎么升"等规则类问题，RAG 比硬编码灵活 | ✅ **接** |
| **troubleshooting** | 故障排查指南 | skill prompt 简介 + 工单系统 | ⭐⭐⭐ 用户问"电脑卡了"等问题描述，RAG 召回排查步骤 | ✅ **接** |
| **stores** | 门店元数据（地址/wifi/营业时间）| 部分硬编码到 .env 部署变量 | ⭐⭐ 用户跨店问"XX 店在哪"少；本店信息 .env 已够 | ⚠️ **暂不接**，看跨店问询频率 |
| **operations** | 业务能力矩阵 / 操作指南 | 没用 | ⭐⭐ 偏内部参考，对 AI 助手价值有限 | ⚠️ **暂不接**，纯文档归档 |
| **promotions** | 活动详情 | 没用（faq/activities 有部分） | ⭐ 已被 faq/activities 覆盖 80%；除非要分类目 | ❌ **不接**，整合进 faq/ |
| **coupon** | 团购核销规则 | 没用（faq/coupon_redeem 有部分） | ⭐ 同上 | ❌ **不接**，整合进 faq/ |
| **menu** | 餐饮菜单 | api-server-menu 实时数据 | ❌ 实时商品/价格走 API，文档形式不准 | ❌ **不接**，菜单类问询走 food.list 工具 |

## 接入 plan（仅 billing + troubleshooting）

### 1. billing 接入 RAG

**步骤**：

1. **整理 billing/ 内容**：把 `billing/_template.md` 替换成实际内容（`billing/billing_rules.md` 已有）。
   - 收费标准（参考 faq/pricing.md，避免重复用引用而非复制）
   - 会员等级规则（金卡/银卡/钻石卡 升级条件）
   - 充值套餐（参考 faq/recharge_guide.md）
   - 退款 / 转赠规则
   - 时长扣费明细

2. **建 Dify KB**：登录 Dify 后台 → 知识库 → 创建 → 上传 `knowledge-base/billing/*.md` → 配置经济模式（keyword_search）→ 拷 KB ID。

3. **代码改动**：
   ```python
   # core/config.py
   DIFY_BILLING_KB_ID = os.getenv("DIFY_BILLING_KB_ID", "")
   ```
   ```python
   # apps/moii/tools/rag.py
   @register_tool("rag.billing", description="从计费/会员规则知识库检索", required_args=["query"])
   async def rag_billing(args, client) -> dict:
       return await _dify_retrieve(DIFY_BILLING_KB_ID, args["query"], client)
   ```
   ```python
   # apps/moii/skills/billing/tools.json — 加一条 rag.billing
   ```

4. **skill.md 改造**：billing/skill.md 改为"规则类查 rag.billing，交易类调 billing.* 工具"分流。

5. **运营动作**：每次更新 billing 规则 → 改仓库 .md → reimport Dify KB。

**预期效果**：
- 用户问"金卡用户充值送多少" → rag.billing 命中 → LLM 给准确数字
- 用户问"我能不能转账给朋友" → rag.billing 给规则
- 之前 skill.md 硬写的"会员卡办理走前台"等兜底语保留（KB 兜底）

### 2. troubleshooting 接入 RAG

**步骤**：

1. **整理内容**：`troubleshooting/standard_faults.md` (506 行) + `troubleshooting/troubleshooting_guide.md` (338 行) 已有。
   - 按故障类型重组：硬件类（蓝屏/死机/无信号）/ 软件类（游戏崩溃/网络断）/ 外设类（鼠标键盘）
   - 每条 Q&A 含：现象描述 / AI 自查步骤 / 转人工条件

2. **建 Dify KB**：同 billing。

3. **代码改动**：
   ```python
   DIFY_TROUBLESHOOT_KB_ID = os.getenv("DIFY_TROUBLESHOOT_KB_ID", "")
   ```
   ```python
   @register_tool("rag.trouble", ...)
   async def rag_trouble(args, client) -> dict:
       return await _dify_retrieve(DIFY_TROUBLESHOOT_KB_ID, args["query"], client)
   ```

4. **skill.md 改造**：fault skill 在工具调用顺序里**先调 rag.trouble**（自查指引），找不到才走 maintenance 报障。

**预期效果**：
- 用户说"电脑卡得不行" → rag.trouble 召回 "卡顿排查 4 步"（关后台/重启/换区/上报）→ AI 引导用户先自助
- 真坏机走 `maintenance.report_issue` 工具开工单

## LightRAG 阶段统一处理

迁 LightRAG 时（见 MIGRATION-LIGHTRAG.md）：
- 每个类目一个 LightRAG instance
- ingest 脚本批处理：`python scripts/ingest_lightrag.py --kb game,faq,billing,trouble`
- 一个 backend 一份代码（不再每个类目重复写 `_dify_retrieve` wrapper）

## 不接 RAG 的几条的备选方案

- **stores**：保持 .env `UPSTREAM_AUTH_USERNAME` (=site_id) 部署粒度，跨店问询通过 admin 系统转发
- **operations**：纯内部文档，不进 RAG
- **promotions / coupon**：内容合并进 `faq/activities.md` / `faq/coupon_redeem.md`，删除独立目录
- **menu**：实时数据靠 `food.categories` / `food.list` 工具，文档不接 RAG

## 时间估算

| 任务 | 工作量 |
|---|---|
| billing 内容补全 + KB 上线 + 代码加 rag.billing | 1 天（运营 + 开发各半天）|
| troubleshooting 内容整理 + KB 上线 + 代码加 rag.trouble | 1 天 |
| skill 调用顺序改造 | 半天 |
| 整合 promotions/coupon 进 faq/，删独立目录 | 半天 |
| 总计 | ~3 天 |

## 验收

```bash
# 接入后能跑：
python3 scripts/check-kb-consistency.py   # 多 2 个 KB 通过校验
curl ... rag.billing query="金卡升级条件"   # 命中返 chunks
curl ... rag.trouble query="电脑蓝屏"      # 命中返排查步骤
```

跑完 chat smoke：
- "金卡怎么升级" → AI 给具体规则（不再硬编兜底）
- "电脑卡了" → AI 给自查步骤 + 兜底报障流程
