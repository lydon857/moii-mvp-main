"""
意图关键词缓存 — Redis Hash + 内存镜像 + Redis 失败降级 LRU

## 正常路径（Redis 健康）
- 启动 `load_from_redis` 把 Redis Hash 加载到 `_mem_cache` dict（2000 entry / 30 天 TTL）
- `learn` 双写：mirror + Redis pipe
- `lookup` 走纯内存 dict（零延迟，不 await Redis）

## 降级路径（Redis 失败）
- `learn` mirror 仍写 + **额外**写入 `_pending_persist`（cachetools.TTLCache 1000/5min）
  隔离"Redis 挂期间的新学"，5min TTL 防累积老数据
- **fail-open**：一旦 degraded，`learn` 直接 skip Redis hot path（仅落 pending），
  不在 request 路径上重试挂掉的 Redis —— 否则每请求付 `_REDIS_OP_TIMEOUT` 会 stampede
  挂掉的 dep、chat 全程 fail-slow（PR review 第 2 轮 P0#2）
- `lookup` 在 fallback 非空时合并扫 mirror ∪ pending（按 keyword 长度降序）
- 状态切到 degraded + 打 `[ALERT][intent_cache]` 日志（陈洪印 5/27 alert 规则消费）
- 恢复**全权交给** 30s 健康检查 task：ping 通 → 循环 flush `_pending_persist` 回 Redis，
  **清空后才**切 healthy（不变式 `healthy ⇒ pending 空`，PR review 第 2 轮 P0#1）。
  恢复不放 request 路径上（off hot path）

## 已知边界 / 风险
- **跨进程独立状态**：moii / bot8p 容器 / 多 worker 各有独立 `_pending_persist`
  当前部署单 worker（Dockerfile CMD 未带 --workers），task 风险段已 acknowledge
  future 改多 worker 时需重新设计跨 worker fallback 一致性
- **Redis 长挂 > 5min**：5min TTL 内未恢复的 `_pending_persist` 条目自动过期
  mirror 里还在（lookup 仍命中），但永远不会被 flush 回 Redis → 容器重启会丢这部分新学
  这是 task 字面 5min TTL 带来的设计代价，不缓解
- **CancelledError 不被误捕**：`except Exception` 不包含 asyncio.CancelledError（不继承
  Exception），cancel 时正确传播；mirror 写在 try 外，cancel 前已写入
- **`_evict` 失败仅 warning 不走状态机**：后台清理（mirror 满 2000 时触发），失败不
  影响用户 chat；其他路径下次 Redis 操作会感知挂、触发 `_update_redis_health` 切 degraded
- **恢复仅由 health-check loop 触发**：learn 不再在写成功时触发 recovery（fail-open 后
  degraded 期 learn 根本不碰 Redis）。`_try_recover` 唯一调用方是 30s 健康检查 tick，
  无并发 race；恢复延迟上界 = `_HEALTH_CHECK_INTERVAL`（30s），换 chat hot path 不被
  挂掉的 Redis 拖慢，可接受（PR review 第 2 轮 P0#2 取舍）
"""

from __future__ import annotations

import asyncio
import logging
import time

from cachetools import TTLCache

_logger = logging.getLogger(__name__)

# ── 配置常量 ──
# [F2 + 5-vip H / PR2b] APP 硬断言 + Redis namespace 强制：
# 不再 fallback 到 moii（防 bot8p 容器漏配 APP 导致读 moii cache 污染 — 5-vip 根因 1）
# lifespan 启动时必须调 init_app(APP)，否则首次 load_from_redis/learn 抛 RuntimeError
_VALID_APPS = frozenset({"moii", "bot8p"})

_APP_NAME: str | None = None              # lifespan 必须调 init_app 设置
_REDIS_KW_KEY: str | None = None          # init_app 后 = "{app}:router:kw_cache"
_REDIS_TS_KEY: str | None = None          # init_app 后 = "{app}:router:kw_ts"
_MAX_ENTRIES = 2000                    # mirror 上限
_TTL_SECONDS = 30 * 24 * 3600         # mirror TTL：30 天


def init_app(app: str) -> None:
    """[F2 + 5-vip H] lifespan 启动时显式注册 APP，构建 namespaced Redis key。

    必须由 apps/moii/main.py / apps/bot8p/main.py lifespan 在
    load_from_redis() 之前调用。

    切 app 时（同一进程先后 init_app("moii") → init_app("bot8p")）必须清空
    上一 app 的内存镜像：_mem_cache / _mem_ts / _pending_persist / _loaded，
    否则跨 app cache 残留破坏隔离目标。

    raise: ValueError if app not in _VALID_APPS（防容器漏配 / 拼写错误）。
    """
    global _APP_NAME, _REDIS_KW_KEY, _REDIS_TS_KEY, _loaded
    if app not in _VALID_APPS:
        raise ValueError(
            f"intent_cache.init_app: 非法 APP={app!r}，必须是 {sorted(_VALID_APPS)}。"
            f"检查容器 env APP 是否正确设置。"
        )
    _mem_cache.clear()
    _mem_ts.clear()
    _pending_persist.clear()
    _loaded = False
    _APP_NAME = app
    _REDIS_KW_KEY = f"{app}:router:kw_cache"
    _REDIS_TS_KEY = f"{app}:router:kw_ts"
    _logger.info("intent_cache 已绑定 APP=%s namespace=%s", app, _REDIS_KW_KEY)


def _require_init() -> None:
    """所有 Redis 操作前先调用，强制 lifespan 已正确 init。"""
    if _REDIS_KW_KEY is None:
        raise RuntimeError(
            "intent_cache 未初始化：lifespan 必须先调 intent_cache.init_app(APP)。"
            "若是单测，请用 conftest fixture 注入。"
        )

# 降级 LRU 配置（task 字面要求）
_PENDING_LRU_MAX = 1000
_PENDING_LRU_TTL = 300                # 5 min
_HEALTH_CHECK_INTERVAL = 30           # 30s ping
# recover flush 单次最多循环轮数：每轮把 await flush 期间并发新写的 pending 也刷掉，
# 直到 pending 清空才标 healthy；超过此上限仍非空 → 保持 degraded，下次健康检查续 flush。
# 上限防极端持续高并发写打满恢复路径死循环。
_RECOVER_MAX_ROUNDS = 5

# Redis 操作硬超时（绕过 redis_client 默认 retry_on_timeout 累加 9s 的问题）
# 两档：
#   _REDIS_OP_TIMEOUT  运行期 hot path（learn / health-check ping / recover flush / evict）
#                      chat 不能容忍 9s 延迟，硬截 1s 让 fallback 立即生效
#   _REDIS_LOAD_TIMEOUT 启动一次性 load（lifespan 期间），冷启动 Redis 慢可宽容到 3s
_REDIS_OP_TIMEOUT = 1.0
_REDIS_LOAD_TIMEOUT = 3.0

# ── 主缓存（Redis 镜像）──
_mem_cache: dict[str, str] = {}       # keyword → intent
_mem_ts: dict[str, float] = {}        # keyword → timestamp
_loaded = False

# ── 降级 LRU + 健康状态 ──
# 命名说明：_pending_persist 不是"备用查询 cache"，而是"等待持久化到 Redis 的列表"
# Redis 挂期间 learn 写入这里，恢复时 flush 回 Redis；lookup 也读它（保证挂期间新学的 kw 能命中）
_pending_persist: TTLCache = TTLCache(maxsize=_PENDING_LRU_MAX, ttl=_PENDING_LRU_TTL)
_redis_healthy: bool = True
_health_check_task: asyncio.Task | None = None


async def load_from_redis() -> int:
    """启动时从 Redis 加载全量缓存到 mirror，返回加载条数。"""
    global _loaded
    _require_init()
    from core.redis_client import get_redis

    try:
        r = await get_redis()
        kw_map = await asyncio.wait_for(r.hgetall(_REDIS_KW_KEY), timeout=_REDIS_LOAD_TIMEOUT)
        ts_map = await asyncio.wait_for(r.hgetall(_REDIS_TS_KEY), timeout=_REDIS_LOAD_TIMEOUT)

        now = time.time()
        expired = []
        for kw, intent in kw_map.items():
            ts = float(ts_map.get(kw, "0"))
            if now - ts > _TTL_SECONDS:
                expired.append(kw)
            else:
                _mem_cache[kw] = intent
                _mem_ts[kw] = ts

        if expired:
            await asyncio.wait_for(r.hdel(_REDIS_KW_KEY, *expired), timeout=_REDIS_OP_TIMEOUT)
            await asyncio.wait_for(r.hdel(_REDIS_TS_KEY, *expired), timeout=_REDIS_OP_TIMEOUT)
            _logger.info("清理 %d 条过期关键词缓存", len(expired))

        _loaded = True
        _logger.info("从 Redis 加载 %d 条关键词缓存", len(_mem_cache))
        return len(_mem_cache)

    except Exception as exc:
        # 启动 Redis 挂 → 空 mirror 启动 + 标 degraded（健康检查会自愈）
        _logger.warning("Redis 加载关键词缓存失败，使用空缓存启动", exc_info=True)
        _update_redis_health(False, f"load_from_redis 启动失败: {exc!r}")
        _loaded = True
        return 0


def lookup(text: str) -> str | None:
    """text 包含某个已缓存关键词 → 返回 intent，否则 None。
    按 keyword 长度降序匹配，长词优先；mirror + pending 一起参与。"""
    if not _mem_cache and not _pending_persist:
        return None

    # fast path：pending 多数时间为空，跳过合并开销
    if not _pending_persist:
        for kw in sorted(_mem_cache, key=len, reverse=True):
            if kw in text:
                return _mem_cache[kw]
        return None

    # 降级期：合并 mirror + pending 按长度降序
    all_keys = set(_mem_cache.keys()) | set(_pending_persist.keys())
    for kw in sorted(all_keys, key=len, reverse=True):
        if kw in text:
            # pending 优先（更新写入），其次 mirror
            return _pending_persist.get(kw) or _mem_cache.get(kw)
    return None


async def learn(keywords: list[str], intent: str) -> None:
    """LLM 返回新关键词时双写 mirror + Redis。

    降级语义：Redis 挂 → mirror 仍写入 + 额外写 `_pending_persist`，状态切 degraded
    并打 `[ALERT]`。

    fail-open（PR review 第 2 轮 P0#2）：一旦已知 degraded，`learn` 直接 skip Redis
    hot path，accepted keyword 仅落 `_pending_persist`。绝不在 request 路径上重试挂掉的
    Redis —— 否则每次 learn 都付 `_REDIS_OP_TIMEOUT`，高流量下 stampede 挂掉的 dep、
    chat 全程 fail-slow。恢复完全交给 30s 健康检查 loop（off request path）。
    """
    if not keywords or not intent:
        return
    _require_init()

    now = time.time()
    ts_str = str(now)

    if len(_mem_cache) + len(keywords) > _MAX_ENTRIES:
        await _evict(len(keywords))

    # ① 内存 mirror 永远写（不依赖 Redis）
    accepted: list[str] = []
    for kw in keywords:
        kw = kw.strip()
        if not kw or len(kw) < 2:
            continue
        _mem_cache[kw] = intent
        _mem_ts[kw] = now
        accepted.append(kw)

    if not accepted:
        return

    # ② 已知 degraded → fail-open：仅落 pending，不碰 Redis（不付 timeout、不 stampede）
    if not _redis_healthy:
        for kw in accepted:
            _pending_persist[kw] = intent
        return

    # ③ 健康态才试 Redis 持久化（wait_for 防 retry_on_timeout 累加 9s）
    try:
        from core.redis_client import get_redis
        r = await get_redis()
        pipe = r.pipeline()
        for kw in accepted:
            pipe.hset(_REDIS_KW_KEY, kw, intent)
            pipe.hset(_REDIS_TS_KEY, kw, ts_str)
        await asyncio.wait_for(pipe.execute(), timeout=_REDIS_OP_TIMEOUT)
    except Exception as exc:
        # healthy → 失败：跨边界 → 同步进 _pending_persist + 切 degraded（transition ALERT）
        for kw in accepted:
            _pending_persist[kw] = intent
        _update_redis_health(False, f"learn Redis 写失败: {exc!r}")


async def _evict(need: int) -> None:
    """mirror 满 _MAX_ENTRIES 时按最旧 ts 淘汰 need 条。"""
    if not _mem_ts:
        return
    _require_init()
    oldest = sorted(_mem_ts, key=lambda k: _mem_ts[k])[:need]

    for kw in oldest:
        _mem_cache.pop(kw, None)
        _mem_ts.pop(kw, None)

    # degraded 时 _evict 也 fail-open：只做内存淘汰，不碰 Redis hot path（同 P0#2，
    # 否则满 mirror 期间每次 learn 都付 hdel timeout）。残留 Redis 旧条目靠 30 天 TTL /
    # 后续覆盖清理，恢复后不主动补删（可接受的设计代价）。
    if not _redis_healthy:
        return

    try:
        from core.redis_client import get_redis
        r = await get_redis()
        if oldest:
            await asyncio.wait_for(r.hdel(_REDIS_KW_KEY, *oldest), timeout=_REDIS_OP_TIMEOUT)
            await asyncio.wait_for(r.hdel(_REDIS_TS_KEY, *oldest), timeout=_REDIS_OP_TIMEOUT)
    except Exception:
        _logger.warning("Redis 淘汰关键词缓存失败", exc_info=True)


def cache_size() -> int:
    """主 mirror 缓存条数（不含 _pending_persist）。"""
    return len(_mem_cache)


def pending_size() -> int:
    """_pending_persist 当前条数（≠ 0 表示 Redis 曾失败且未完全恢复）。"""
    return len(_pending_persist)


def is_redis_healthy() -> bool:
    """当前 Redis 健康状态（监控 endpoint / 测试观测用）。"""
    return _redis_healthy


# ── 降级 / 恢复 状态机 + ALERT 日志 ─────────────────


def _update_redis_health(healthy: bool, reason: str) -> None:
    """统一处理 healthy/degraded 状态切换 + 每次都打 [ALERT]。

    日志字段（5/27 alert 规则消费侧用）：
    - severity=high：跨状态边界（healthy↔degraded transition）
    - severity=medium：已 degraded 期间持续失败（continuous，规则可按 rate 去抖）
    """
    global _redis_healthy
    is_transition = _redis_healthy != healthy
    if is_transition:
        _redis_healthy = healthy

    if healthy and is_transition:
        # degraded → healthy 切换（flush 已在 _try_recover 完成，这里只 log）
        _logger.error(
            "[ALERT][intent_cache] severity=high state=transition healthy=true "
            "reason=%s mirror=%d pending=%d",
            reason, len(_mem_cache), len(_pending_persist),
        )
    elif not healthy:
        severity = "high" if is_transition else "medium"
        state = "transition" if is_transition else "continuous"
        _logger.error(
            "[ALERT][intent_cache] severity=%s state=%s healthy=false "
            "reason=%s mirror=%d pending=%d",
            severity, state, reason, len(_mem_cache), len(_pending_persist),
        )


async def _try_recover(redis_conn, trigger: str) -> None:
    """从 degraded 尝试恢复：循环 flush _pending_persist 回 Redis，**清空后才**切 healthy。

    不变式（PR review 第 2 轮 P0#1）：`healthy ⇒ pending_size == 0`。
    旧实现 flush 一轮 snapshot 后无条件标 healthy —— 但 await pipe.execute 期间并发 learn
    写进 pending 的新 kw 不在 snapshot 内，pop 后残留；而恢复 trigger gated on
    `not _redis_healthy`，一旦误标 healthy，残留 kw 永不再 flush → 重启 / TTL 过期静默
    丢失训练数据。

    修复：每轮 re-snapshot 当前 pending（含上一轮 await 期间并发新写）flush + pop，
    循环到 pending 真正清空再标 healthy。
    - flush 期间 Redis 又挂 → 保持 degraded，pending 完整保留，下次健康检查重试。
    - 持续高并发写打满 `_RECOVER_MAX_ROUNDS` 仍非空 → 保持 degraded（不标 healthy），
      让下次健康检查 / 后续 flush 续刷；绝不在 pending 残留时标 healthy。
    """
    flushed_total = 0
    for _ in range(_RECOVER_MAX_ROUNDS):
        pending = list(_pending_persist.items())
        if not pending:
            break

        now_str = str(time.time())
        pipe = redis_conn.pipeline()
        for kw, intent in pending:
            pipe.hset(_REDIS_KW_KEY, kw, intent)
            pipe.hset(_REDIS_TS_KEY, kw, now_str)
        try:
            await asyncio.wait_for(pipe.execute(), timeout=_REDIS_OP_TIMEOUT)
        except Exception as exc:
            # flush 失败 → 保持 degraded，pending 不动，等下次重试
            _logger.error(
                "[ALERT][intent_cache] severity=high state=recovery-failed "
                "trigger=%s err=%r pending=%d",
                trigger, exc, len(_pending_persist),
            )
            return

        # flush 成功 → mirror 同步 + 只 pop 本轮 snapshot 里的（保留并发期间新写，下轮再刷）
        now = time.time()
        for kw, intent in pending:
            _mem_cache[kw] = intent
            _mem_ts[kw] = now
            _pending_persist.pop(kw, None)
        flushed_total += len(pending)

    # 关键：只在 pending 真正清空才切 healthy；否则保持 degraded 等下次 flush
    if _pending_persist:
        _logger.warning(
            "[intent_cache] recover 未清空 pending（残留 %d）保持 degraded，"
            "trigger=%s flushed=%d 等下次健康检查续刷",
            len(_pending_persist), trigger, flushed_total,
        )
        return
    _update_redis_health(True, f"{trigger} flushed={flushed_total}")


# ── 健康检查后台 task（30s 间隔）───────────────────


async def _health_check_loop() -> None:
    """每 _HEALTH_CHECK_INTERVAL 秒 ping Redis；状态变化时触发 mark/recover。

    主循环每 iteration 内 try/except 兜住所有非 cancel 异常，task 永不死。
    """
    from core.redis_client import get_redis

    while True:
        try:
            await asyncio.sleep(_HEALTH_CHECK_INTERVAL)
        except asyncio.CancelledError:
            return
        try:
            r = await get_redis()
            await asyncio.wait_for(r.ping(), timeout=_REDIS_OP_TIMEOUT)
            if not _redis_healthy:
                await _try_recover(r, trigger="health-check")
        except asyncio.CancelledError:
            return
        except Exception as exc:
            _update_redis_health(False, f"health-check ping 失败: {exc!r}")


async def start_health_check() -> asyncio.Task:
    """lifespan startup hook：创建并返回健康检查 task；幂等。"""
    global _health_check_task
    if _health_check_task is not None and not _health_check_task.done():
        return _health_check_task
    _health_check_task = asyncio.create_task(
        _health_check_loop(), name="intent_cache.health_check",
    )
    _logger.info("intent_cache 健康检查已启动（间隔 %ds）", _HEALTH_CHECK_INTERVAL)
    return _health_check_task


async def stop_health_check() -> None:
    """lifespan shutdown hook：cancel + await 取消；幂等。"""
    global _health_check_task
    task = _health_check_task
    _health_check_task = None
    if task is None or task.done():
        return
    task.cancel()
    try:
        await task
    except (asyncio.CancelledError, Exception):
        pass
