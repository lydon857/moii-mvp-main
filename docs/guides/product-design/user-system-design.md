# 用户系统设计 — 独立数据库 + 跨店画像

> **状态:** 已实现 | **依赖:** 8 圈 queryClientUser 接口（已对接）

---

## 一、系统架构

```mermaid
graph TB
    subgraph 前端
        WEB[webapp-conversation]
    end

    subgraph LangGraph Server
        INTAKE[intake 节点<br/>上下文补全 + 身份解析]
        ROUTER[router 节点<br/>意图识别]
        DISPATCH[dispatcher 节点<br/>多Agent并行分派]
        AGG[aggregator 节点<br/>结果汇总 + 行为记录]
        RESP[responder 节点<br/>单Agent回复 + 行为记录]
        COMPAT[dify_compat<br/>消息持久化]
    end

    subgraph Mock API 服务
        USER_SVC[api-server-user :8005<br/>用户信息 Adapter]
        BILLING_SVC[api-server-billing :8001<br/>计费 Adapter]
        MENU_SVC[api-server-menu :8003<br/>餐饮服务]
        MAINT_SVC[api-server-maintenance :8002<br/>运维服务]
        MEMORY_SVC[api-server-memory :8004<br/>画像服务]
    end

    subgraph 外部系统
        FEE[8圈计费系统 :4544]
    end

    subgraph 数据库
        PCLAW[(pclaw 数据库)]
    end

    WEB -->|POST /v1/chat-messages<br/>query + inputs| COMPAT
    COMPAT --> INTAKE
    INTAKE -->|user.info| USER_SVC
    INTAKE -->|user.init| MEMORY_SVC
    INTAKE --> ROUTER
    ROUTER --> DISPATCH
    DISPATCH --> AGG
    DISPATCH --> RESP
    AGG -->|memory.save_action| MEMORY_SVC
    RESP -->|memory.save_action| MEMORY_SVC
    COMPAT -->|save_message| PCLAW

    USER_SVC -->|POST /queryClientUser| FEE
    BILLING_SVC -->|POST /queryBalance<br/>POST /queryConsumeLog<br/>POST /queryPackageList| FEE
    MEMORY_SVC --> PCLAW

    style FEE fill:#f9d71c,stroke:#333,color:#000
    style PCLAW fill:#336791,stroke:#fff,color:#fff
    style INTAKE fill:#2ecc71,stroke:#333,color:#000
```

---

## 二、用户会话全生命周期

```mermaid
sequenceDiagram
    actor U as 用户(PC017)
    participant W as webapp
    participant L as LangGraph Server
    participant UA as api-server-user
    participant FEE as 8圈系统(4544)
    participant MEM as api-server-memory
    participant DB as pclaw DB

    Note over U,DB: ======== 阶段1: 会话初始化 ========

    U->>W: 打开 AI 助手
    W->>L: POST /v1/chat-messages<br/>{query, machine_id: PC017}

    rect rgb(232, 245, 233)
        Note over L: intake 节点
        L->>UA: GET /api/client-user/PC017
        UA->>FEE: POST /queryClientUser<br/>{client_id: "PC017"}
        FEE-->>UA: {real_name: "张三", paper_id: "Y-xxx",<br/>account_level: 1, area_name: "钻石区"}
        UA-->>L: {summary, paper_id, real_name,<br/>gender, age, level_name, area_name}
    end

    rect rgb(227, 242, 253)
        Note over L: 画像初始化
        L->>MEM: POST /api/user/init<br/>{paper_id, user_name: "张三",<br/>account_level: 1, area_name: "钻石区"}
        MEM->>DB: SELECT * FROM users WHERE paper_id = $1
        alt 新用户
            MEM->>DB: INSERT INTO users (...)
            MEM->>DB: INSERT INTO user_profiles (...)
        else 老用户
            MEM->>DB: UPDATE users SET total_visits++
        end
        MEM->>DB: SELECT * FROM user_profiles
        MEM->>DB: SELECT summary FROM user_sessions LIMIT 1
        MEM->>DB: INSERT INTO user_sessions → session_id
        MEM-->>L: {user_memory: "老客户，来过15次；<br/>常玩：LOL, CS2；爱吃喝：红牛",<br/>session_id: 42}
    end

    Note over L: state = {card_id, user_memory,<br/>session_id, user_name, machine_id}

    Note over U,DB: ======== 阶段2: 多轮对话 ========

    rect rgb(255, 243, 224)
        Note over L: router → dispatcher → agent(s)
        L->>L: 意图路由 + Agent 执行
        L->>MEM: POST /api/user/{paper_id}/action<br/>{session_id: 42, action_type: "billing"}
        MEM->>DB: INSERT INTO user_actions
    end

    rect rgb(243, 229, 245)
        Note over L: dify_compat 消息持久化
        L->>DB: INSERT INTO conversation_messages<br/>(session_id, paper_id, role: "human")
        L->>DB: INSERT INTO conversation_messages<br/>(session_id, paper_id, role: "ai")
    end

    L-->>W: SSE 流式回复
    W-->>U: 显示回复

    Note over U,DB: ======== 阶段3: 会话结束 + 画像学习 ========

    rect rgb(252, 228, 236)
        W->>L: POST /v1/session/42/learn<br/>{paper_id: "Y-xxx"}
        L->>DB: SELECT * FROM conversation_messages<br/>WHERE session_id = 42
        L->>L: 提取偏好（游戏/食物/时段/人数）
        L->>DB: UPDATE user_profiles SET<br/>favorite_games = array_append(...)
        L->>DB: UPDATE user_sessions SET<br/>summary = "聊了LOL；查了余额"
        L-->>W: {learned: {favorite_games: ["LOL"]}}
    end
```

---

## 三、服务间数据流

```mermaid
flowchart LR
    subgraph 身份解析
        A[client_id<br/>PC017] -->|api-server-user| B[8圈 queryClientUser]
        B --> C{用户在线?}
        C -->|是| D[paper_id + 姓名 + 等级 + 区域]
        C -->|否| E[提示: 该机器无在线用户]
    end

    subgraph 画像加载
        D -->|api-server-memory<br/>user.init| F[pclaw.users<br/>创建/更新]
        F --> G[pclaw.user_profiles<br/>加载画像]
        G --> H[pclaw.user_sessions<br/>创建会话]
        H --> I[user_memory + session_id]
    end

    subgraph LangGraph State
        I --> J[card_id]
        I --> K[user_memory]
        I --> L[session_id]
        I --> M[user_name]
    end

    subgraph 对话阶段
        J --> N[Agent 工具调用]
        K --> O[LLM 个性化回复]
        L --> P[行为记录<br/>user_actions]
        L --> Q[消息持久化<br/>conversation_messages]
    end

    subgraph 画像学习
        Q --> R[learn_from_session]
        R --> S[提取偏好<br/>游戏/食物/时段]
        S --> T[增量更新<br/>user_profiles]
        T -.->|下次会话| G
    end

    style I fill:#2ecc71,stroke:#333,color:#000
    style T fill:#e74c3c,stroke:#333,color:#fff
```

---

## 四、独立数据库

在同一个 PostgreSQL 实例上新建 `pclaw` 数据库，不动 Dify 的 `dify` 库。

```sql
-- 由 api-server-memory 服务启动时执行
CREATE DATABASE pclaw;
```

docker-compose 中 memory 服务的环境变量：
```yaml
DB_NAME: pclaw   # 独立数据库，不是 dify
```

---

## 五、数据表设计

### ER 关系图

```mermaid
erDiagram
    users ||--o| user_profiles : "1:1 画像"
    users ||--o{ user_sessions : "1:N 会话"
    users ||--o{ user_actions : "1:N 行为"
    user_sessions ||--o{ user_actions : "会话内行为"
    user_sessions ||--o{ conversation_messages : "会话消息"
    stores ||--o{ user_sessions : "门店会话"

    users {
        serial id PK
        varchar paper_id UK "8圈唯一标识"
        varchar user_name
        varchar phone "脱敏存储"
        int sex "0未知 1男 2女"
        int account_level "8圈会员等级"
        int total_visits "跨店总次数"
        float total_hours "总上网时长"
        timestamp first_seen_at
        timestamp last_seen_at
        varchar last_store_id
        varchar last_store_name
    }

    user_profiles {
        serial id PK
        varchar paper_id FK "→ users"
        text_arr favorite_games "LOL CS2 APEX"
        text_arr preferred_genres "FPS MOBA"
        varchar skill_level "casual regular hardcore"
        text_arr favorite_food "红牛 泡面"
        float avg_spend_per_visit "元"
        int avg_group_size "通常几人来"
        varchar preferred_zone "偏好区域"
        varchar preferred_time "morning overnight"
        varchar communication_style "brief normal chatty"
        text_arr tags "AI标签"
        float confidence "0~1"
        int sync_version "云端同步版本"
    }

    user_sessions {
        serial id PK
        varchar paper_id FK "→ users"
        varchar store_id FK "→ stores"
        varchar store_name
        int message_count
        text summary "AI生成摘要"
        text_arr key_topics
        jsonb learned_preferences "增量学习"
        timestamp started_at
        timestamp ended_at
    }

    user_actions {
        serial id PK
        varchar paper_id FK "→ users"
        int session_id FK "→ sessions"
        varchar action_type "game_play order query"
        jsonb content "行为详情"
        text text_content "文本描述"
        timestamp created_at
    }

    conversation_messages {
        serial id PK
        int session_id FK "→ sessions"
        varchar paper_id
        varchar role "human ai"
        text content
        varchar intent
        text_arr tools_called
        jsonb metadata
        timestamp created_at
    }

    stores {
        varchar store_id PK
        varchar store_name
        text address
        varchar fee_api_host "该店8圈地址"
        varchar site_id
    }
```

### 5.1 users — 用户主表（跨店唯一）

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

### 5.2 user_profiles — 用户画像（AI 自动学习 + 手动标注）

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

    -- 同步
    sync_version INT DEFAULT 0,              -- 云端同步版本号

    updated_at TIMESTAMP DEFAULT NOW(),

    UNIQUE(paper_id)
);
```

### 5.3 user_sessions — 会话记录（每次对话一条）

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

### 5.4 user_actions — 行为事件（细粒度记录）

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

### 5.5 conversation_messages — 对话消息

```sql
CREATE TABLE conversation_messages (
    id SERIAL PRIMARY KEY,
    session_id INT REFERENCES user_sessions(id),
    paper_id VARCHAR(128) NOT NULL,
    role VARCHAR(16) NOT NULL,                -- human / ai
    content TEXT NOT NULL,
    intent VARCHAR(32) DEFAULT '',
    tools_called TEXT[] DEFAULT '{}',
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_messages_session ON conversation_messages(session_id);
CREATE INDEX idx_messages_paper ON conversation_messages(paper_id);
```

### 5.6 profile_learn_log — 画像学习日志

```sql
CREATE TABLE profile_learn_log (
    id SERIAL PRIMARY KEY,
    paper_id VARCHAR(128) NOT NULL,
    session_id INT REFERENCES user_sessions(id),
    field_name VARCHAR(64) NOT NULL,          -- favorite_games / favorite_food / ...
    new_value TEXT NOT NULL,
    confidence FLOAT DEFAULT 0.5,
    created_at TIMESTAMP DEFAULT NOW()
);
```

### 5.7 stores — 门店表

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

## 六、user_memory 生成规则

```mermaid
flowchart TD
    A[user.init 被调用] --> B{users 表有记录?}
    B -->|无| C[新客户，第一次来]
    B -->|有| D{total_visits?}
    D -->|>30| E[老客户，来过N次]
    D -->|2~30| F[来过N次]

    C & E & F --> G{user_profiles}
    G --> H{favorite_games?}
    H -->|有| I[常玩：LOL, CS2]
    G --> J{favorite_food?}
    J -->|有| K[爱吃喝：红牛, 泡面]
    G --> L{preferred_zone?}
    L -->|有| M[偏好钻石区]
    G --> N{avg_group_size > 1?}
    N -->|是| O[通常3人一起来]
    G --> P{preferred_time = overnight?}
    P -->|是| Q[经常通宵]

    I & K & M & O & Q --> R[拼接 user_memory]
    R --> S["老客户，来过15次；常玩：LOL, CS2；<br/>爱吃喝：红牛；偏好钻石区；经常通宵"]

    style S fill:#2ecc71,stroke:#333,color:#000
```

---

## 七、画像学习流程

```mermaid
flowchart TD
    A[会话结束<br/>POST /v1/session/42/learn] --> B[加载全部<br/>conversation_messages]
    B --> C[合并所有文本]

    C --> D[正则匹配游戏关键词]
    D --> D1{LOL/英雄联盟?}
    D --> D2{CS2/反恐精英?}
    D --> D3{APEX?}
    D --> D4{VALORANT/无畏契约?}

    C --> E[正则匹配食物关键词]
    E --> E1{可乐/红牛?}
    E --> E2{泡面/薯片?}

    C --> F[提取行为特征]
    F --> F1{提到通宵/包夜?}
    F --> F2{N个朋友/N人开黑?}

    D1 & D2 & D3 & D4 --> G[去重 + 对比现有画像]
    E1 & E2 --> G
    F1 --> H[preferred_time = overnight]
    F2 --> I[avg_group_size = N+1]

    G --> J{有新偏好?}
    J -->|是| K[UPDATE user_profiles<br/>array_append]
    K --> L[INSERT profile_learn_log<br/>记录学习来源]

    H & I --> K

    K --> M[UPDATE user_sessions<br/>summary + key_topics]
    M --> N[返回 learned 结果]

    style N fill:#e74c3c,stroke:#333,color:#fff
```

---

## 八、Docker 服务拓扑

```mermaid
graph TB
    subgraph Docker Compose v8
        LG[langgraph-server<br/>:8100]
        B[api-server-billing<br/>:8001]
        MT[api-server-maintenance<br/>:8002]
        MN[api-server-menu<br/>:8003]
        MM[api-server-memory<br/>:8004]
        MU[api-server-user<br/>:8005]
        PG[(PostgreSQL<br/>pclaw DB)]
    end

    subgraph 外部
        FEE[8圈计费系统<br/>192.168.1.143:4544]
        OLLAMA[Ollama LLM<br/>:11434]
        DIFY[Dify RAG<br/>知识库检索]
    end

    LG --> B
    LG --> MT
    LG --> MN
    LG --> MM
    LG --> MU
    LG --> OLLAMA
    LG --> DIFY

    B --> FEE
    MU --> FEE
    MM --> PG
    MT --> PG
    MN --> PG
    LG --> PG

    style LG fill:#3498db,stroke:#fff,color:#fff
    style PG fill:#336791,stroke:#fff,color:#fff
    style FEE fill:#f9d71c,stroke:#333,color:#000
```

---

## 九、8 圈接口对接状态

| 接口 | 路径 | 用途 | 适配服务 | 状态 |
|------|------|------|----------|------|
| queryClientUser | POST /queryClientUser | 根据客户机ID查用户信息 | api-server-user :8005 | **已对接** |
| queryBalance | POST /queryBalance | 查询余额（分→元） | api-server-billing :8001 | **已对接** |
| queryConsumeLog | POST /queryConsumeLog | 查询消费流水 | api-server-billing :8001 | **已对接** |
| queryPackageList | POST /queryPackageList | 查询套餐列表 | api-server-billing :8001 | **已对接** |

---

## 十、迁移步骤

1. **新建 pclaw 数据库**（不影响 Dify）
2. **api-server-memory 改连 pclaw 库**（改 DB_NAME 环境变量）
3. **迁移现有 pclaw_* 表**到新库（如果有数据需要保留）
4. **前端 webapp-conversation 加 store_id / machine_id 传参**
5. **部署 api-server-user 服务**（docker-compose.v8.yml 已包含）
6. **验证全链路**：PC上机 → 身份解析 → 画像加载 → 对话 → 画像学习
