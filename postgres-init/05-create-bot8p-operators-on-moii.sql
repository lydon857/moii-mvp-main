-- bot8p M1 / Eng C3：M1-T1 鉴权依赖 operators 表，但 F7 才切独立库
-- 解法：先在 moii 库内建 bot8p_operators，M1-T1 (5/25-5/28) 直接用
-- F7 切库后这张表会在 bot8p 库内重建（postgres-init/01-create-bot8p-tables.sql）；
-- moii 库这张表会在双跑结束（6/4）后由运维手动 DROP
\c moii

CREATE TABLE IF NOT EXISTS bot8p_operators (
    operator_id   text PRIMARY KEY,
    name          text NOT NULL,
    store_ids     text[] NOT NULL,
    role          text NOT NULL,
    token_bcrypt  text NOT NULL,                         -- D7：bcrypt hash，由 rotate_operator_token.py 生成
    opt_in_flags  jsonb DEFAULT '{}'::jsonb,
    created_at    timestamptz DEFAULT now(),
    updated_at    timestamptz DEFAULT now()
);
