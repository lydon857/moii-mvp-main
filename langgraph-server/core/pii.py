"""D8：PII 脱敏共享模块（手机号 / 身份证号）
- PHONE_RE / ID_RE 加词边界否决，避免误吞订单号 / 金额
- sanitize_for_audit：audit 写入前调用
- mask_pii_for_reply：responder 输出侧调用
"""
from __future__ import annotations
import re
from typing import Any

PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
ID_RE    = re.compile(r"(?<!\w)\d{17}[\dXx](?!\w)")

def _mask_phone(m: re.Match) -> str:
    s = m.group(0)
    return s[:3] + "****" + s[-4:]

def _mask_id(m: re.Match) -> str:
    s = m.group(0)
    return s[:6] + "********" + s[-4:]

def _walk(v: Any) -> Any:
    if isinstance(v, str):
        v = PHONE_RE.sub(_mask_phone, v)
        v = ID_RE.sub(_mask_id, v)
        return v
    if isinstance(v, dict):
        return {k: _walk(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_walk(x) for x in v]
    return v

def sanitize_for_audit(params: dict) -> dict:
    return _walk(params)

def mask_pii_for_reply(text: str) -> str:
    return _walk(text) if isinstance(text, str) else text
