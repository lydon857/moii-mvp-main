import pytest
from apps.bot8p.alerts.credentials import (
    encrypt_token, decrypt_token, CredentialError, register_key, set_active_key_id,
)

# 测试用：注册两把 KMS 密钥（mock keyring）
register_key("A", b"\x00" * 32)
register_key("B", b"\x11" * 32)


def test_roundtrip_with_aad_store_id():
    blob = encrypt_token("secret-tok", store_id="S1", key_id="A")
    assert decrypt_token(blob, store_id="S1", key_id="A") == "secret-tok"


def test_aad_mismatch_rejects_cross_store_replay():
    blob = encrypt_token("secret-tok", store_id="S1", key_id="A")
    with pytest.raises(CredentialError):       # AAD 绑 store_id，跨店搬运失败
        decrypt_token(blob, store_id="S2", key_id="A")


def test_nonce_is_unique_per_encryption():
    a = encrypt_token("t", store_id="S1", key_id="A")
    b = encrypt_token("t", store_id="S1", key_id="A")
    assert a[:12] != b[:12]                     # nonce 每次随机


def test_row_under_old_key_id_still_decrypts_after_rotation():
    # Sec-M3：A 加密的行，在 B 成为 active 后仍能解密（按行 key_id 解析旧密钥）
    blob = encrypt_token("old-secret", store_id="S1", key_id="A")
    set_active_key_id("B")                       # 轮换：新写入用 B
    assert decrypt_token(blob, store_id="S1", key_id="A") == "old-secret"   # 旧行用其 key_id=A
    new_blob = encrypt_token("new-secret", store_id="S1", key_id="B")       # 新行用 active=B
    assert decrypt_token(new_blob, store_id="S1", key_id="B") == "new-secret"


def test_token_never_in_repr_or_error(caplog):
    # 真 token 加密后篡改一字节使解密失败 —— 验证明文绝不出现在异常文本/日志中
    secret = "tok-SUPERSECRET-do-not-leak"
    blob = bytearray(encrypt_token(secret, store_id="S1", key_id="A"))
    blob[-1] ^= 0xFF                              # 破坏 tag，强制 InvalidTag
    with caplog.at_level("DEBUG"):
        with pytest.raises(CredentialError) as ei:
            decrypt_token(bytes(blob), store_id="S1", key_id="A")
    assert secret not in str(ei.value)           # 异常文本不含明文
    assert secret not in caplog.text             # 日志不含明文
