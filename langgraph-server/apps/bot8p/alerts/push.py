from __future__ import annotations

import asyncio
from dataclasses import dataclass

from core.pii import mask_pii_for_reply
from apps.bot8p.alerts.rules.base import safe_format
from apps.bot8p.upstream import notification_client

_DEFAULT_RETRY_SLEEPS = (1, 5, 15)
_MAX_LEN = 200


@dataclass(frozen=True)
class PushResult:
    status: str             # sent | failed
    push_id: str | None
    channels_succeeded: list[str]
    reason: str | None


def render_and_sanitize(rendered: str, params: dict) -> str:
    """出口安全：先脱敏 PII，再反注入（转义 + 长度截断 + 剥控制字符/换行）。"""
    text = mask_pii_for_reply(rendered)
    text = (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
    text = "".join(ch for ch in text if ch == " " or ord(ch) >= 0x20)
    return text[:_MAX_LEN]


async def _client_push(payload: dict) -> dict:
    return await notification_client.push(payload)


async def send(ev, client=None, _retry_sleeps=_DEFAULT_RETRY_SLEEPS) -> PushResult:
    # P2.1：client 注入点——传入则用注入的推送 callable（real client / 测试隔离），
    # 否则走模块级 _client_push（默认 mock 上游）。
    pusher = client or _client_push
    # P2.2：模板渲染失败不再炸 tick/recovery，转 failed 落地（行仍可审计/查问）。
    rendered, ok = safe_format(ev.body_template, ev.body_params)
    if not ok:
        return PushResult("failed", None, [], "render_error")
    body = render_and_sanitize(rendered, ev.body_params)
    payload = {"site_id": ev.snapshot.get("site_id"), "alert_id": ev.alert_id,
               "rule_type": ev.rule_type, "severity": ev.severity,
               "title": render_and_sanitize(ev.title, {}), "body": body,
               "triggered_at": ev.triggered_at}
    last_reason = None
    for i, sleep_s in enumerate(_retry_sleeps):
        try:
            resp = await pusher(payload)
            if resp.get("success") is True:
                return PushResult("sent", resp.get("push_id"),
                                  resp.get("channels_succeeded", []), None)
            last_reason = resp.get("reason", "success_false")
            if not _retriable(last_reason):
                break
        except Exception as e:
            last_reason = type(e).__name__
        if i < len(_retry_sleeps) - 1 and sleep_s:
            await asyncio.sleep(sleep_s)
    return PushResult("failed", None, [], last_reason)


def _retriable(reason: str) -> bool:
    return reason not in ("4xx", "store_not_authorized")
