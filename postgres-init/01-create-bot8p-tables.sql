-- bot8p M1 / F7：5 张表全量 DDL（在 bot8p 库内）
-- 双跑期 5/28-6/4 启用；前置：00-create-bot8p-db.sql 已建库
\c bot8p

-- 1. operators
CREATE TABLE IF NOT EXISTS bot8p_operators (
    operator_id   text PRIMARY KEY,
    name          text NOT NULL,
    store_ids     text[] NOT NULL,
    role          text NOT NULL,
    token_bcrypt  text NOT NULL,                         -- D7：bcrypt hash
    opt_in_flags  jsonb DEFAULT '{}'::jsonb,
    created_at    timestamptz DEFAULT now(),
    updated_at    timestamptz DEFAULT now()
);

-- 2. sessions
CREATE TABLE IF NOT EXISTS bot8p_sessions (
    session_id         text PRIMARY KEY,
    operator_id        text REFERENCES bot8p_operators(operator_id),
    store_id           text NOT NULL,
    last_intent        text,
    last_query         text,
    last_skill_params  jsonb,
    last_clarify_query text,
    recent_turns       jsonb,
    started_at         timestamptz DEFAULT now(),
    last_active_at     timestamptz DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_bot8p_sessions_op_store ON bot8p_sessions(operator_id, store_id);
CREATE INDEX IF NOT EXISTS idx_bot8p_sessions_last_active ON bot8p_sessions(last_active_at);

-- 3. messages
CREATE TABLE IF NOT EXISTS bot8p_messages (
    id          bigserial PRIMARY KEY,
    session_id  text REFERENCES bot8p_sessions(session_id),
    role        text NOT NULL,                           -- user / assistant / tool
    content     text,
    skill       text,
    latency_ms  integer,
    tokens_in   integer,
    tokens_out  integer,
    request_id  text NOT NULL,
    created_at  timestamptz DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_bot8p_messages_session_ct ON bot8p_messages(session_id, created_at);

-- 4. route_logs
CREATE TABLE IF NOT EXISTS bot8p_route_logs (
    id                bigserial PRIMARY KEY,
    message_id        bigint REFERENCES bot8p_messages(id),
    decision_source   text NOT NULL,                     -- cache / llm / fast_path / keyword
    intent            text,
    confidence        numeric(3,2),
    learned_keywords  text[],
    fallback_reason   text,
    created_at        timestamptz DEFAULT now()
);

-- 5. audit_log
CREATE TABLE IF NOT EXISTS bot8p_audit_log (
    id              bigserial PRIMARY KEY,
    operator_id     text NOT NULL,
    store_id        text NOT NULL,
    intent          text,
    tool_name       text,
    params          jsonb,                               -- 已经 sanitize_for_audit 过的（D4d / D8）
    result          jsonb,
    confirm_token   text,                                -- UNIQUE 索引在下方
    status          text NOT NULL,                       -- pending / executed / failed / cancelled / denied
    request_id      text NOT NULL,
    created_at      timestamptz DEFAULT now(),
    executed_at     timestamptz
);
CREATE INDEX IF NOT EXISTS idx_bot8p_audit_log_op_ct ON bot8p_audit_log(operator_id, created_at);
CREATE INDEX IF NOT EXISTS idx_bot8p_audit_log_request_id ON bot8p_audit_log(request_id);
-- D9：confirm_token UNIQUE 防重放（NULL 允许多个）
CREATE UNIQUE INDEX IF NOT EXISTS idx_bot8p_audit_log_confirm_token_unique
    ON bot8p_audit_log(confirm_token) WHERE confirm_token IS NOT NULL;
