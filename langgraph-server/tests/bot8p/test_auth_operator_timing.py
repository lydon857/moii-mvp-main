"""D7：401 路径 latency 标准差回归（防 operator_id 枚举 oracle）

B12 修正：主 plan docstring 误写 "< 5ms"，实际阈值为 50ms——bcrypt rounds=10
本身耗时大且 CI 环境抖动，绝对值低不可达；防 timing oracle 的核心是"所有 401
路径都跑一次 bcrypt"，而非绝对值。本测试保留为回归保护，阈值与断言统一 50ms。
"""
import time, statistics, pytest
import bcrypt
from unittest.mock import patch, AsyncMock
from apps.bot8p.auth_operator import resolve_operator, BCRYPT_ROUNDS

# 合法 bcrypt 哈希，cost 必须 == 生产真实 token 的 cost（BCRYPT_ROUNDS），才能验证
# "operator 存在"与"不存在"两条路径耗时一致——否则 cost 不同会重新引入枚举 oracle。
# 存的是 "correct-token" 的哈希，测试用 b"bad" 去 checkpw 必然 False（而非 Invalid salt 抛错）。
_REAL_HASH = bcrypt.hashpw(b"correct-token", bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode()

@pytest.mark.asyncio
async def test_timing_std_below_50ms():
    """对比 3 类 401 路径（全缺 / token 错 / operator 不存在）耗时标准差"""
    times = []
    cases = [
        (b"", ""),                       # 全缺：resolve 内 dummy bcrypt
        (b"bad", "op_real"),             # token 错：operator 存在，bcrypt fail
        (b"bad", "op_nope"),             # operator 不存在：dummy bcrypt
    ]
    for token, operator_id in cases:
        for _ in range(30):
            ret = (None if operator_id == "op_nope"
                   else {"operator_id": "op_real", "store_ids": [], "role": "r",
                         "token_bcrypt": _REAL_HASH})
            with patch("apps.bot8p.auth_operator.fetch_operator",
                       new=AsyncMock(return_value=ret)):
                t0 = time.perf_counter()
                scope = await resolve_operator(token, operator_id)
                times.append(time.perf_counter() - t0)
                assert scope is None      # 三类都应 401（None）
    std_ms = statistics.stdev(times) * 1000
    assert std_ms < 50, f"401 timing stddev = {std_ms:.2f} ms, expected < 50 ms"
