# T1 health 维度隐私设计 doc

> **状态**：v1 草案，2026-05-12 邓晖出
> **触发**：PR #96 reviewer @feiyu9090 5-11 07:25 必修 — health 维度涉敏感个人信息，落代码前先出隐私设计 doc
> **法律基础**：PIPL（中国《个人信息保护法》）第 28 / 47 / 48 条 + GDPR Art.9（特殊类别个人数据）
> **关联 PR**：#96 T1 demographics + health 维度（落代码前 link 本 doc 进 PR body）

---

## 一、问题陈述

T1 (#96) 计划新增 9 个 `MemoryKey`，其中 5 个属 **PIPL 敏感个人信息 / GDPR 特殊类别**：

| Key | 维度 | 敏感性判断 |
|---|---|---|
| `HEIGHT_CM` | health | ✅ PIPL 第 28 条「健康生理信息」 / GDPR Art.9(1) 健康数据 |
| `WEIGHT_KG` | health | ✅ 同上 |
| `BODY_FAT_PCT` | health | ✅ 同上 |
| `HEALTH_TAGS` | health | ✅ 同上，含疾病/过敏/慢性病等 |
| `DIETARY_PREF` | health | ⚠️ 含医嘱型饮食（糖尿病、肾病低蛋白）算健康相关；纯偏好（素食、无辣）算一般个人信息 |

其余 4 个 demographics (`SEX / AGE_RANGE / ACCOUNT_LEVEL / AREA_NAME`) 不涉敏感类目，按普通个人信息处理。

**未做隐私设计直接落库**的风险：
1. 日志 / Langfuse trace 把 LLM prompt 含明文 weight/health_tags 推到 SaaS，构成跨境传输 + 第三方共享
2. dispatcher 路径里 `state["user_facts"]` 透传给所有节点，任何 LLM 调用都可能复读
3. 无 opt-in → 用户首次进店未授权就被采集，第 17 条「告知同意」违反
4. 无删除 API → 用户行使删除权时无技术兜底（PIPL 第 47 条）

---

## 二、合规策略四要素

### (a) opt-in 同意采集流程

**触发点**：用户首次进入 health 维度采集场景时（不在 user.init 默认拉），由 chatmoii 端弹卡确认。

**实现**：
```
chatmoii UI:
  [对话框]"小墨想了解你的身高/体重/口味偏好，帮你推荐更合适的食物。这些信息属敏感数据，仅本店服务器存储，不上传任何第三方。"
  [确认] → 调 api-server-user PUT /users/{paper_id}/consent { scope: "health", granted: true, ts: now }
  [拒绝] → 调同接口 granted: false，后续所有 health key 写入被阻止

api-server-memory:
  - 写 health key 前必查 user_consent 表，scope=health 且 granted=true 才接受
  - users 表加列：health_consent_at TIMESTAMP（NULL=未授权）

数据库迁移：
  CREATE TABLE user_consent (
      id BIGSERIAL PRIMARY KEY,
      paper_id VARCHAR(128) NOT NULL,
      scope VARCHAR(32) NOT NULL,      -- 'health' / 'precise_location' / etc.
      granted BOOLEAN NOT NULL,
      granted_at TIMESTAMP DEFAULT NOW(),
      revoked_at TIMESTAMP,
      ip_at_grant INET,
      app_version VARCHAR(32),
      UNIQUE (paper_id, scope, granted_at)
  );
  CREATE INDEX idx_consent_paper_scope ON user_consent(paper_id, scope, granted) WHERE revoked_at IS NULL;
```

**重新授权时机**：每 12 个月过期需重新确认；或用户在「我的-隐私设置」主动撤销 → 触发整库 health 维度物理删除。

**单元测试**（必落）：
- `test_health_write_blocked_without_consent`：未授权时写 health key 返 403
- `test_consent_revoke_purges_health_facts`：撤销同时 DELETE 整库

### (b) memory_facts 字段级脱敏 / 加密存储

**threat model**：
- 数据库被 SQL injection 或物理盘窃取 → attacker 拿到 dump 文件
- 应用层日志意外打 raw row → log 文件含明文
- 备份未加密 → 备份介质泄露

**存储层加密**：

**方案 A（推荐）**：app 层 AES-256-GCM，密钥来自 env，DB 存 base64(ciphertext|nonce|tag)
```python
# api-server/apps/memory/crypto.py
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import os, base64

_KEY = base64.b64decode(os.environ["HEALTH_FACT_AES_KEY"])  # 32B from .env
_AAD = b"moii.memory_facts.v1"  # additional auth data, 防同环境 key 复用

def encrypt(plaintext: str) -> str:
    nonce = os.urandom(12)
    ct = AESGCM(_KEY).encrypt(nonce, plaintext.encode(), _AAD)
    return base64.b64encode(nonce + ct).decode()

def decrypt(blob: str) -> str:
    raw = base64.b64decode(blob)
    nonce, ct = raw[:12], raw[12:]
    return AESGCM(_KEY).decrypt(nonce, ct, _AAD).decode()
```

`memory_facts` schema 加 `is_encrypted BOOLEAN NOT NULL DEFAULT FALSE`：
- 写 health key：value 写 encrypt(raw)，is_encrypted=true
- 读：app 层根据 is_encrypted 自动解密
- demographics key：is_encrypted=false，直存

**密钥管理**：
- 部署 install 脚本生成 `HEALTH_FACT_AES_KEY=$(openssl rand -base64 32)` 写入 `.env`
- `.env` 已在 `.gitignore`，不入 git
- 生产 rotate 走 dual-key 模式（旧 key 仍能解，新 key 新写）—— W3+ 实现，W1 单 key 简化

**方案 B（备选，不推荐）**：PostgreSQL pgcrypto 行级加密
- 性能 + 索引复杂；先用 app 层

**为什么不上 client-side encryption**：MOII 服务端要在 RAG/dispatcher 里读 health facts 做推荐，端到端加密反而打死业务。我们的边界是「服务端可读，外存/日志/第三方不可读」。

### (c) 日志 / trace / dispatcher 透传规避

**三道闸**：

**闸 1 — Logger 过滤器**：
所有 `logger.info/debug/warning` 在敏感字段 key 命中时自动脱敏。
```python
# core/log_sanitizer.py
_SENSITIVE_KEYS = {"HEIGHT_CM", "WEIGHT_KG", "BODY_FAT_PCT", "HEALTH_TAGS", "DIETARY_PREF"}

class SensitiveFilter(logging.Filter):
    def filter(_, record):
        if record.args and isinstance(record.args, dict):
            record.args = {k: ("***" if k in _SENSITIVE_KEYS else v) for k, v in record.args.items()}
        # 也扫 msg 模板里的 key 字面量
        for k in _SENSITIVE_KEYS:
            if k.lower() in record.msg.lower():
                record.msg = re.sub(rf"{k.lower()}=[^\s,]+", f"{k.lower()}=***", record.msg, flags=re.I)
        return True

# main.py 启动时挂全局 logger
logging.getLogger().addFilter(SensitiveFilter())
```

单测：`test_log_redact_health`，跑一个 info("user height_cm=175") 后断言 caplog 输出含 `***` 不含 `175`。

**闸 2 — Langfuse trace 规避**：
- `dispatcher.py` 写入 langfuse span 的 `inputs` / `outputs` 前过 sanitizer
- 现有 `core.tracing.set_request_output` 加一层封装：
```python
# core/tracing.py
def set_request_output(output, *, scrub_health=True):
    if scrub_health:
        output = _scrub_health_keys(output)
    _span_var.get().set_output(output)
```

更稳的兜底：langfuse 整库不写 health 维度，仅写 `health_used=True/False` 布尔，演示需要时单独 query 本地 DB。

**闸 3 — LLM prompt 注入控制**：
- `state["user_facts"]` 默认**只透传非 health key**给 LLM
- 食物推荐场景显式调用 `get_health_facts(paper_id, scope=["DIETARY_PREF"])` 拿明文，限定在 `food` skill 内部使用
- responder / aggregator / router **不接 health 字段**

实现层：state 加 `health_facts` 独立字段（不进 messages），food.py 单独读：
```python
# state schema
class AgentState(TypedDict):
    user_facts: dict      # 非敏感 - LLM 全程可见
    health_facts: dict    # 敏感 - 只 food skill 内部用

# food.py
def goods_list(state):
    if state.get("health_facts", {}).get("DIETARY_PREF"):
        ...
```

### (d) 删除 / 导出 API

**PIPL 第 47 条**：删除权
**PIPL 第 48 条**：解释权（用户可以知道我们怎么用数据）
**PIPL 第 45 条**：可携带权（导出）

**端点**（api-server-memory）：

```
GET  /users/{paper_id}/data-export
     返回 JSON：所有 memory_facts + user_profiles + user_sessions 摘要
     health key 自动解密后返回明文

DELETE /users/{paper_id}/data
     物理删除：memory_facts + user_profiles + user_sessions + user_actions + user_consent
     保留 audit log 一条："paper_id=X 行使 PIPL 47 删除权 at TS"
     不保留任何 health 数据
     返回 { deleted: { facts: N, profiles: 1, ... } }

DELETE /users/{paper_id}/data/health
     仅删 health 维度（细粒度）：
     DELETE FROM memory_facts WHERE paper_id=$1 AND category='health'
     UPDATE user_consent SET revoked_at=NOW() WHERE paper_id=$1 AND scope='health'
     返回 { deleted: { health_facts: N } }
```

**审计**：
```sql
CREATE TABLE privacy_audit_log (
    id BIGSERIAL PRIMARY KEY,
    paper_id VARCHAR(128) NOT NULL,
    action VARCHAR(32) NOT NULL,  -- 'export' / 'delete_all' / 'delete_health' / 'consent_grant' / 'consent_revoke'
    actor VARCHAR(64) NOT NULL,    -- 'user' / 'admin:xiaoshihua' / 'system:gc'
    ts TIMESTAMP DEFAULT NOW(),
    request_ip INET,
    ua TEXT
);
```
保留 3 年（PIPL 监管要求）；用户彻底删除请求后此表仅保留 paper_id 哈希 + action + ts，不含其它 PII。

**chatmoii UI 入口**：
- 「我的 → 隐私设置」加 3 个按钮：
  - 「导出我的数据」→ GET data-export → 下载 JSON
  - 「删除健康信息」→ DELETE data/health
  - 「注销账号」→ DELETE data（24h 冷静期后真删）

---

## 三、与 T1 (#96) 代码改动的关系

T1 真正落代码时需带的改动（除原 PR body 的 9 keys 外）：

| 文件 | 改动 |
|---|---|
| `langgraph-server/memory/memory_keys.py` | 5 个 health key 加 `sensitivity="health"` 元数据 |
| `api-server/apps/memory/schema.py` | `memory_facts` 加 `is_encrypted BOOLEAN` 列；新增 `user_consent` / `privacy_audit_log` 表 |
| `api-server/apps/memory/main.py` | 写 health key 前查 consent；读时自动解密 |
| `api-server/apps/memory/crypto.py`（新） | AES-256-GCM encrypt/decrypt helper |
| `api-server/apps/user/main.py` | 加 consent CRUD + data-export / data-delete 端点 |
| `langgraph-server/core/log_sanitizer.py`（新） | logger 过滤器 |
| `langgraph-server/core/tracing.py` | scrub_health 参数 |
| `langgraph-server/core/state.py` | AgentState 拆 user_facts / health_facts |
| `langgraph-server/apps/moii/tools/food.py` | 单独读 health_facts |
| `.env.example` | 加 `HEALTH_FACT_AES_KEY=` + 注释生成方法 |
| `scripts/init-deploy-env.sh` | 自动生成 HEALTH_FACT_AES_KEY |

**工作量**：原 T1 0.5d + 加密 / consent / 删除 API 共 +1d = T1 实际 1.5d。

---

## 四、不在本 doc 范围

- 跨境传输合规（W3+ 涉及云端 sync 时再做，本地部署无此问题）
- 未成年人保护（PIPL 第 31 条）— 当前用户 ≥16 岁假设，UI 不允许 16 以下注册即可
- DPO（数据保护官）指定 — 公司级，肖仕华决策

---

## 五、Review check-list（给 @feiyu9090 二次过审）

- [ ] (a) opt-in：用户首次 health 采集前 chatmoii 弹卡 + user_consent 表 + 12 月过期重新授权
- [ ] (b) 加密：memory_facts.is_encrypted 列 + AES-256-GCM + HEALTH_FACT_AES_KEY env
- [ ] (c) 闸 1 logger 过滤器 + 闸 2 langfuse scrub + 闸 3 LLM prompt 不进 health
- [ ] (d) 导出 / 删除 / 细粒度 health 删除 3 个端点 + privacy_audit_log

只要 4 项 doc 设计被 reviewer 接受，T1 即可落代码。落代码时本 doc 进 #96 PR body 作为依据。

---

## 六、相关法律条款引用

- **PIPL 第 28 条**：敏感个人信息处理需取得「单独同意」，含「医疗健康」类
- **PIPL 第 17 条**：处理前告知 + 取得同意
- **PIPL 第 47 条**：用户可申请删除
- **PIPL 第 45 条**：用户可申请导出
- **PIPL 第 48 条**：用户可申请解释
- **GDPR Art.9(1)**：禁止处理特殊类别个人数据，除非满足 Art.9(2) 例外（健康数据需 9(2)(a) 明示同意）
- **GDPR Art.32**：必须采取技术措施保护数据安全（加密属之）

---

**下一步**：本 doc push 到 #96 PR body 引用后等 @feiyu9090 看；通过后开 T1 落代码（明天 5/13）。
