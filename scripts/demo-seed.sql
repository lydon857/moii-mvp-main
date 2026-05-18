-- T2 #98：MOII 5/31 demo 测试用户 seed SQL
--
-- 两个用户：
--   CARD_DEMO_A_M — 男 / 18-24 / 金卡 / 上海 / 高蛋白 CS2 通宵党
--   CARD_DEMO_B_F — 女 / 18-24 / 银卡 / 上海 / 低脂 原神下午党
--
-- 每人 ≥10 条 fact（demographics 4 + game/food/style 6）+ users + user_profiles。
-- health 维度（HEIGHT_CM / WEIGHT_KG / BODY_FAT_PCT / HEALTH_TAGS / DIETARY_PREF）
-- 不在此 seed，等 docs/architecture/health-data-privacy.md 过审后由 W2 头补。
--
-- ⚠️ 为什么同时写 user_profiles 和 memory_facts 两套？（双 schema 说明）
--   - memory_facts：T4/T6 真消费源（dispatcher 通过 memory.get_facts 直读，
--     T3 #99 实现）。T1 #96 落地的 demographics 4 key 走这条。
--   - user_profiles：legacy 跨店 syncable 画像（v9 阶段二之前的设计，详见
--     docs/architecture/phase2_memory_system_v2.md）。profile_generator
--     后台任务读 memory_facts 重算 memory_profiles.local_profile，但
--     user_profiles 的 favorite_games / favorite_food 等数组字段仍有部分
--     legacy consumer（如未迁的 dify_compat / RAG 早期路径）。
--   - 双写策略：demo seed 给两套都灌入，避免 demo 跑时 legacy consumer
--     拿空数据出兜底话术。生产侧最终 user_profiles 字段会被 memory_facts +
--     memory_profiles 完全取代（W3+ 计划），届时本 seed 简化为只写 memory_facts。
--
-- 用法：通过 scripts/demo-reset.sh 调用（带事务 + 验收输出）。
-- 直接 psql 跑也可：`psql ... -v ON_ERROR_STOP=1 -f scripts/demo-seed.sql`

\set ON_ERROR_STOP on

BEGIN;

-- ── Step 1：清旧 demo 数据（按 FK 顺序）─────────────────

DELETE FROM memory_fact_log    WHERE paper_id IN ('CARD_DEMO_A_M', 'CARD_DEMO_B_F');
DELETE FROM memory_facts       WHERE paper_id IN ('CARD_DEMO_A_M', 'CARD_DEMO_B_F');
DELETE FROM memory_profiles    WHERE paper_id IN ('CARD_DEMO_A_M', 'CARD_DEMO_B_F');
DELETE FROM user_actions       WHERE paper_id IN ('CARD_DEMO_A_M', 'CARD_DEMO_B_F');
DELETE FROM user_sessions      WHERE paper_id IN ('CARD_DEMO_A_M', 'CARD_DEMO_B_F');
DELETE FROM user_profiles      WHERE paper_id IN ('CARD_DEMO_A_M', 'CARD_DEMO_B_F');
DELETE FROM users              WHERE paper_id IN ('CARD_DEMO_A_M', 'CARD_DEMO_B_F');

-- ── Step 2：users 表（FK 源）──────────────────────────

INSERT INTO users (paper_id, user_name, sex, account_level, total_visits, last_store_id, last_store_name) VALUES
    ('CARD_DEMO_A_M', '小李',   1, 3, 42, '5009992233', 'MOII 旗舰店'),
    ('CARD_DEMO_B_F', '小王',   2, 2, 28, '5009992233', 'MOII 旗舰店');

-- ── Step 3：user_profiles 表（跨店画像，T1 写好后 profile_generator 会重算）───

INSERT INTO user_profiles (
    paper_id, favorite_games, preferred_genres, skill_level, favorite_food,
    avg_spend_per_visit, preferred_recharge, preferred_zone, preferred_time, communication_style
) VALUES
    ('CARD_DEMO_A_M',
     ARRAY['CS2', 'APEX', 'Valorant'], ARRAY['FPS', 'MOBA'], '高手',
     ARRAY['牛肉', '鸡胸', '鸡排'],
     45.0, 100, '电竞区', 'overnight', 'casual'),
    ('CARD_DEMO_B_F',
     ARRAY['原神', '永劫无间'], ARRAY['ARPG', '动作'], '休闲',
     ARRAY['沙拉', '燕麦', '饭团'],
     28.0, 50, '休闲区', 'afternoon', 'gentle');

-- ── Step 4：memory_facts — A 用户（10 条）────────────

-- 4 demographics（T1 #96 落地的 4 个 key）
INSERT INTO memory_facts (paper_id, category, key, value, value_type, confidence, source, scope, origin_site_id) VALUES
    ('CARD_DEMO_A_M', 'demographics', 'sex',           'male',       'string', 1.0, 'explicit', 'local', '5009992233'),
    ('CARD_DEMO_A_M', 'demographics', 'age_range',     '18-24',      'string', 1.0, 'explicit', 'local', '5009992233'),
    ('CARD_DEMO_A_M', 'demographics', 'account_level', '金卡会员',   'string', 1.0, 'explicit', 'local', '5009992233'),
    ('CARD_DEMO_A_M', 'demographics', 'area_name',     '电竞区',     'string', 1.0, 'explicit', 'local', '5009992233');

-- game / food / style（T4/T6 演示驱动来源）
INSERT INTO memory_facts (paper_id, category, key, value, value_type, confidence, source, scope, origin_site_id) VALUES
    ('CARD_DEMO_A_M', 'game',  'main_game',         'CS2',                                'string', 0.9, 'inferred', 'syncable', '5009992233'),
    ('CARD_DEMO_A_M', 'game',  'played_games',      '["CS2","APEX","Valorant"]',          'array',  0.9, 'inferred', 'syncable', '5009992233'),
    ('CARD_DEMO_A_M', 'food',  'favorite_snacks',   '["牛肉","鸡胸","鸡排"]',             'array',  0.8, 'inferred', 'syncable', '5009992233'),
    ('CARD_DEMO_A_M', 'food',  'dislike_foods',     '["香菜"]',                           'array',  0.85, 'inferred', 'syncable', '5009992233'),
    ('CARD_DEMO_A_M', 'style', 'preferred_time',    'overnight',                          'string', 0.9, 'inferred', 'syncable', '5009992233'),
    ('CARD_DEMO_A_M', 'style', 'session_frequency', 'daily',                              'string', 0.85, 'inferred', 'syncable', '5009992233');

-- ── Step 5：memory_facts — B 用户（10 条）────────────

INSERT INTO memory_facts (paper_id, category, key, value, value_type, confidence, source, scope, origin_site_id) VALUES
    ('CARD_DEMO_B_F', 'demographics', 'sex',           'female',     'string', 1.0, 'explicit', 'local', '5009992233'),
    ('CARD_DEMO_B_F', 'demographics', 'age_range',     '18-24',      'string', 1.0, 'explicit', 'local', '5009992233'),
    ('CARD_DEMO_B_F', 'demographics', 'account_level', '银卡会员',   'string', 1.0, 'explicit', 'local', '5009992233'),
    ('CARD_DEMO_B_F', 'demographics', 'area_name',     'VIP 包间',   'string', 1.0, 'explicit', 'local', '5009992233');

INSERT INTO memory_facts (paper_id, category, key, value, value_type, confidence, source, scope, origin_site_id) VALUES
    ('CARD_DEMO_B_F', 'game',  'main_game',         '原神',                               'string', 0.9, 'inferred', 'syncable', '5009992233'),
    ('CARD_DEMO_B_F', 'game',  'played_games',      '["原神","永劫无间"]',                'array',  0.9, 'inferred', 'syncable', '5009992233'),
    -- B 偏好对齐网吧 mock 菜单实际商品（沙拉/燕麦/饭团/绿茶/气泡水 mock 菜单没 → LLM fallback misalign）
    ('CARD_DEMO_B_F', 'food',  'favorite_snacks',   '["好吃点香脆腰果饼干","伊利安慕希原味酸奶"]',  'array',  0.8, 'inferred', 'syncable', '5009992233'),
    ('CARD_DEMO_B_F', 'food',  'favorite_drinks',   '["桂花龙井茶","果缤纷阳光橙"]',             'array',  0.85, 'inferred', 'syncable', '5009992233'),
    ('CARD_DEMO_B_F', 'food',  'taste_pref',        '["清淡"]',                                  'array',  0.9, 'explicit_user', 'syncable', '5009992233'),
    ('CARD_DEMO_B_F', 'food',  'dislike_foods',     '["麻辣王子","杨记泡椒凤爪"]',                'array',  0.9, 'inferred', 'syncable', '5009992233'),
    ('CARD_DEMO_B_F', 'style', 'preferred_time',    'afternoon',                          'string', 0.9, 'inferred', 'syncable', '5009992233'),
    ('CARD_DEMO_B_F', 'style', 'session_frequency', 'weekly',                             'string', 0.85, 'inferred', 'syncable', '5009992233');

COMMIT;

-- ── Step 6：验收输出（事务外，纯打印）─────────────────

\echo ''
\echo '== users =='
SELECT paper_id, user_name, sex, account_level, last_store_id FROM users
WHERE paper_id IN ('CARD_DEMO_A_M', 'CARD_DEMO_B_F') ORDER BY paper_id;

\echo ''
\echo '== memory_facts 计数 =='
SELECT paper_id, COUNT(*) AS facts_count FROM memory_facts
WHERE paper_id IN ('CARD_DEMO_A_M', 'CARD_DEMO_B_F') GROUP BY paper_id ORDER BY paper_id;

\echo ''
\echo '== A 用户全 facts =='
SELECT category, key, value FROM memory_facts
WHERE paper_id = 'CARD_DEMO_A_M' ORDER BY category, key;

\echo ''
\echo '== B 用户全 facts =='
SELECT category, key, value FROM memory_facts
WHERE paper_id = 'CARD_DEMO_B_F' ORDER BY category, key;
