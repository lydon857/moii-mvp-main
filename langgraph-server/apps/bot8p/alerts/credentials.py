"""M2-T1.E：bot8p 单店上游凭据的对称加解密 —— AES-256-GCM，AAD 绑 store_id。

设计：
- nonce‖ciphertext‖tag 单一字节流落库（bot8p_store_credentials.access_token_encrypted）。
- AAD = store_id，防止把 A 店密文搬到 B 店行重放解密（跨店搬运失败）。
- KMS 抽象（mock 期 = 本地 keyring；real-switch PR 换真实 KMS client）。按 key_id
  持有多把密钥支持轮换：旧行用其行内 encryption_key_id 解析旧密钥，新写入用 active key_id。
- 任何失败只抛 CredentialError，不链原异常、不带明文（防 token 进栈/进日志）。
"""

from __future__ import annotations

import json
import os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_NONCE_LEN = 12

# KMS 抽象（mock 期 = 本地 keyring；real-switch PR 换 KMS client）。按 key_id 持有多把密钥，
# 支持轮换：旧行用其行内 encryption_key_id 解析旧密钥，新行用 active key_id。
_KEYRING: dict[str, bytes] = {}
_active_key_id: str | None = None


class CredentialError(Exception):
    """解密失败 / AAD 不匹配 / key_id 未知 —— 不泄露明文。"""


def register_key(key_id: str, key: bytes) -> None:
    # 边界校验：AES-GCM 仅接受 128/192/256-bit 密钥。注册期 fail-fast（misprovisioned
    # KMS DEK 是真实风险面），避免延迟到首次 encrypt 才抛 cryptography 原始 ValueError。
    if len(key) not in (16, 24, 32):
        raise CredentialError("key must be 16/24/32 bytes")
    _KEYRING[key_id] = key


def set_active_key_id(key_id: str) -> None:
    global _active_key_id
    if key_id not in _KEYRING:
        raise CredentialError("unknown active key_id")
    _active_key_id = key_id


def active_key_id() -> str:
    if _active_key_id is None:
        raise CredentialError("no active key_id")
    return _active_key_id


def _resolve_key(key_id: str) -> bytes:
    try:
        return _KEYRING[key_id]                 # real：KMS decrypt-DEK by key_id
    except KeyError:
        raise CredentialError("unknown key_id") from None


def encrypt_token(token: str, store_id: str, key_id: str) -> bytes:
    key = _resolve_key(key_id)                  # 调用方传 active_key_id()（新写入）或行内 key_id
    nonce = os.urandom(_NONCE_LEN)              # 每次唯一（GCM nonce 复用即灾难）
    ct = AESGCM(key).encrypt(nonce, token.encode("utf-8"), store_id.encode("utf-8"))
    return nonce + ct                           # nonce‖ciphertext‖tag


def decrypt_token(blob: bytes, store_id: str, key_id: str) -> str:
    # key_id 来自该行 bot8p_store_credentials.encryption_key_id —— 轮换后旧行仍解得开
    try:
        key = _resolve_key(key_id)
        nonce, ct = blob[:_NONCE_LEN], blob[_NONCE_LEN:]
        pt = AESGCM(key).decrypt(nonce, ct, store_id.encode("utf-8"))  # AAD 绑 store_id
        return pt.decode("utf-8")
    except CredentialError:
        raise
    except Exception:
        raise CredentialError("decrypt failed") from None  # 不链原异常（防明文进栈）


# ── M2-F7：scope 随 enabled 重算 + U9 上游吊销 + 临期续签 ──────────────────────
#
# 本期 scope 全集（4 个）：3 read + 1 write。enabled 规则集决定需要哪些 scope，
# 不再需要的 scope 必须经 U9 上游吊销端点失效 —— 仅置本地 revoked 标志不足（fail-closed）。

ALL_POSSIBLE_SCOPES = {"read:devices", "read:kpi", "read:threshold", "write:notification"}

# 规则 → 该规则消费的数据 scope（thresholds 来自 U3 / push 走 notification 由下方统一补）。
_RULE_SCOPES: dict[str, set[str]] = {
    "device_offline": {"read:devices"},
    "revenue_drop": {"read:kpi"},
    "occupancy_anomaly": {"read:kpi"},
}


def scopes_for(enabled_types: set[str]) -> set[str]:
    """enabled 规则集 → 需授予的 scope 全集（empty enabled → empty scope）。"""
    scopes: set[str] = set()
    for rule_type in enabled_types:
        scopes |= _RULE_SCOPES.get(rule_type, set())
    if enabled_types:
        # 任一规则启用即需 read:threshold（U3 阈值）+ write:notification（推送）。
        scopes |= {"read:threshold", "write:notification"}
    return scopes


def _service_token() -> str:
    # mock 期占位；real-switch PR 换真实 service principal token。绝不落日志/异常。
    return os.environ.get("BOT8P_U9_SERVICE_TOKEN", "mock-service-token")


async def revoke_via_u9(store_id: str, scopes: list[str] | set[str]) -> dict:
    """委派 U9 上游吊销端点失效 store 旧 token 的指定 scope（非仅本地 flag）。

    模块级以便测试 monkeypatch apps.bot8p.alerts.credentials.revoke_via_u9。
    """
    from apps.bot8p.upstream import auth_client

    return await auth_client.revoke_store_tokens(
        _service_token(), store_id, sorted(scopes)
    )


async def _maybe_transaction(conn):
    """若 conn 提供 .transaction()（真 asyncpg）则进事务；否则返回 None（兼容 fake conn）。"""
    txn_factory = getattr(conn, "transaction", None)
    if txn_factory is None:
        return None
    return txn_factory()


async def recompute_scope(conn, store_id: str, enabled_types: set[str]) -> None:
    """enabled 变更后重算 scope：吊销不再需要的 scope（U9 上游）+ 重签/持久化新 scope。

    fail-closed：removed = ALL_POSSIBLE_SCOPES - new_scopes，非空必先 await revoke_via_u9。
    revoke 失败则抛出（不静默标记成功）—— 调用方据此得知吊销未发生。

    revoke 决策只依赖 enabled_types（不依赖 DB 读），故兼容单测 fake conn。
    """
    new_scopes = scopes_for(enabled_types)
    removed = ALL_POSSIBLE_SCOPES - new_scopes

    # ① fail-closed：先经 U9 上游吊销不再需要的 scope（失败即抛，绝不静默成功）。
    if removed:
        await revoke_via_u9(store_id, sorted(removed))

    # ② 重签 + 持久化新 scope（与吊销同事务；fake conn 无 .transaction() 时退化为直接 execute）。
    txn = await _maybe_transaction(conn)
    if txn is not None:
        async with txn:
            await _persist_recomputed_scope(conn, store_id, new_scopes)
    else:
        await _persist_recomputed_scope(conn, store_id, new_scopes)


async def _persist_recomputed_scope(conn, store_id: str, new_scopes: set[str]) -> None:
    if not new_scopes:
        # 全关 → 无任何 scope：本地标记 revoked（上游 scope 已在 recompute_scope 中吊销）。
        await conn.execute(
            "UPDATE bot8p_store_credentials "
            "SET scope_json = $1::jsonb, revoked = TRUE, last_refreshed_at = NOW() "
            "WHERE store_id = $2",
            json.dumps([], ensure_ascii=False),
            store_id,
        )
        return

    # 新 scope 非空：经 U9 重签 token，落新密文 + scope + 续期。
    from apps.bot8p.upstream import auth_client

    scope_list = sorted(new_scopes)
    resp = await auth_client.exchange_store_tokens(
        _service_token(), [store_id], scope_list
    )
    token_row = _token_for_store(resp, store_id)
    key_id = active_key_id()
    blob = encrypt_token(token_row["access_token"], store_id, key_id)
    await conn.execute(
        "UPDATE bot8p_store_credentials SET "
        "access_token_encrypted = $1, encryption_key_id = $2, scope_json = $3::jsonb, "
        "expires_at = $4, revoked = FALSE, last_refreshed_at = NOW(), "
        "refresh_failure_count = 0 "
        "WHERE store_id = $5",
        blob, key_id, json.dumps(scope_list, ensure_ascii=False),
        token_row.get("expires_at"), store_id,
    )


def _token_for_store(resp: dict, store_id: str) -> dict:
    for t in resp.get("tokens", []):
        if t.get("site_id") == store_id:
            return t
    raise CredentialError("U9 returned no token for store")  # 不带 token/明文


async def refresh_expiring(conn) -> int:
    """临期续签：expires_at < now()+1h 且未吊销的行，经 U9 重签并更新密文/过期/续签时间。

    返回续签条数。DB-backed（集成测试 CI-only）；单测以 fake conn 返回空列表 → 0。
    """
    rows = await conn.fetch(
        "SELECT store_id, encryption_key_id, scope_json FROM bot8p_store_credentials "
        "WHERE expires_at < now() + interval '1 hour' AND revoked = FALSE"
    )
    if not rows:
        return 0

    from apps.bot8p.upstream import auth_client

    refreshed = 0
    for row in rows:
        store_id = row["store_id"]
        scope_raw = row["scope_json"]
        scope_list = json.loads(scope_raw) if isinstance(scope_raw, str) else list(scope_raw or [])
        resp = await auth_client.exchange_store_tokens(
            _service_token(), [store_id], scope_list
        )
        token_row = _token_for_store(resp, store_id)
        key_id = active_key_id()
        blob = encrypt_token(token_row["access_token"], store_id, key_id)
        await conn.execute(
            "UPDATE bot8p_store_credentials SET "
            "access_token_encrypted = $1, encryption_key_id = $2, expires_at = $3, "
            "last_refreshed_at = NOW(), refresh_failure_count = 0 "
            "WHERE store_id = $4",
            blob, key_id, token_row.get("expires_at"), store_id,
        )
        refreshed += 1
    return refreshed
