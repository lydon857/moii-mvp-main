-- bot8p M1 / Eng C3：把 store_id / request_id 字段前移到 moii 库现存的 bot8p_audit_log
-- 让 M1-T1 鉴权中间件 / Responder 能直接写入这两个字段，不必等 F7 切库
-- ALTER 加 nullable 列（存量行无新字段），由应用层保证写入侧总是带值
\c moii

ALTER TABLE bot8p_audit_log
    ADD COLUMN IF NOT EXISTS store_id   text,
    ADD COLUMN IF NOT EXISTS request_id text;

CREATE INDEX IF NOT EXISTS idx_bot8p_audit_log_request_id
    ON bot8p_audit_log(request_id);

-- D9：confirm_token 加 UNIQUE 索引；存量 NULL 不冲突（多 NULL 在 unique 索引中允许）。
-- 迁移前置检查：若存量已有重复非空 confirm_token，CREATE UNIQUE INDEX 会以难懂的
-- "could not create unique index ... is duplicated" 失败。这里先显式检测并报清晰
-- 错误，指明需先清理重复行后再重跑本迁移。
DO $$
DECLARE
    dup_count int;
BEGIN
    SELECT count(*) INTO dup_count FROM (
        SELECT confirm_token
        FROM bot8p_audit_log
        WHERE confirm_token IS NOT NULL
        GROUP BY confirm_token
        HAVING count(*) > 1
    ) d;
    IF dup_count > 0 THEN
        RAISE EXCEPTION '迁移中止：bot8p_audit_log 有 % 个重复的非空 confirm_token，无法建 UNIQUE 索引；请先清理重复行（同 token 保留最新一条）后重跑本脚本。', dup_count;
    END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS idx_bot8p_audit_log_confirm_token_unique
    ON bot8p_audit_log(confirm_token) WHERE confirm_token IS NOT NULL;
