"""Guidance FSM — W4 C1

5 状态机，驱动 fault skill 多步故障引导。协议：
  docs/architecture/room_and_guidance_protocol.md §2

状态图：
    start -push step1-> waiting_user
    waiting_user -ack(success|skipped)-> advancing
    waiting_user -ack(failed, retry<2)-> waiting_user (retry++ 追问)
    waiting_user -ack(failed, retry>=2)-> escalating
    waiting_user -ack(escalate)-> escalating
    waiting_user -ack(timeout, on_timeout=auto_advance)-> advancing
    waiting_user -ack(timeout, on_timeout=prompt_again, retry<2)-> waiting_user
    advancing -has next step-> waiting_user
    advancing -last step-> ended(resolved)
    escalating -write escalate_events-> ended(escalated)
    ended: 终态，不可转出

设计要点：
- 纯函数 `transition` / `build_*_payload` 不访问 DB，方便单测
- 幂等键 (room_id, step_id, attempt_id) — state 内记录 last_attempt，重复调用返回上次响应
- YAML 结构见 §2.2；FSM 不 parse YAML（caller 传 dict）
- escalate_events 写表是 E1 的事，FSM 只返回 "need_escalate" 标记
"""

from __future__ import annotations

import logging
import secrets
import time
from datetime import datetime, timezone
from typing import Any

from memory import room_store

logger = logging.getLogger(__name__)


# ── 常量 ──────────────────────────────────────────

MAX_RETRY_PER_STEP = 2           # failed/timeout 循环上限，触发升级
DEFAULT_TIMEOUT_SEC = 30
DEFAULT_ON_TIMEOUT = "auto_advance"   # YAML 未指定时的默认

# FSM 实际可写入 state["fsm_state"] 的值：
# - start: 仅概念状态，build_initial_state 直接跳到 waiting_user（见上图）
# - waiting_user / ended: transition()/ _advance()/ _to_escalating() 实际会写入
# "advancing"/"escalating" 在状态图里是概念节点，运行时分别瞬间转为 waiting_user / ended，
# 不作为常量，防止误写入造成 `_validate_state` 通过但逻辑分支找不到的脏状态。
STATE_START = "start"
STATE_WAITING_USER = "waiting_user"
STATE_ENDED = "ended"

# ack.result 合法值
VALID_RESULTS = {"success", "failed", "skipped", "timeout", "escalate"}

# 终态原因
ENDED_RESOLVED = "resolved"
ENDED_ESCALATED = "escalated"
ENDED_ABANDONED = "abandoned"


# ── 异常 ──────────────────────────────────────────

class GuidanceFSMError(Exception):
    """FSM 转移错误基类"""


class InvalidStateError(GuidanceFSMError):
    """state 缺字段 / fsm_state 非法"""


class PersistenceError(GuidanceFSMError):
    """room_store 写 guidance_state 失败（room 未建、DB 挂等）

    触发：start_guidance / handle_ack 生成 step / 终态 payload 后
    update_guidance_state 返回 False。若吞掉继续返 payload，客户端拿到 payload
    但服务端没持久化 last_attempt_id / last_payload；同 attempt 重试会绕过入口
    幂等检查再走 escalate 分支（违背 E1 三层幂等设计），或下一次 ack 因
    state 缺失返回 `no_active_guidance`。
    """


class StepMismatchError(GuidanceFSMError):
    """ack 的 step_id 与当前 step_id 不一致（用户慢了一步）"""
    def __init__(self, expected: str, got: str):
        super().__init__(f"step mismatch: expected={expected} got={got}")
        self.expected = expected
        self.got = got


class InvalidAckResultError(GuidanceFSMError):
    """ack.result 不在 VALID_RESULTS"""


# ── 工具 ──────────────────────────────────────────

def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _calc_duration_sec(started_at: str | None) -> int:
    """从 ISO8601 'YYYY-MM-DDTHH:MM:SSZ' 算到现在的秒数；失败返回 0。"""
    if not started_at:
        return 0
    try:
        t0 = datetime.strptime(started_at, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc,
        )
        return max(0, int(time.time() - t0.timestamp()))
    except (ValueError, TypeError):
        return 0


def _gen_guidance_session_id(fault_id: str) -> str:
    return f"guidance-{fault_id}-{secrets.token_hex(3)}"


def _find_step(yaml: dict, step_id: str) -> tuple[dict, int] | None:
    """按 step_id 找到 step dict + 1-based index；找不到返回 None"""
    for i, step in enumerate(yaml.get("steps", []), start=1):
        if step.get("id") == step_id:
            return step, i
    return None


def _step_by_index(yaml: dict, index_1based: int) -> dict | None:
    steps = yaml.get("steps", [])
    if 1 <= index_1based <= len(steps):
        return steps[index_1based - 1]
    return None


# ── 纯函数：初始化 & payload 构造 ─────────────────

def build_initial_state(fault_yaml: dict, *, yaml_path: str = "") -> dict:
    """首次命中 fault skill → 造 guidance_state（FSM state = start → push step-1 后置 waiting_user）

    返回的 state 已经是 push step-1 之后的 `waiting_user`，caller 直接写 room_store。
    """
    fault_id = fault_yaml.get("id") or ""
    steps = fault_yaml.get("steps") or []
    if not fault_id or not steps:
        raise InvalidStateError(f"fault_yaml 缺 id/steps: id={fault_id!r} steps_len={len(steps)}")

    first = steps[0]
    now = _now_iso()
    return {
        "session_id": _gen_guidance_session_id(fault_id),
        "fsm_state": STATE_WAITING_USER,
        "fault_id": fault_id,
        "current_step_id": first.get("id"),
        "current_step_index": 1,
        "step_total": len(steps),
        "tried_step_ids": [],
        "retry_count_current_step": 0,
        "started_at": now,
        "last_ack_at": None,
        "last_attempt_id": None,         # 幂等键记忆
        "last_payload": None,            # 幂等重发返回
        "yaml_path": yaml_path,
    }


def build_step_payload(
    state: dict,
    fault_yaml: dict,
    *,
    room_id: str,
    intent: str = "fault",
    outer_session_id: str = "",
    prompt_again_hint: str | None = None,
) -> dict:
    """把当前 state 指向的 step 渲染成 A1 GuidanceStep payload（type:guidance）。"""
    idx = state["current_step_index"]
    step = _step_by_index(fault_yaml, idx)
    if step is None:
        raise InvalidStateError(f"step_index {idx} 超出 YAML 范围")

    instruction = step.get("instruction") or ""
    if prompt_again_hint:
        # prompt_again 分支：在原文前加一段追问语，不重写 YAML
        instruction = f"{prompt_again_hint}\n\n{instruction}"

    payload = {
        "session_id": state["session_id"],
        "fault_id": state["fault_id"],
        "step_id": step["id"],
        "step_index": idx,
        "step_total": state["step_total"],
        "instruction": instruction,
        "voice_instruction": step.get("voice_instruction") or "",
        "buttons": step.get("buttons") or _default_buttons(),
        "timeout_sec": int(step.get("timeout_sec") or DEFAULT_TIMEOUT_SEC),
        "on_timeout": step.get("on_timeout") or DEFAULT_ON_TIMEOUT,
        "ack_url": f"/v1/room/{room_id}/ack",
    }
    return {
        "type": "guidance",
        "intent": intent,
        "session_id": outer_session_id,
        "room_id": room_id,
        "payload": payload,
    }


def build_ended_payload(
    state: dict,
    *,
    room_id: str,
    ended_reason: str,
    summary: str = "",
    intent: str = "fault",
    outer_session_id: str = "",
) -> dict:
    """A1 guidance 终态响应（payload.ended=true）"""
    return {
        "type": "guidance",
        "intent": intent,
        "session_id": outer_session_id,
        "room_id": room_id,
        "payload": {
            "session_id": state["session_id"],
            "ended": True,
            "ended_reason": ended_reason,
            "summary": summary or _default_ended_summary(ended_reason),
        },
    }


def _calc_duration_sec(started_at: str | None) -> int:
    """计算从 started_at（ISO UTC 字符串）到现在的秒数；解析失败返 0。"""
    if not started_at:
        return 0
    try:
        t0 = datetime.strptime(started_at, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc,
        )
        return int(time.time() - t0.timestamp())
    except (ValueError, TypeError):
        return 0


def build_escalate_payload(
    state: dict,
    fault_yaml: dict,
    *,
    room_id: str,
    machine_no: str,
    escalate_event_id: int = 0,
    intent: str = "fault",
    outer_session_id: str = "",
) -> dict:
    """A1 type:escalate payload；escalate_event_id 由 E1 写表后回填（未写时传 0）"""
    escalate_yaml = fault_yaml.get("escalate") or {}
    duration_sec = _calc_duration_sec(state.get("started_at"))

    return {
        "type": "escalate",
        "intent": intent,
        "session_id": outer_session_id,
        "room_id": room_id,
        "payload": {
            "escalate_event_id": escalate_event_id,
            "fault_id": state["fault_id"],
            "machine_no": machine_no,
            "summary": escalate_yaml.get("summary") or "我已经把这事记下了，工作人员马上过来看。",
            "voice_summary": escalate_yaml.get("voice_summary") or "已记录，工作人员会过来。",
            "tried_step_ids": list(state.get("tried_step_ids") or []),
            "duration_sec": duration_sec,
            "suggested_action": escalate_yaml.get("suggested_action") or "",
        },
    }


def _default_buttons() -> list[dict]:
    return [
        {"id": "ok", "label": "搞定了", "result": "success"},
        {"id": "no", "label": "没用", "result": "failed"},
        {"id": "skip", "label": "跳过", "result": "skipped"},
    ]


def _default_ended_summary(reason: str) -> str:
    return {
        ENDED_RESOLVED: "搞定！故障已解决",
        ENDED_ESCALATED: "已帮你转人工，稍等",
        ENDED_ABANDONED: "这次先这样，有需要再叫我",
    }.get(reason, "")


# ── 纯函数：状态转移 ───────────────────────────────

def transition(
    state: dict,
    fault_yaml: dict,
    *,
    step_id: str,
    result: str,
) -> tuple[dict, str]:
    """核心转移函数 — 返回 (新 state, next_kind)。

    next_kind ∈:
      - "step"       → caller 调 build_step_payload；state.fsm_state = waiting_user
      - "prompt"     → 同 "step"，但 instruction 前贴追问（caller 传 prompt_again_hint）
      - "ended"      → caller 调 build_ended_payload (reason=resolved)；state.fsm_state = ended
      - "escalate"   → caller 调 build_escalate_payload + 写 escalate_events；state.fsm_state = ended

    不访问 DB；不修改传入 state（返回浅拷贝）。

    Raises:
        StepMismatchError: step_id 与 state.current_step_id 不匹配
        InvalidAckResultError: result 不合法
    """
    _validate_state(state)
    if result not in VALID_RESULTS:
        raise InvalidAckResultError(f"result={result!r} not in {VALID_RESULTS}")
    current_step_id = state["current_step_id"]
    if step_id != current_step_id:
        raise StepMismatchError(expected=current_step_id, got=step_id)

    if state["fsm_state"] == STATE_ENDED:
        # 终态幂等 — 返回上次 payload（caller 负责从 state.last_payload 取）
        return state, "terminal_noop"

    # 找当前步的 on_timeout 策略
    cur_step = _step_by_index(fault_yaml, state["current_step_index"]) or {}
    on_timeout = cur_step.get("on_timeout") or DEFAULT_ON_TIMEOUT

    new_state = dict(state)  # 浅拷贝
    new_state["last_ack_at"] = _now_iso()

    # 分支判定
    if result == "escalate":
        return _to_escalating(new_state, state["current_step_id"])

    if result in ("success", "skipped"):
        return _advance(new_state, fault_yaml)

    if result == "timeout":
        if on_timeout == "auto_advance":
            return _advance(new_state, fault_yaml)
        # prompt_again
        retry = new_state["retry_count_current_step"] + 1
        if retry >= MAX_RETRY_PER_STEP:
            return _to_escalating(new_state, state["current_step_id"])
        new_state["retry_count_current_step"] = retry
        # 保持 waiting_user，caller 走 prompt 分支
        return new_state, "prompt"

    # result == "failed"
    retry = new_state["retry_count_current_step"] + 1
    if retry >= MAX_RETRY_PER_STEP:
        return _to_escalating(new_state, state["current_step_id"])
    new_state["retry_count_current_step"] = retry
    return new_state, "prompt"


def _advance(new_state: dict, fault_yaml: dict) -> tuple[dict, str]:
    """推下一步；若无下一步则 ended(resolved)"""
    tried = list(new_state.get("tried_step_ids") or [])
    if new_state["current_step_id"] not in tried:
        tried.append(new_state["current_step_id"])
    new_state["tried_step_ids"] = tried
    new_state["retry_count_current_step"] = 0

    next_idx = new_state["current_step_index"] + 1
    total = new_state["step_total"]
    if next_idx > total:
        new_state["fsm_state"] = STATE_ENDED
        new_state["current_step_index"] = total  # 定格在最后一步
        return new_state, "ended"

    next_step = _step_by_index(fault_yaml, next_idx)
    if next_step is None:
        # YAML 声明的 step_total 和实际 steps[] 长度不一致，保守降级
        new_state["fsm_state"] = STATE_ENDED
        return new_state, "ended"

    new_state["fsm_state"] = STATE_WAITING_USER
    new_state["current_step_id"] = next_step.get("id")
    new_state["current_step_index"] = next_idx
    return new_state, "step"


def _to_escalating(new_state: dict, current_step_id: str) -> tuple[dict, str]:
    """转 escalating（之后立刻 end，FSM 不停留 escalating）"""
    tried = list(new_state.get("tried_step_ids") or [])
    if current_step_id not in tried:
        tried.append(current_step_id)
    new_state["tried_step_ids"] = tried
    new_state["fsm_state"] = STATE_ENDED  # 写 escalate_events 由 caller；FSM 这边 end
    return new_state, "escalate"


def _validate_state(state: dict) -> None:
    for k in ("session_id", "fsm_state", "fault_id",
              "current_step_id", "current_step_index", "step_total"):
        if k not in state:
            raise InvalidStateError(f"state 缺字段: {k}")
    if state["fsm_state"] not in (STATE_START, STATE_WAITING_USER, STATE_ENDED):
        raise InvalidStateError(f"fsm_state 非法: {state['fsm_state']!r}")


# ── DB-bound 封装 ──────────────────────────────────

async def start_guidance(
    *,
    room_id: str,
    fault_yaml: dict,
    yaml_path: str = "",
    intent: str = "fault",
    outer_session_id: str = "",
) -> dict:
    """命中 fault skill + YAML 加载成功 → 起 guidance session + push step-1

    写 guidance_state 到 user_sessions.room_id 对应行，返回 A1 GuidanceStep 响应。
    """
    from engine import guidance_metrics  # 避循环

    state = build_initial_state(fault_yaml, yaml_path=yaml_path)
    payload = build_step_payload(
        state, fault_yaml,
        room_id=room_id, intent=intent, outer_session_id=outer_session_id,
    )
    state["last_payload"] = payload
    ok = await room_store.update_guidance_state(room_id, state)
    if not ok:
        # 不再吞 warning 继续返 payload：客户端拿 step 1 但服务端没 state，
        # 下一轮 ack 会找不到 guidance，体验断裂。让上层（dispatcher）回
        # 原 fault skill 或提示用户。
        logger.error(
            "start_guidance: room_id=%s update_guidance_state 返 False；"
            "拒返 payload，调用方应回退旧 skill",
            room_id,
        )
        raise PersistenceError(
            f"room_id={room_id} 无法写入 guidance_state（room 不存在或 DB 故障）"
        )
    # F3 observability：成功起 session 才埋点（失败已 raise）
    guidance_metrics.record_session_started(state.get("fault_id") or "")
    return payload


async def handle_ack(
    *,
    room_id: str,
    step_id: str,
    attempt_id: str,
    result: str,
    machine_no: str,
    fault_yaml: dict,
    intent: str = "fault",
    outer_session_id: str = "",
) -> dict:
    """收 ack → 算下一步/终态/升级 → 写 state → 返回 A1 payload

    幂等：同 (step_id, attempt_id) 重发命中 state.last_attempt_id 直接回放 last_payload。
    escalate 分支由 E1 (#93) 写 escalate_events，写失败 payload.escalate_event_id=0 不阻塞。

    Raises:
        GuidanceFSMError: room 未起 guidance / step_mismatch / invalid result
    """
    from memory import escalate_store  # 避开循环 import（store 也读 db_pool）
    from engine import guidance_metrics

    row = await room_store.get_room_by_id(room_id)
    if row is None or not row.get("guidance_state"):
        raise GuidanceFSMError("no_active_guidance")
    state = row["guidance_state"]
    inner_session_id_db = row.get("session_id")  # user_sessions.id

    # ── 幂等：同 attempt 重发 ──
    last_attempt = state.get("last_attempt_id")
    if last_attempt and last_attempt == attempt_id and state.get("last_payload"):
        logger.info("handle_ack: 幂等重发命中 room=%s attempt=%s", room_id, attempt_id)
        return state["last_payload"]

    # 计算上一步耗时：上次 ack（或 start）到现在
    prev_marker = state.get("last_ack_at") or state.get("started_at")
    step_dur = _calc_duration_sec(prev_marker)

    new_state, kind = transition(state, fault_yaml, step_id=step_id, result=result)
    new_state["last_attempt_id"] = attempt_id

    # 记录本步耗时（无论 kind 是什么，用户实际花了这么久）
    guidance_metrics.record_step_duration(
        new_state.get("fault_id") or "", step_id, step_dur,
    )
    # timeout result → 单独记一笔 timeout 计数
    if result == "timeout":
        guidance_metrics.record_session_timeout(new_state.get("fault_id") or "")

    if kind == "step":
        payload = build_step_payload(
            new_state, fault_yaml,
            room_id=room_id, intent=intent, outer_session_id=outer_session_id,
        )
    elif kind == "prompt":
        hint = f"第 {new_state['retry_count_current_step']} 次了，再试一下："
        payload = build_step_payload(
            new_state, fault_yaml,
            room_id=room_id, intent=intent, outer_session_id=outer_session_id,
            prompt_again_hint=hint,
        )
    elif kind == "ended":
        payload = build_ended_payload(
            new_state, room_id=room_id, ended_reason=ENDED_RESOLVED,
            intent=intent, outer_session_id=outer_session_id,
        )
        guidance_metrics.record_session_resolved(new_state.get("fault_id") or "")
    elif kind == "escalate":
        # 先写 escalate_events 拿 id，再渲染 payload（id=0 表示写表失败/降级）
        # 传 client_attempt_id 做幂等去重：同 (room_id, attempt_id) 重试不会重复派单。
        # 即便后续 update_guidance_state / clear_guidance_state 失败，DB UNIQUE 兜底；
        # 重试拿到的是同一个 escalate_event_id，不会产生第二条 pending event。
        escalate_yaml = fault_yaml.get("escalate") or {}
        duration_sec = _calc_duration_sec(new_state.get("started_at"))
        event_id = await escalate_store.create_event(
            session_id=inner_session_id_db,
            room_id=room_id,
            fault_id=new_state.get("fault_id") or "",
            machine_no=machine_no or None,
            tried_step_ids=list(new_state.get("tried_step_ids") or []),
            duration_sec=duration_sec,
            suggested_action=escalate_yaml.get("suggested_action") or "",
            client_attempt_id=attempt_id,
        ) or 0
        payload = build_escalate_payload(
            new_state, fault_yaml,
            room_id=room_id, machine_no=machine_no,
            escalate_event_id=event_id,
            intent=intent, outer_session_id=outer_session_id,
        )
        guidance_metrics.record_session_escalated(new_state.get("fault_id") or "")
    else:
        # terminal_noop — 回放 last_payload，若 state.ended 无 payload 则退化到 ended
        payload = state.get("last_payload") or build_ended_payload(
            new_state, room_id=room_id, ended_reason=ENDED_RESOLVED,
            intent=intent, outer_session_id=outer_session_id,
        )

    new_state["last_payload"] = payload

    # 写 state 或清 state
    if kind in ("ended", "escalate"):
        # 终态：先持久化 state（含 last_attempt_id + last_payload），再 clear。
        # 顺序保证：clear 失败时 state 仍带终态标记，客户端同 attempt 重试会命中
        # 入口幂等检查（last_attempt == attempt_id 直接 return last_payload），
        # 不会重新走到 escalate 分支。即便 clear 持续失败，孤儿 GC（F3）兜底回收。
        ok = await room_store.update_guidance_state(room_id, new_state)
        if not ok:
            # 终态 update 静默失败 + clear 也失败时，同 attempt 重试会再走
            # escalate 分支（last_attempt_id 没落表，入口幂等检查失效），绕过
            # E1 三层幂等设计。拒返让上层重试，避免重复派单。
            logger.error(
                "handle_ack: room_id=%s 终态 update_guidance_state 返 False（kind=%s）；"
                "拒返 payload 避免 last_attempt_id 缺失导致重试再次走 escalate",
                room_id, kind,
            )
            raise PersistenceError(
                f"room_id={room_id} 终态写入失败（kind={kind}）"
            )
        await room_store.clear_guidance_state(room_id)
    else:
        ok = await room_store.update_guidance_state(room_id, new_state)
        if not ok:
            # 和 start_guidance 同样语义：写失败不吞，让上层看见
            logger.error(
                "handle_ack: room_id=%s update_guidance_state 返 False；"
                "当前步已生成但未持久化，拒返以免后续 ack 找不到 state",
                room_id,
            )
            raise PersistenceError(
                f"room_id={room_id} 写 guidance_state 失败（推进步 {new_state.get('step_index')}）"
            )

    return payload


async def abandon_orphan(room_id: str, *, outer_session_id: str = "") -> dict | None:
    """孤儿 GC 调用 — 把 `waiting_user` 超时的 room 转 ended(abandoned)。

    返回端侧可下发的终态 payload（F3 如要推通知可用），或 None（room 无 guidance）。
    不写 escalate_events。
    """
    row = await room_store.get_room_by_id(room_id)
    if row is None or not row.get("guidance_state"):
        return None
    state = dict(row["guidance_state"])
    state["fsm_state"] = STATE_ENDED
    payload = build_ended_payload(
        state, room_id=room_id, ended_reason=ENDED_ABANDONED,
        outer_session_id=outer_session_id,
    )
    await room_store.clear_guidance_state(room_id)
    return payload
