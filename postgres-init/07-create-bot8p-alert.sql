-- bot8p M2 / 主动告警 3 张新表（在 bot8p 库内）
-- 前置：00-create-bot8p-db.sql 已建库；rule_type 仅 3 类（device_offline / revenue_drop / occupancy_anomaly）
\c bot8p

CREATE TABLE IF NOT EXISTS bot8p_alert_rules (
    id              BIGSERIAL PRIMARY KEY,
    store_id        VARCHAR(64) NOT NULL,
    rule_type       VARCHAR(64) NOT NULL
        CHECK (rule_type IN ('device_offline','revenue_drop','occupancy_anomaly')),
    enabled         BOOLEAN NOT NULL DEFAULT FALSE,
    threshold_json  JSONB NOT NULL,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (store_id, rule_type)
);
CREATE INDEX IF NOT EXISTS idx_alert_rules_enabled
    ON bot8p_alert_rules (store_id) WHERE enabled = TRUE;   -- 门#1

CREATE TABLE IF NOT EXISTS bot8p_alert_events (
    id                BIGSERIAL PRIMARY KEY,
    alert_id          VARCHAR(64) NOT NULL UNIQUE,
    store_id          VARCHAR(64) NOT NULL,
    rule_type         VARCHAR(64) NOT NULL,            -- 含 storm_aggregated
    dedup_key_hash    CHAR(64) NOT NULL,               -- sha256(dedup_key)，非 PII
    severity          VARCHAR(16) NOT NULL DEFAULT 'warning',
    title             VARCHAR(255) NOT NULL,
    body              TEXT NOT NULL,
    triggered_at      TIMESTAMPTZ NOT NULL,
    push_status       VARCHAR(16) NOT NULL DEFAULT 'pending',
        -- pending → sent | failed ; deduped ; skipped ; aggregated
    push_id           VARCHAR(64),
    channels_succeeded JSONB,
    pushed_at         TIMESTAMPTZ,
    retry_count       SMALLINT NOT NULL DEFAULT 0,
    last_error        TEXT,                            -- 写前过 sanitize_for_audit()
    payload_json      JSONB NOT NULL,                  -- 写前过 sanitize_for_audit()
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_alert_events_dedup
    ON bot8p_alert_events (store_id, dedup_key_hash, triggered_at DESC);
CREATE INDEX IF NOT EXISTS idx_alert_events_recovery
    ON bot8p_alert_events (push_status, triggered_at)
    WHERE push_status IN ('pending', 'failed');
CREATE INDEX IF NOT EXISTS idx_alert_events_store_time
    ON bot8p_alert_events (store_id, triggered_at DESC);

CREATE TABLE IF NOT EXISTS bot8p_store_credentials (
    store_id        VARCHAR(64) PRIMARY KEY,
    access_token_encrypted  BYTEA NOT NULL,            -- nonce‖ciphertext‖tag (AES-256-GCM)
    encryption_key_id       VARCHAR(64) NOT NULL,      -- KMS 密钥 ID，支持轮换
    scope_json              JSONB NOT NULL,
    expires_at              TIMESTAMPTZ NOT NULL,
    revoked                 BOOLEAN NOT NULL DEFAULT FALSE,
    last_refreshed_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    refresh_failure_count   SMALLINT NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_credentials_expiry
    ON bot8p_store_credentials (expires_at) WHERE revoked = FALSE;
