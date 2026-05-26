"""
共享 asyncpg 连接池 — moii 数据库
session_store 和 conversation_store 共享一个连接池以减少数据库连接数。
"""

from __future__ import annotations

import asyncio
import logging
import os

import asyncpg

from core.config import DB_HOST, DB_PORT, DB_USER, DB_PASSWORD

logger = logging.getLogger(__name__)

DB_NAME = os.getenv("DB_NAME", "moii")

_pool: asyncpg.Pool | None = None
_pool_lock = asyncio.Lock()

# F7 双跑：除主库（DB_NAME）外，audit 还要写另一库（moii ↔ bot8p）。
# 按目标库名缓存独立连接池，避免每次双写都新建连接。
_dual_pools: dict[str, asyncpg.Pool] = {}
_dual_pool_lock = asyncio.Lock()


async def _ensure_database() -> None:
    """升级场景兜底:已有 dify 数据卷但缺 moii 库时,自动创建。
    postgres-init/*.sql 仅在 PGDATA 全新初始化时执行,旧站点升级会绕过它。
    """
    try:
        sys_conn = await asyncpg.connect(
            host=DB_HOST, port=DB_PORT,
            user=DB_USER, password=DB_PASSWORD,
            database="postgres",
        )
    except Exception as e:
        logger.warning("ensure_database: 无法连接 postgres 系统库,跳过自检: %s", e)
        return
    try:
        exists = await sys_conn.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", DB_NAME
        )
        if not exists:
            await sys_conn.execute(f'CREATE DATABASE "{DB_NAME}"')
            logger.warning("ensure_database: 已自动创建数据库 %s", DB_NAME)
    finally:
        await sys_conn.close()

    # 在新库里确保 vector 扩展 + 记忆系统表存在
    try:
        db_conn = await asyncpg.connect(
            host=DB_HOST, port=DB_PORT,
            user=DB_USER, password=DB_PASSWORD,
            database=DB_NAME,
        )
        try:
            await db_conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            # F7：主库切到 bot8p 时，先幂等补齐 bot8p 8 张业务表。放在 moii 系列
            # _ensure_* 之前 —— 后者含 ALTER user_sessions（bot8p 库无此表）会抛错被
            # 下方 except 吞掉并中断本块，bot8p 建表必须先于它落地（asyncpg 自动提交）。
            if DB_NAME == "bot8p":
                await _ensure_bot8p_core_tables(db_conn)
            await _ensure_memory_tables(db_conn)
            await _ensure_unresolved_table(db_conn)
            await _ensure_room_columns(db_conn)
            await _ensure_escalate_events_table(db_conn)
            await _ensure_user_tickets_table(db_conn)
            await _ensure_bot8p_audit_table(db_conn)
        finally:
            await db_conn.close()
    except Exception as e:
        logger.warning("ensure_database: 扩展/建表确认失败: %s", e)


async def _migrate_user_id_to_paper_id(conn: asyncpg.Connection) -> None:
    """把老部署的 user_id 列名迁到 paper_id（幂等）

    2026-04-14 命名规范统一：user_id → paper_id / store_id → site_id。
    CREATE TABLE IF NOT EXISTS 对已存在的表是 no-op，不会自动 ALTER COLUMN，
    所以升级已有部署时需要显式 RENAME。此函数只在 user_id 列还在、
    paper_id 列不存在时执行，重复调用安全。
    """
    for table in ("memory_facts", "memory_profiles", "memory_fact_log"):
        row = await conn.fetchrow(
            """
            SELECT
              bool_or(column_name = 'user_id')  AS has_user_id,
              bool_or(column_name = 'paper_id') AS has_paper_id
            FROM information_schema.columns
            WHERE table_name = $1
            """,
            table,
        )
        if row and row["has_user_id"] and not row["has_paper_id"]:
            await conn.execute(
                f'ALTER TABLE {table} RENAME COLUMN user_id TO paper_id'
            )
            logger.warning("migrate: %s.user_id → paper_id", table)


async def _ensure_memory_tables(conn: asyncpg.Connection) -> None:
    """记忆系统三张表自动建表（幂等）"""
    await _migrate_user_id_to_paper_id(conn)
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS memory_facts (
            id             BIGSERIAL PRIMARY KEY,
            paper_id       VARCHAR(64)  NOT NULL,
            category       VARCHAR(32)  NOT NULL,
            key            VARCHAR(128) NOT NULL,
            value          TEXT         NOT NULL,
            value_type     VARCHAR(8)   NOT NULL DEFAULT 'string',
            confidence     REAL         NOT NULL DEFAULT 0.5,
            source         VARCHAR(16)  NOT NULL DEFAULT 'inferred',
            source_count   INT          NOT NULL DEFAULT 1,
            scope          VARCHAR(16)  NOT NULL DEFAULT 'local',
            sync_status    VARCHAR(16)  NOT NULL DEFAULT 'pending',
            sync_version   BIGINT       NOT NULL DEFAULT 0,
            origin_site_id VARCHAR(64),
            created_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            updated_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            expired_at     TIMESTAMPTZ,
            UNIQUE(paper_id, category, key)
        )
    """)
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS memory_profiles (
            paper_id       VARCHAR(64) PRIMARY KEY,
            local_profile  TEXT,
            global_profile TEXT,
            generated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            fact_count     INT         NOT NULL DEFAULT 0,
            sync_version   BIGINT      NOT NULL DEFAULT 0
        )
    """)
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS memory_fact_log (
            id              BIGSERIAL PRIMARY KEY,
            paper_id        VARCHAR(64) NOT NULL,
            action          VARCHAR(16) NOT NULL,
            category        VARCHAR(32),
            key             VARCHAR(128),
            old_value       TEXT,
            new_value       TEXT,
            trigger         VARCHAR(32),
            conversation_id VARCHAR(64),
            created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
    """)
    # 索引（IF NOT EXISTS 需要 PG 9.5+）
    for stmt in [
        "CREATE INDEX IF NOT EXISTS idx_facts_paper ON memory_facts(paper_id)",
        "CREATE INDEX IF NOT EXISTS idx_facts_sync ON memory_facts(sync_status) WHERE sync_status = 'pending'",
        "CREATE INDEX IF NOT EXISTS idx_facts_expire ON memory_facts(expired_at) WHERE expired_at IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS idx_fact_log_paper ON memory_fact_log(paper_id, created_at DESC)",
    ]:
        await conn.execute(stmt)

    # memory_profiles 加平台同步预留列（Issue #50 / W4+ 实现）
    await conn.execute("""
        ALTER TABLE memory_profiles
            ADD COLUMN IF NOT EXISTS synced_to_platform BOOL        NOT NULL DEFAULT false,
            ADD COLUMN IF NOT EXISTS synced_at          TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS sync_error         TEXT
    """)


async def _ensure_room_columns(conn: asyncpg.Connection) -> None:
    """W4 B1 — 给 user_sessions 补 Room 字段（guidance/livekit 状态共用）。

    新建库由 postgres-init/02-create-moii-tables.sql 的 CREATE TABLE 带出；
    已有部署（W3 起来过的 pg 容器）CREATE TABLE IF NOT EXISTS 不会重跑，
    这里显式 ALTER TABLE 补列 + 建索引，幂等。
    """
    await conn.execute("""
        ALTER TABLE user_sessions
            ADD COLUMN IF NOT EXISTS room_id         TEXT,
            ADD COLUMN IF NOT EXISTS participants    JSONB DEFAULT '[]'::jsonb,
            ADD COLUMN IF NOT EXISTS guidance_state  JSONB,
            ADD COLUMN IF NOT EXISTS livekit_state   JSONB,
            ADD COLUMN IF NOT EXISTS room_updated_at TIMESTAMP
    """)
    for stmt in [
        "CREATE INDEX IF NOT EXISTS idx_sessions_room_id ON user_sessions(room_id)",
        "CREATE INDEX IF NOT EXISTS idx_sessions_room_updated_at "
        "ON user_sessions(room_updated_at)",
    ]:
        await conn.execute(stmt)


async def _ensure_unresolved_table(conn: asyncpg.Connection) -> None:
    """Issue #50 — unresolved_questions 建表（幂等）。

    Agent 答不上来的问题自动落库；含平台同步预留字段（W4+ 实现）。
    """
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS unresolved_questions (
            id                 BIGSERIAL PRIMARY KEY,
            paper_id           VARCHAR(64),
            site_id            VARCHAR(64)  NOT NULL,
            conversation_id    VARCHAR(64),
            question           TEXT         NOT NULL,
            intent             VARCHAR(32),
            agent_name         VARCHAR(32),
            trigger_reason     VARCHAR(32)  NOT NULL,
            agent_response     TEXT,
            tool_calls         JSONB,
            status             VARCHAR(16)  NOT NULL DEFAULT 'pending',
            resolved_by        VARCHAR(64),
            resolved_answer    TEXT,
            resolved_at        TIMESTAMPTZ,
            synced_to_platform BOOL         NOT NULL DEFAULT false,
            synced_at          TIMESTAMPTZ,
            sync_error         TEXT,
            created_at         TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            updated_at         TIMESTAMPTZ  NOT NULL DEFAULT NOW()
        )
    """)
    for stmt in [
        "CREATE INDEX IF NOT EXISTS idx_unresolved_site_status "
        "ON unresolved_questions(site_id, status, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_unresolved_sync "
        "ON unresolved_questions(synced_to_platform, created_at) "
        "WHERE synced_to_platform = false",
    ]:
        await conn.execute(stmt)


async def _ensure_escalate_events_table(conn: asyncpg.Connection) -> None:
    """W4 E1 (#93) — guidance 转人工事件表（管理后台轮询；F2 接外部派单）"""
    await conn.execute("""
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
            client_attempt_id      VARCHAR(64),
            external_dispatched_at TIMESTAMPTZ,
            created_at             TIMESTAMPTZ  NOT NULL DEFAULT NOW()
        )
    """)
    # 已部署老表补列（fresh CREATE 已带，重复 ADD 是 no-op）
    await conn.execute(
        "ALTER TABLE escalate_events ADD COLUMN IF NOT EXISTS client_attempt_id VARCHAR(64)"
    )
    for stmt in [
        "CREATE INDEX IF NOT EXISTS idx_escalate_status_created "
        "ON escalate_events(status, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_escalate_room "
        "ON escalate_events(room_id)",
        "CREATE INDEX IF NOT EXISTS idx_escalate_session "
        "ON escalate_events(session_id) WHERE session_id IS NOT NULL",
        # 幂等键：同 room + 同 attempt_id 只能存在一行（防 handle_ack 重试重复派单）
        "CREATE UNIQUE INDEX IF NOT EXISTS uniq_escalate_room_attempt "
        "ON escalate_events(room_id, client_attempt_id) "
        "WHERE client_attempt_id IS NOT NULL",
    ]:
        await conn.execute(stmt)

    # CHECK 约束对已部署（table 已存在）的实例补加。
    # CREATE TABLE IF NOT EXISTS 撞到老表整块跳过，CHECK 永远不生效。
    # NOT VALID 先快速加约束挡新写入，再尝试 VALIDATE；老数据有脏值时 WARN 不 raise。
    await conn.execute("""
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
                    RAISE WARNING '[escalate_events] CHECK 已加但 VALIDATE 失败：老数据 status 脏值。约束挡得住新写入；请人工清理后重跑 VALIDATE CONSTRAINT。';
                END;
            END IF;
        END $$
    """)


async def _ensure_user_tickets_table(conn: asyncpg.Connection) -> None:
    """W4 F2 (#96) — 工单系统：guidance/action_script 落地的用户报修单。

    与 escalate_events 区别：
    - escalate_events = 事件流水（自动事件，pending → dispatched）
    - user_tickets    = 工单 (一个 ticket 可能合并多个 escalate_events，或人工创建)

    新建库带出；老部署 ALTER 补 W4 字段（fault_id/step_ids/session_id/
    execution_mode/script_result）。
    """
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS user_tickets (
            id               BIGSERIAL PRIMARY KEY,
            ticket_no        VARCHAR(64)  UNIQUE,
            paper_id         VARCHAR(64),
            site_id          VARCHAR(64)  NOT NULL,
            machine_no       VARCHAR(64),
            reason           TEXT         NOT NULL,
            status           VARCHAR(16)  NOT NULL DEFAULT 'pending',
            assigned_to      VARCHAR(64),
            -- W4 F2 扩展字段
            session_id       BIGINT,
            fault_id         VARCHAR(64),
            step_ids         JSONB        NOT NULL DEFAULT '[]'::jsonb,
            execution_mode   VARCHAR(16),
            script_result    JSONB,
            -- 时间戳
            created_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            updated_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            resolved_at      TIMESTAMPTZ
        )
    """)
    # 已有部署补 W4 列（CREATE TABLE IF NOT EXISTS 不会自动 ALTER）
    await conn.execute("""
        ALTER TABLE user_tickets
            ADD COLUMN IF NOT EXISTS session_id     BIGINT,
            ADD COLUMN IF NOT EXISTS fault_id       VARCHAR(64),
            ADD COLUMN IF NOT EXISTS step_ids       JSONB NOT NULL DEFAULT '[]'::jsonb,
            ADD COLUMN IF NOT EXISTS execution_mode VARCHAR(16),
            ADD COLUMN IF NOT EXISTS script_result  JSONB
    """)
    for stmt in [
        "CREATE INDEX IF NOT EXISTS idx_tickets_status_created "
        "ON user_tickets(status, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_tickets_site "
        "ON user_tickets(site_id, status)",
        "CREATE INDEX IF NOT EXISTS idx_tickets_session "
        "ON user_tickets(session_id) WHERE session_id IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS idx_tickets_fault "
        "ON user_tickets(fault_id) WHERE fault_id IS NOT NULL",
    ]:
        await conn.execute(stmt)


async def _ensure_bot8p_audit_table(conn: asyncpg.Connection) -> None:
    """bot8p_audit_log 自动建表（幂等）。

    Phase 3.1：店长端工具调用审计；Phase 3.5 改配置复用同表。
    postgres-init/03-create-bot8p-audit.sql 是全新初始化版本；
    升级部署走这里兜底（和 memory/unresolved 表同一模式）。
    """
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS bot8p_audit_log (
            id             BIGSERIAL PRIMARY KEY,
            operator_id    VARCHAR(64)  NOT NULL,
            store_id       TEXT,
            request_id     TEXT,
            intent         VARCHAR(32)  NOT NULL,
            tool_name      VARCHAR(64)  NOT NULL,
            params         JSONB        NOT NULL,
            result         JSONB,
            confirm_token  VARCHAR(64),
            status         VARCHAR(16)  NOT NULL,
            created_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            executed_at    TIMESTAMPTZ
        )
    """)
    # PR139 review #3 P1.1：老库存量行可能没这两列，ALTER 兜底（跟
    # postgres-init/04-alter-bot8p-audit-cols.sql 等价）。两列在 moii 库保持
    # nullable；F7 切到 bot8p 新库（01-create-bot8p-tables.sql）才 NOT NULL。
    await conn.execute(
        "ALTER TABLE bot8p_audit_log "
        "ADD COLUMN IF NOT EXISTS store_id TEXT, "
        "ADD COLUMN IF NOT EXISTS request_id TEXT"
    )
    for stmt in [
        "CREATE INDEX IF NOT EXISTS idx_audit_operator_time "
        "ON bot8p_audit_log(operator_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_audit_tool_time "
        "ON bot8p_audit_log(tool_name, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_bot8p_audit_log_request_id "
        "ON bot8p_audit_log(request_id)",
    ]:
        await conn.execute(stmt)


async def _ensure_bot8p_core_tables(conn: asyncpg.Connection) -> None:
    """bot8p 主库（DB_NAME=bot8p）8 张业务表自动建表（幂等）。

    postgres-init/01-create-bot8p-tables.sql + 07-create-bot8p-alert.sql 仅在
    PGDATA 全新初始化时执行；复用旧卷 / 旧站点升级会绕过它们，导致
    apps/bot8p/main.py 的 _ensure_bot8p_tables / _ensure_alert_schema 两道启动门
    fail-fast、容器重启循环。这里照 memory/audit 同一兜底模式启动期幂等补齐。
    DDL 与上述两个 .sql 等价（去掉 \\c bot8p：本连接已在 bot8p 库）。
    """
    # 5 张核心表（FK 依赖序：operators → sessions → messages → route_logs）
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS bot8p_operators (
            operator_id   text PRIMARY KEY,
            name          text NOT NULL,
            store_ids     text[] NOT NULL,
            role          text NOT NULL,
            token_bcrypt  text NOT NULL,
            opt_in_flags  jsonb DEFAULT '{}'::jsonb,
            created_at    timestamptz DEFAULT now(),
            updated_at    timestamptz DEFAULT now()
        )
    """)
    await conn.execute("""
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
        )
    """)
    await conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_bot8p_sessions_op_store "
        "ON bot8p_sessions(operator_id, store_id)"
    )
    await conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_bot8p_sessions_last_active "
        "ON bot8p_sessions(last_active_at)"
    )
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS bot8p_messages (
            id          bigserial PRIMARY KEY,
            session_id  text REFERENCES bot8p_sessions(session_id),
            role        text NOT NULL,
            content     text,
            skill       text,
            latency_ms  integer,
            tokens_in   integer,
            tokens_out  integer,
            request_id  text NOT NULL,
            created_at  timestamptz DEFAULT now()
        )
    """)
    await conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_bot8p_messages_session_ct "
        "ON bot8p_messages(session_id, created_at)"
    )
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS bot8p_route_logs (
            id                bigserial PRIMARY KEY,
            message_id        bigint REFERENCES bot8p_messages(id),
            decision_source   text NOT NULL,
            intent            text,
            confidence        numeric(3,2),
            learned_keywords  text[],
            fallback_reason   text,
            created_at        timestamptz DEFAULT now()
        )
    """)
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS bot8p_audit_log (
            id              bigserial PRIMARY KEY,
            operator_id     text NOT NULL,
            store_id        text NOT NULL,
            intent          text,
            tool_name       text,
            params          jsonb,
            result          jsonb,
            confirm_token   text,
            status          text NOT NULL,
            request_id      text NOT NULL,
            created_at      timestamptz DEFAULT now(),
            executed_at     timestamptz
        )
    """)
    for stmt in (
        "CREATE INDEX IF NOT EXISTS idx_bot8p_audit_log_op_ct "
        "ON bot8p_audit_log(operator_id, created_at)",
        "CREATE INDEX IF NOT EXISTS idx_bot8p_audit_log_request_id "
        "ON bot8p_audit_log(request_id)",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_bot8p_audit_log_confirm_token_unique "
        "ON bot8p_audit_log(confirm_token) WHERE confirm_token IS NOT NULL",
    ):
        await conn.execute(stmt)

    # 3 张告警表（M2-T3；等价 07-create-bot8p-alert.sql）
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS bot8p_alert_rules (
            id              BIGSERIAL PRIMARY KEY,
            store_id        VARCHAR(64) NOT NULL,
            rule_type       VARCHAR(64) NOT NULL
                CHECK (rule_type IN ('device_offline','revenue_drop','occupancy_anomaly')),
            enabled         BOOLEAN NOT NULL DEFAULT FALSE,
            threshold_json  JSONB NOT NULL,
            updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (store_id, rule_type)
        )
    """)
    await conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_alert_rules_enabled "
        "ON bot8p_alert_rules (store_id) WHERE enabled = TRUE"
    )
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS bot8p_alert_events (
            id                BIGSERIAL PRIMARY KEY,
            alert_id          VARCHAR(64) NOT NULL UNIQUE,
            store_id          VARCHAR(64) NOT NULL,
            rule_type         VARCHAR(64) NOT NULL,
            dedup_key_hash    CHAR(64) NOT NULL,
            severity          VARCHAR(16) NOT NULL DEFAULT 'warning',
            title             VARCHAR(255) NOT NULL,
            body              TEXT NOT NULL,
            triggered_at      TIMESTAMPTZ NOT NULL,
            push_status       VARCHAR(16) NOT NULL DEFAULT 'pending',
            push_id           VARCHAR(64),
            channels_succeeded JSONB,
            pushed_at         TIMESTAMPTZ,
            retry_count       SMALLINT NOT NULL DEFAULT 0,
            last_error        TEXT,
            payload_json      JSONB NOT NULL,
            created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
    """)
    for stmt in (
        "CREATE INDEX IF NOT EXISTS idx_alert_events_dedup "
        "ON bot8p_alert_events (store_id, dedup_key_hash, triggered_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_alert_events_recovery "
        "ON bot8p_alert_events (push_status, triggered_at) "
        "WHERE push_status IN ('pending', 'failed')",
        "CREATE INDEX IF NOT EXISTS idx_alert_events_store_time "
        "ON bot8p_alert_events (store_id, triggered_at DESC)",
    ):
        await conn.execute(stmt)
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS bot8p_store_credentials (
            store_id        VARCHAR(64) PRIMARY KEY,
            access_token_encrypted  BYTEA NOT NULL,
            encryption_key_id       VARCHAR(64) NOT NULL,
            scope_json              JSONB NOT NULL,
            expires_at              TIMESTAMPTZ NOT NULL,
            revoked                 BOOLEAN NOT NULL DEFAULT FALSE,
            last_refreshed_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            refresh_failure_count   SMALLINT NOT NULL DEFAULT 0
        )
    """)
    await conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_credentials_expiry "
        "ON bot8p_store_credentials (expires_at) WHERE revoked = FALSE"
    )
    logger.info("ensure_database: bot8p 8 张业务表已确认（幂等建表）")


async def get_pool() -> asyncpg.Pool:
    """获取或创建共享连接池（双重检查锁）"""
    global _pool
    if _pool is None or _pool._closed:
        async with _pool_lock:
            if _pool is None or _pool._closed:
                await _ensure_database()
                _pool = await asyncpg.create_pool(
                    host=DB_HOST, port=DB_PORT,
                    user=DB_USER, password=DB_PASSWORD,
                    database=DB_NAME, min_size=2, max_size=10,
                )
                logger.info("共享 %s 连接池已创建", DB_NAME)
    return _pool


async def get_pool_for_dual_write(target_db: str) -> asyncpg.Pool:
    """F7 双跑：取指向 target_db 的连接池（host/port/user/password 复用主库配置）。

    - target_db == DB_NAME（主库）：直接复用 get_pool()，不重复建池
    - 其它库：按库名缓存独立池（双重检查锁）；池较小（min=1/max=5），
      只承载 audit 双写的低频写入，不与主库 min=2/max=10 抢连接

    Why: F7 切库后主库 = bot8p，但双跑期审计要同时落 moii.bot8p_audit_log
    与 bot8p.bot8p_audit_log，reconcile 才能逐小时比对两库一致性。
    """
    if target_db == DB_NAME:
        return await get_pool()

    pool = _dual_pools.get(target_db)
    if pool is not None and not pool._closed:
        return pool
    async with _dual_pool_lock:
        pool = _dual_pools.get(target_db)
        if pool is None or pool._closed:
            pool = await asyncpg.create_pool(
                host=DB_HOST, port=DB_PORT,
                user=DB_USER, password=DB_PASSWORD,
                database=target_db, min_size=1, max_size=5,
            )
            _dual_pools[target_db] = pool
            logger.info("F7 双写连接池已创建: %s", target_db)
    return _dual_pools[target_db]


async def close_pool():
    """关闭共享连接池（含 F7 双写池）"""
    global _pool
    if _pool and not _pool._closed:
        await _pool.close()
        _pool = None
        logger.info("共享连接池已关闭")
    for name, pool in list(_dual_pools.items()):
        if pool and not pool._closed:
            await pool.close()
        _dual_pools.pop(name, None)
