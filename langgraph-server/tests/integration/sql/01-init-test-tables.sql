-- 集成测试初始化：创建 _ensure_room_columns 依赖的 user_sessions 表
-- _ensure_room_columns 会 ALTER TABLE user_sessions ADD COLUMN ...
-- 如果表不存在，整个 _ensure_database() 会失败，导致后续建表全部跳过

CREATE TABLE IF NOT EXISTS user_sessions (
    id              BIGSERIAL PRIMARY KEY,
    session_id      VARCHAR(128) UNIQUE NOT NULL,
    paper_id        VARCHAR(64),
    site_id         VARCHAR(64),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
