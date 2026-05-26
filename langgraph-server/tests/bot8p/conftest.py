"""bot8p M2 主动告警共享 fixtures（DEC-I）。

- alert_db / make_event：DB-backed，直接经 core.db_pool.get_pool 取真实连接（真容器）。
  无真实 PG 时 get_pool 连不上 → 用例 error/skip（CI 的 bot8p 容器才跑得起来）。
  自取连接（不依赖 integration conftest 的 db_conn），故同时可放 tests/bot8p/alerts/
  或 tests/integration/。
- broken_db：纯对象（无 DB），验证 fail-closed 路径。

注：plan 猜测的 `integration_pool` fixture 实际不存在；集成 conftest 真实 pool 入口是
core.db_pool.get_pool（fixture 名 db_conn/db_pool）。alert_db 直接走 get_pool 以解耦目录。
"""

from __future__ import annotations

import pytest

from apps.bot8p.alerts.store import _REQUIRED_TABLES  # 仅取表名常量，无副作用


# 与 postgres-init/07-create-bot8p-alert.sql 1:1 等价的最小建表 DDL（供测试自建 3 表，
# 不依赖容器 init 脚本执行顺序）。无 \c（单连接已在 bot8p 库内）。
_ALERT_DDL = """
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
);
CREATE TABLE IF NOT EXISTS bot8p_store_credentials (
    store_id        VARCHAR(64) PRIMARY KEY,
    access_token_encrypted  BYTEA NOT NULL,
    encryption_key_id       VARCHAR(64) NOT NULL,
    scope_json              JSONB NOT NULL,
    expires_at              TIMESTAMPTZ NOT NULL,
    revoked                 BOOLEAN NOT NULL DEFAULT FALSE,
    last_refreshed_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    refresh_failure_count   SMALLINT NOT NULL DEFAULT 0
);
"""

# bot8p_audit_log（权威 schema = postgres-init/01-create-bot8p-tables.sql）。
# created_at HAS DEFAULT，9 列 INSERT（省 created_at）合法；confirm_token nullable。
_AUDIT_DDL = """
CREATE TABLE IF NOT EXISTS bot8p_audit_log (
    id              BIGSERIAL PRIMARY KEY,
    operator_id     TEXT NOT NULL,
    store_id        TEXT NOT NULL,
    intent          TEXT,
    tool_name       TEXT,
    params          JSONB,
    result          JSONB,
    confirm_token   TEXT,
    status          TEXT NOT NULL,
    request_id      TEXT NOT NULL,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    executed_at     TIMESTAMPTZ
);
"""


class _Rollback(Exception):
    """哨兵异常：用于在事务块内主动触发回滚，保证测试隔离。"""


@pytest.fixture
async def alert_db():
    """已建 3 表的 bot8p 连接；测试在事务内运行，结束统一回滚保证隔离。

    直接经 core.db_pool.get_pool 取连接（真容器）；无真实 PG 时会连接失败 → error/skip。

    事件循环隔离（与 tests/integration/conftest.py::_reset_db_pool 同机制，但只作用于本
    fixture，不影响其它 bot8p 测试）：pytest-asyncio function-scoped 每个测试是新 event
    loop，全局 _pool 残留会绑在已关闭的旧 loop 上 → "Event loop is closed" /
    "another operation is in progress"。故进入时强制重建、退出时关闭并清空。
    """
    import core.db_pool

    core.db_pool._pool = None  # 本测试 loop 内重建 pool
    from core.db_pool import get_pool

    pool = await get_pool()
    try:
        async with pool.acquire() as conn:
            try:
                async with conn.transaction():
                    await conn.execute(_ALERT_DDL)
                    yield conn
                    raise _Rollback  # 触发事务回滚，丢弃本测试的所有写入/DDL
            except _Rollback:
                pass
    finally:
        if core.db_pool._pool is not None and not core.db_pool._pool._closed:
            await core.db_pool._pool.close()
        core.db_pool._pool = None


@pytest.fixture
def make_event(alert_db):
    """插一行 bot8p_alert_events（默认 pending）。供 dedup / recovery 测试构造前置行。"""

    async def _make(*, dedup_key, push_status="pending", store_id="S1", rule_type="device_offline"):
        from apps.bot8p.alerts.dedup import dedup_key_hash  # Task D 创建；惰性导入

        await alert_db.execute(
            "INSERT INTO bot8p_alert_events "
            "(alert_id, store_id, rule_type, dedup_key_hash, title, body, triggered_at, push_status, payload_json) "
            "VALUES ($1,$2,$3,$4,'t','b',NOW(),$5,'{}'::jsonb)",
            f"alt_test_{dedup_key}", store_id, rule_type, dedup_key_hash(dedup_key), push_status,
        )

    return _make


@pytest.fixture
async def audit_db():
    """已建 4 表（3 alert + bot8p_audit_log）的 bot8p 连接；事务内运行，结束回滚。

    与 alert_db 同机制（reset pool / transaction / rollback），额外建 bot8p_audit_log，
    供 _audit_alert_push + persist_pending 的 DB-backed 测试。
    """
    import core.db_pool

    core.db_pool._pool = None  # 本测试 loop 内重建 pool
    from core.db_pool import get_pool

    pool = await get_pool()
    try:
        async with pool.acquire() as conn:
            try:
                async with conn.transaction():
                    await conn.execute(_ALERT_DDL + _AUDIT_DDL)
                    yield conn
                    raise _Rollback
            except _Rollback:
                pass
    finally:
        if core.db_pool._pool is not None and not core.db_pool._pool._closed:
            await core.db_pool._pool.close()
        core.db_pool._pool = None


@pytest.fixture
def sent_event():
    """纯内存 AlertEvent（无 DB），模拟一条已 sent 的 device_offline 事件，供 audit 测试。"""
    from datetime import datetime, timezone

    from apps.bot8p.alerts.rules.base import AlertEvent

    return AlertEvent(
        rule_type="device_offline",
        dedup_key="S1:device_offline:dev1",
        severity="warning",
        title="设备离线",
        body_template="{name} 离线",
        body_params={"name": "POS-1"},
        deeplink="/devices/dev1",
        snapshot={"site_id": "S1", "device_id": "dev1"},
        store_id="S1",
        alert_id="alt_20260525_test1",
        triggered_at=datetime(2026, 5, 25, 10, 0, 0, tzinfo=timezone.utc),
        push_id="push_abc",
        channels_succeeded=["app"],
        last_error=None,
    )


@pytest.fixture
def dedup_engine(audit_db):
    """N6 不变量验证 harness：被 dedup 命中的候选只落 events 行、绝不写 bot8p_audit_log。

    full run_alert_tick harness 过脆（需 mock 上游/scope/threshold），这里直接以
    store.record(conn, cand, "deduped") 行使 N6 真实不变量：record 写 events 行，
    不碰 audit。run() 跑一遍 deduped 路径，audit 表应保持 0 行。
    """
    from apps.bot8p.alerts import store as store_mod
    from apps.bot8p.alerts.rules.base import AlertCandidate

    class _DedupEngine:
        def __init__(self, conn):
            self._conn = conn

        async def run(self):
            cand = AlertCandidate(
                rule_type="device_offline",
                dedup_key="S1:device_offline:dev1",
                severity="warning",
                title="设备离线",
                body_template="{name} 离线",
                body_params={"name": "POS-1"},
                deeplink="/devices/dev1",
                snapshot={"site_id": "S1"},
            )
            await store_mod.record(self._conn, cand, tick_id="t1", status="deduped")

    return _DedupEngine(audit_db)


@pytest.fixture
def broken_db():
    """连接对象，fetch/fetchrow/execute 一律抛 —— 验证 fail-closed 路径（dedup/snapshot）。"""

    class _Broken:
        async def fetchrow(self, *a, **k):
            raise RuntimeError("db down")

        async def fetch(self, *a, **k):
            raise RuntimeError("db down")

        async def execute(self, *a, **k):
            raise RuntimeError("db down")

    return _Broken()
