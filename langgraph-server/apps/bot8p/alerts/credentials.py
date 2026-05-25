"""M2-T1.E：bot8p 单店上游凭据的对称加解密 —— AES-256-GCM，AAD 绑 store_id。

设计：
- nonce‖ciphertext‖tag 单一字节流落库（bot8p_store_credentials.access_token_encrypted）。
- AAD = store_id，防止把 A 店密文搬到 B 店行重放解密（跨店搬运失败）。
- KMS 抽象（mock 期 = 本地 keyring；real-switch PR 换真实 KMS client）。按 key_id
  持有多把密钥支持轮换：旧行用其行内 encryption_key_id 解析旧密钥，新写入用 active key_id。
- 任何失败只抛 CredentialError，不链原异常、不带明文（防 token 进栈/进日志）。
"""

from __future__ import annotations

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
