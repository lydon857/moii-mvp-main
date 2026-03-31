# 用户系统设计 — 独立数据库 + 跨店画像

> **状态:** 设计中 | **依赖:** 8 圈 current_user 接口（待开发）

---

## 一、架构

```
┌─ 前端（webapp-conversation）───────────────────────┐
│  打开时传入：store_id + store_name                  │
│  调用：GET /api/user/init?store_id=xxx             │
└────────────────────────────────────────────────────┘
         ↓
┌─ 用户服务（mock-api-memory 升级）──────────────────┐
│  1. 调 8 圈接口拿 paper_id + user_name             │
│  2. 在 pclaw 库中查找/创建用户                      │
│  3. 加载画像 + 上次对话摘要                         │
│  4. 返回完整 user context                          │
└────────────────────────────────────────────────────┘
         ↓
┌─ Chatflow / LangGraph ────────────────────────────┐
│  inputs: { paper_id, user_name, store_id,          │
│            user_memory, ... }                      │
└────────────────────────────────────────────────────┘
```

---

## 二、独立数据库

在同一个 PostgreSQL 实例上新建 `pclaw` 数据库，不动 Dify 的 `dify` 库。

```sql
-- 由 mock-api-memory 服务启动时执行
CREATE DATABASE pclaw;

-- 连接到 pclaw 库后建表
```

docker-compose 中 memory 服务的环境变量改为：
```yaml
DB_NAME: pclaw   # 不再是 dify
```

---

## 三、数据表设计

### 3.1 users — 用户主表（跨店唯一）

```sql
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    paper_id VARCHAR(128) UNIQUE NOT NULL,   -- 8 圈的唯一标识
    user_name VARCHAR(64) DEFAULT '',
    phone VARCHAR(20) DEFAULT '',             -- 手机号（脱敏存储）
    sex INT DEFAULT 0,                        -- 0未知 1男 2女
    account_level INT DEFAULT 0,              -- 8 圈会员等级

    -- 跨店统计
    total_visits INT DEFAULT 0,               -- 总来店次数（所有门店）
    total_hours FLOAT DEFAULT 0,              -- 总上网时长
    first_seen_at TIMESTAMP DEFAULT NOW(),    -- 第一次见到
    last_seen_at TIMESTAMP DEFAULT NOW(),     -- 最后一次见到
    last_store_id VARCHAR(64) DEFAULT '',     -- 最后在哪家店
    last_store_name VARCHAR(128) DEFAULT '',

    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_users_paper_id ON users(paper_id);
```

### 3.2 user_profiles — 用户画像（AI 自动学习 + 手动标注）

```sql
CREATE TABLE user_profiles (
    id SERIAL PRIMARY KEY,
    paper_id VARCHAR(128) NOT NULL REFERENCES users(paper_id),

    -- 游戏偏好
    favorite_games TEXT[] DEFAULT '{}',       -- ['LOL', 'CS2', 'APEX']
    preferred_genres TEXT[] DEFAULT '{}',     -- ['FPS', 'MOBA']
    skill_level VARCHAR(16) DEFAULT '',      -- casual / regular / hardcore

    -- 消费偏好
    favorite_food TEXT[] DEFAULT '{}',        -- ['红牛', '泡面']
    avg_spend_per_visit FLOAT DEFAULT 0,     -- 每次平均消费（元）
    preferred_recharge INT DEFAULT 0,         -- 偏好充值档位（分）

    -- 社交画像
    avg_group_size INT DEFAULT 1,             -- 通常几人来
    preferred_zone VARCHAR(32) DEFAULT '',    -- 偏好区域
    preferred_time VARCHAR(16) DEFAULT '',    -- morning/afternoon/evening/overnight

    -- 沟通风格
    communication_style VARCHAR(16) DEFAULT 'normal',  -- brief/normal/chatty

    -- AI 标签
    tags TEXT[] DEFAULT '{}',                 -- ['通宵玩家', '金卡VIP', 'FPS爱好者']

    -- 置信度（AI 学习的数据可靠程度）
    confidence FLOAT DEFAULT 0.0,            -- 0~1，数据越多越高

    updated_at TIMESTAMP DEFAULT NOW(),

    UNIQUE(paper_id)
);
```

### 3.3 user_sessions — 会话记录（每次对话一条）

```sql
CREATE TABLE user_sessions (
    id SERIAL PRIMARY KEY,
    paper_id VARCHAR(128) NOT NULL,
    store_id VARCHAR(64) DEFAULT '',
    store_name VARCHAR(128) DEFAULT '',

    -- 对话信息
    conversation_id VARCHAR(64) DEFAULT '',   -- Dify/LangGraph 的 conversation_id
    started_at TIMESTAMP DEFAULT NOW(),
    ended_at TIMESTAMP,
    message_count INT DEFAULT 0,

    -- 本次会话摘要（对话结束时 AI 生成）
    summary TEXT DEFAULT '',
    key_topics TEXT[] DEFAULT '{}',           -- ['查余额', '推荐游戏', '点了可乐']

    -- 本次会话中识别的偏好（增量学习）
    learned_preferences JSONB DEFAULT '{}',   -- {"game": "APEX", "drink": "红牛"}

    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_sessions_paper ON user_sessions(paper_id);
CREATE INDEX idx_sessions_time ON user_sessions(created_at DESC);
```

### 3.4 user_actions — 行为事件（细粒度记录）

```sql
CREATE TABLE user_actions (
    id SERIAL PRIMARY KEY,
    paper_id VARCHAR(128) NOT NULL,
    store_id VARCHAR(64) DEFAULT '',
    session_id INT REFERENCES user_sessions(id),

    action_type VARCHAR(32) NOT NULL,         -- game_play/order/query/complaint/chat
    content JSONB DEFAULT '{}',               -- 行为详情
    text_content TEXT DEFAULT '',              -- 文本描述（用于语义搜索）

    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_actions_paper ON user_actions(paper_id);
CREATE INDEX idx_actions_type ON user_actions(action_type);
CREATE INDEX idx_actions_time ON user_actions(created_at DESC);
```

### 3.5 stores — 门店表

```sql
CREATE TABLE stores (
    store_id VARCHAR(64) PRIMARY KEY,
    store_name VARCHAR(128) NOT NULL,
    address TEXT DEFAULT '',
    wifi_name VARCHAR(64) DEFAULT '',
    business_hours VARCHAR(32) DEFAULT '24小时',

    -- 8 圈连接信息
    fee_api_host VARCHAR(128) DEFAULT '',     -- 该店的 8 圈服务地址
    site_id VARCHAR(32) DEFAULT '',

    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);
```

---

## 四、用户初始化接口

### 前端打开时调用

```
GET /api/user/init?store_id={store_id}

或者 8 圈接口返回用户信息后：

POST /api/user/init
{
    "store_id": "store_001",
    "store_name": "8PClaw（万达店）",
    "paper_id": "Y-D5C973214C71C17C2969D61D7A070914-UC",
    "user_name": "张三",
    "account_level": 2,
    "area_name": "电竞区"
}
```

### 服务端处理逻辑

```python
async def init_user(req):
    # 1. 查找用户
    user = await db.fetch("SELECT * FROM users WHERE paper_id = $1", req.paper_id)

    if not user:
        # 2. 新用户 → 创建
        await db.execute("""
            INSERT INTO users (paper_id, user_name, account_level,
                             last_store_id, last_store_name, total_visits)
            VALUES ($1, $2, $3, $4, $5, 1)
        """, req.paper_id, req.user_name, req.account_level,
             req.store_id, req.store_name)

        # 初始化空画像
        await db.execute("""
            INSERT INTO user_profiles (paper_id) VALUES ($1)
        """, req.paper_id)

        is_new = True
        user_memory = "新用户，第一次来"
    else:
        # 3. 老用户 → 更新访问记录
        await db.execute("""
            UPDATE users SET
                last_seen_at = NOW(),
                last_store_id = $2, last_store_name = $3,
                total_visits = total_visits + 1,
                updated_at = NOW()
            WHERE paper_id = $1
        """, req.paper_id, req.store_id, req.store_name)

        is_new = False

    # 4. 加载画像
    profile = await db.fetch("SELECT * FROM user_profiles WHERE paper_id = $1", req.paper_id)

    # 5. 加载最近对话摘要
    last_session = await db.fetch("""
        SELECT summary, key_topics FROM user_sessions
        WHERE paper_id = $1 ORDER BY created_at DESC LIMIT 1
    """, req.paper_id)

    # 6. 生成自然语言 user_memory
    user_memory = build_memory_summary(user, profile, last_session)

    # 7. 创建新会话
    session_id = await db.fetch("""
        INSERT INTO user_sessions (paper_id, store_id, store_name)
        VALUES ($1, $2, $3) RETURNING id
    """, req.paper_id, req.store_id, req.store_name)

    return {
        "paper_id": req.paper_id,
        "user_name": user.user_name or req.user_name,
        "store_id": req.store_id,
        "user_memory": user_memory,
        "session_id": session_id,
        "is_new_user": is_new,
    }
```

---

## 五、user_memory 生成规则

```python
def build_memory_summary(user, profile, last_session):
    parts = []

    if user.total_visits <= 1:
        parts.append("新客户，第一次来")
    elif user.total_visits > 30:
        parts.append(f"老客户，来过{user.total_visits}次")
    else:
        parts.append(f"来过{user.total_visits}次")

    if profile.favorite_games:
        parts.append(f"常玩：{', '.join(profile.favorite_games[:3])}")

    if profile.favorite_food:
        parts.append(f"爱吃喝：{', '.join(profile.favorite_food[:3])}")

    if profile.preferred_zone:
        parts.append(f"偏好{profile.preferred_zone}")

    if profile.avg_group_size > 1:
        parts.append(f"通常{profile.avg_group_size}人一起来")

    if profile.preferred_time == "overnight":
        parts.append("经常通宵")

    if last_session and last_session.summary:
        parts.append(f"上次聊了：{last_session.summary[:60]}")

    return "；".join(parts) if parts else "新用户"
```

---

## 六、数据流转全景

```
顾客打开 AI ──→ 前端传 store_id
                    │
              [8圈接口(待开发)]
                    │ 返回 paper_id + user_name
                    ▼
              POST /api/user/init
                    │
          ┌─────────┼──────────┐
          ▼         ▼          ▼
     users 表   profiles 表  sessions 表
     (创建/更新)  (加载画像)   (创建会话)
                    │
                    ▼
              生成 user_memory
                    │
                    ▼
         注入 Chatflow/LangGraph inputs
                    │
         ┌──────────┼──────────┐
         ▼          ▼          ▼
      Agent 对话   工具调用    RAG检索
         │          │
         ▼          ▼
    user_actions   user_actions
    (行为记录)     (行为记录)
         │
         ▼ (对话结束时)
    user_sessions.summary 更新
    user_profiles 增量更新
```

---

## 七、待 8 圈接口

| 接口 | 用途 | 状态 |
|------|------|------|
| 获取当前上机用户 | 前端打开时，根据 store_id + 机器号拿 paper_id | 待开发 |
| 获取用户基本信息 | paper_id → 姓名/等级/注册时间 | 已有(get_user_info) |

8 圈接口开发出来之前，可以先用 paper_id 手动传入测试。

---

## 八、迁移步骤

1. **新建 pclaw 数据库**（不影响 Dify）
2. **mock-api-memory 改连 pclaw 库**（改 DB_NAME 环境变量）
3. **迁移现有 pclaw_* 表**到新库（如果有数据需要保留）
4. **前端 webapp-conversation 加 store_id 传参**
5. **等 8 圈接口** → 对接 user/init 流程
