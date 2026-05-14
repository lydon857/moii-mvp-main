-- bot8p_audit_log: 店长端 Agent 工具调用审计
-- 每次 /api/chat 触发的 tool 都落一条；
-- Phase 3.1 仅记录只读调用（status=executed/failed），
-- Phase 3.5 接入改配置后复用同一张表（confirm_token + status=pending/confirmed/cancelled）。

\c moii

CREATE TABLE IF NOT EXISTS bot8p_audit_log (
    id             BIGSERIAL PRIMARY KEY,
    operator_id    VARCHAR(64)  NOT NULL,
    intent         VARCHAR(32)  NOT NULL,
    tool_name      VARCHAR(64)  NOT NULL,
    params         JSONB        NOT NULL,
    result         JSONB,
    confirm_token  VARCHAR(64),
    status         VARCHAR(16)  NOT NULL,
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    executed_at    TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_audit_operator_time
    ON bot8p_audit_log(operator_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_tool_time
    ON bot8p_audit_log(tool_name, created_at DESC);
