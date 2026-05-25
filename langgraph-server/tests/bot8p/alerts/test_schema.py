"""check_schema() 启动门测试（DB-backed，需真实 bot8p PG 容器）。

alert_db fixture（tests/bot8p/conftest.py）经 core.db_pool.get_pool 取真连接、
建好 3 表、事务内回滚隔离。无真实 PG 时连接失败 → error（CI bot8p 容器才跑得起来）。
不可 mock：check_schema 需真实 pg_tables。
"""

from __future__ import annotations

import pytest

from apps.bot8p.alerts.store import check_schema


async def test_check_schema_passes_when_tables_present(alert_db):
    await check_schema(alert_db)  # 不抛 = pass


async def test_check_schema_raises_when_table_missing(alert_db):
    await alert_db.execute("DROP TABLE bot8p_alert_events")
    with pytest.raises(RuntimeError, match="missing table"):
        await check_schema(alert_db)
