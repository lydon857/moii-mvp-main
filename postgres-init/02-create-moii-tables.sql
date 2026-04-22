-- 首次初始化时在 moii 库内建表。
-- 若 PGDATA 已有旧数据卷而此前未建表（旧部署绕过 init 脚本），
-- 可手动执行: docker exec -i <pg_container> psql -U postgres -d moii < 02-create-moii-tables.sql

\c moii

-- users: 跨店用户主表
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    paper_id VARCHAR(128) UNIQUE NOT NULL,
    user_name VARCHAR(64) DEFAULT '',
    phone VARCHAR(20) DEFAULT '',
    sex INT DEFAULT 0,
    account_level INT DEFAULT 0,
    total_visits INT DEFAULT 0,
    total_hours FLOAT DEFAULT 0,
    first_seen_at TIMESTAMP DEFAULT NOW(),
    last_seen_at TIMESTAMP DEFAULT NOW(),
    last_store_id VARCHAR(64) DEFAULT '',
    last_store_name VARCHAR(128) DEFAULT '',
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_users_paper_id ON users(paper_id);

-- user_profiles: 跨店画像
CREATE TABLE IF NOT EXISTS user_profiles (
    id SERIAL PRIMARY KEY,
    paper_id VARCHAR(128) NOT NULL REFERENCES users(paper_id),
    favorite_games TEXT[] DEFAULT '{}',
    preferred_genres TEXT[] DEFAULT '{}',
    skill_level VARCHAR(16) DEFAULT '',
    favorite_food TEXT[] DEFAULT '{}',
    avg_spend_per_visit FLOAT DEFAULT 0,
    preferred_recharge INT DEFAULT 0,
    avg_group_size INT DEFAULT 1,
    preferred_zone VARCHAR(32) DEFAULT '',
    preferred_time VARCHAR(16) DEFAULT '',
    communication_style VARCHAR(16) DEFAULT 'normal',
    sync_version INT DEFAULT 0,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_profiles_paper_id ON user_profiles(paper_id);

-- user_sessions: 每次对话一条（W4 扩 Room 字段 — guidance FSM + LiveKit 共用）
CREATE TABLE IF NOT EXISTS user_sessions (
    id SERIAL PRIMARY KEY,
    paper_id VARCHAR(128) NOT NULL,
    store_id VARCHAR(64) DEFAULT '',
    store_name VARCHAR(128) DEFAULT '',
    machine_id TEXT DEFAULT '',
    conversation_id VARCHAR(64) DEFAULT '',
    started_at TIMESTAMP DEFAULT NOW(),
    ended_at TIMESTAMP,
    message_count INT DEFAULT 0,
    summary TEXT DEFAULT '',
    key_topics TEXT[] DEFAULT '{}',
    learned_preferences JSONB DEFAULT '{}',
    -- W4 Room 字段：room_id = `room-<machine>-<conv>`；guidance/livekit_state NULL 表无活跃会话
    room_id TEXT,
    participants JSONB DEFAULT '[]'::jsonb,
    guidance_state JSONB,
    livekit_state JSONB,
    room_updated_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_sessions_paper_id ON user_sessions(paper_id);
CREATE INDEX IF NOT EXISTS idx_sessions_conv ON user_sessions(conversation_id);
CREATE INDEX IF NOT EXISTS idx_sessions_room_id ON user_sessions(room_id);
CREATE INDEX IF NOT EXISTS idx_sessions_room_updated_at ON user_sessions(room_updated_at);

-- user_actions: 用户行为流水
CREATE TABLE IF NOT EXISTS user_actions (
    id SERIAL PRIMARY KEY,
    paper_id VARCHAR(128) NOT NULL,
    store_id VARCHAR(64) DEFAULT '',
    session_id INT REFERENCES user_sessions(id),
    action_type VARCHAR(32) NOT NULL,
    content JSONB DEFAULT '{}',
    text_content TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_actions_paper ON user_actions(paper_id);
CREATE INDEX IF NOT EXISTS idx_actions_type ON user_actions(action_type);
CREATE INDEX IF NOT EXISTS idx_actions_time ON user_actions(created_at DESC);

-- conversation_messages: 对话消息
CREATE TABLE IF NOT EXISTS conversation_messages (
    id SERIAL PRIMARY KEY,
    session_id INT REFERENCES user_sessions(id),
    paper_id VARCHAR(128) NOT NULL,
    role VARCHAR(16) NOT NULL,
    content TEXT NOT NULL,
    intent VARCHAR(32) DEFAULT '',
    tools_called TEXT[] DEFAULT '{}',
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON conversation_messages(session_id);
CREATE INDEX IF NOT EXISTS idx_messages_paper ON conversation_messages(paper_id);

-- profile_learn_log: 画像学习日志
CREATE TABLE IF NOT EXISTS profile_learn_log (
    id SERIAL PRIMARY KEY,
    paper_id VARCHAR(128) NOT NULL,
    session_id INT REFERENCES user_sessions(id),
    field_name VARCHAR(64) NOT NULL,
    new_value TEXT NOT NULL,
    confidence FLOAT DEFAULT 0.5,
    created_at TIMESTAMP DEFAULT NOW()
);

-- 迁移：已有部署补 sync_version 列（新建库走 CREATE TABLE 已包含）
ALTER TABLE user_profiles ADD COLUMN IF NOT EXISTS sync_version INT DEFAULT 0;

-- 迁移：已有部署补 W4 Room 字段（新建库走 CREATE TABLE 已包含）
ALTER TABLE user_sessions ADD COLUMN IF NOT EXISTS room_id TEXT;
ALTER TABLE user_sessions ADD COLUMN IF NOT EXISTS participants JSONB DEFAULT '[]'::jsonb;
ALTER TABLE user_sessions ADD COLUMN IF NOT EXISTS guidance_state JSONB;
ALTER TABLE user_sessions ADD COLUMN IF NOT EXISTS livekit_state JSONB;
ALTER TABLE user_sessions ADD COLUMN IF NOT EXISTS room_updated_at TIMESTAMP;
CREATE INDEX IF NOT EXISTS idx_sessions_room_id ON user_sessions(room_id);
CREATE INDEX IF NOT EXISTS idx_sessions_room_updated_at ON user_sessions(room_updated_at);

-- stores: 门店元数据
CREATE TABLE IF NOT EXISTS stores (
    store_id VARCHAR(64) PRIMARY KEY,
    store_name VARCHAR(128) NOT NULL,
    address TEXT DEFAULT '',
    wifi_name VARCHAR(64) DEFAULT '',
    business_hours VARCHAR(32) DEFAULT '24小时',
    fee_api_host VARCHAR(128) DEFAULT '',
    site_id VARCHAR(32) DEFAULT '',
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- W4 E1 (#93): escalate_events 转人工事件表
CREATE TABLE IF NOT EXISTS escalate_events (
    id                     BIGSERIAL PRIMARY KEY,
    session_id             BIGINT,
    room_id                TEXT         NOT NULL,
    fault_id               VARCHAR(64)  NOT NULL,
    machine_no             VARCHAR(64),
    game                   VARCHAR(64),
    error                  TEXT,
    tried_step_ids         JSONB        NOT NULL DEFAULT '[]'::jsonb,
    duration_sec           INT          NOT NULL DEFAULT 0,
    suggested_action       TEXT,
    status                 VARCHAR(16)  NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','dispatched','closed','cancelled')),
    -- 客户端 ack 携带的 attempt_id，跟 (room_id) 一起做幂等去重
    -- 防止 handle_ack 写表后 clear_guidance_state 失败导致客户端同 attempt 重试重复派单
    client_attempt_id      VARCHAR(64),
    external_dispatched_at TIMESTAMPTZ,
    created_at             TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
ALTER TABLE escalate_events ADD COLUMN IF NOT EXISTS client_attempt_id VARCHAR(64);
CREATE INDEX IF NOT EXISTS idx_escalate_status_created ON escalate_events(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_escalate_room ON escalate_events(room_id);
CREATE INDEX IF NOT EXISTS idx_escalate_session ON escalate_events(session_id) WHERE session_id IS NOT NULL;
-- 幂等键：同一 room 同一 attempt_id 只允许一条 escalate（NULL 不参与）
CREATE UNIQUE INDEX IF NOT EXISTS uniq_escalate_room_attempt
    ON escalate_events(room_id, client_attempt_id)
    WHERE client_attempt_id IS NOT NULL;

-- CHECK 约束对已有表补加（CREATE TABLE IF NOT EXISTS 撞到老表时整块 DDL 跳过）
-- NOT VALID 先快速加约束（不扫老数据），再 VALIDATE 校验；老数据若有脏值 VALIDATE 会抛，
-- 运维需先手工清理。两步式保证：新写入立刻挡，老数据问题暴露不沉默。
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'escalate_events_status_check'
    ) THEN
        ALTER TABLE escalate_events
            ADD CONSTRAINT escalate_events_status_check
            CHECK (status IN ('pending','dispatched','closed','cancelled')) NOT VALID;
        BEGIN
            ALTER TABLE escalate_events VALIDATE CONSTRAINT escalate_events_status_check;
        EXCEPTION WHEN check_violation THEN
            RAISE WARNING '[escalate_events] CHECK constraint 已加但 VALIDATE 失败：有老数据 status 不在允许集合中。请手工清理脏数据后重跑 VALIDATE CONSTRAINT。约束已生效新写入挡得住；老行保留不变。';
        END;
    END IF;
END $$;

-- W4 F2 (#96): user_tickets 工单表（含 guidance/action_script 上下文）
CREATE TABLE IF NOT EXISTS user_tickets (
    id               BIGSERIAL PRIMARY KEY,
    ticket_no        VARCHAR(64)  UNIQUE,
    paper_id         VARCHAR(64),
    site_id          VARCHAR(64)  NOT NULL,
    machine_no       VARCHAR(64),
    reason           TEXT         NOT NULL,
    status           VARCHAR(16)  NOT NULL DEFAULT 'pending',
    assigned_to      VARCHAR(64),
    session_id       BIGINT,
    fault_id         VARCHAR(64),
    step_ids         JSONB        NOT NULL DEFAULT '[]'::jsonb,
    execution_mode   VARCHAR(16),
    script_result    JSONB,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    resolved_at      TIMESTAMPTZ
);
ALTER TABLE user_tickets ADD COLUMN IF NOT EXISTS session_id     BIGINT;
ALTER TABLE user_tickets ADD COLUMN IF NOT EXISTS fault_id       VARCHAR(64);
ALTER TABLE user_tickets ADD COLUMN IF NOT EXISTS step_ids       JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE user_tickets ADD COLUMN IF NOT EXISTS execution_mode VARCHAR(16);
ALTER TABLE user_tickets ADD COLUMN IF NOT EXISTS script_result  JSONB;
CREATE INDEX IF NOT EXISTS idx_tickets_status_created ON user_tickets(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tickets_site ON user_tickets(site_id, status);
CREATE INDEX IF NOT EXISTS idx_tickets_session ON user_tickets(session_id) WHERE session_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_tickets_fault ON user_tickets(fault_id) WHERE fault_id IS NOT NULL;
