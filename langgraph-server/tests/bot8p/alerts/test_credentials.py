import pytest
from apps.bot8p.alerts.credentials import (
    encrypt_token, decrypt_token, CredentialError, register_key, set_active_key_id,
    scopes_for, recompute_scope, refresh_expiring, ALL_POSSIBLE_SCOPES,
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


# ── M2-F7：scope 重算 + U9 上游吊销（fail-closed）+ 临期续签 ──────────────────────


class _FakeConn:
    """单测用假 conn（不接真 DB）：execute/fetchrow no-op，fetch 返回可配置行。

    无 .transaction()，故 recompute_scope 退化为直接 execute（设计上兼容）。
    """

    def __init__(self, fetch_rows=None):
        self._fetch_rows = fetch_rows or []
        self.executed = []

    async def execute(self, *a, **k):
        self.executed.append((a, k))
        return "UPDATE 1"

    async def fetchrow(self, *a, **k):
        return None

    async def fetch(self, *a, **k):
        return self._fetch_rows


def test_scopes_for_mapping():
    # 单规则映射
    assert scopes_for({"device_offline"}) == {
        "read:devices", "read:threshold", "write:notification"}
    assert scopes_for({"revenue_drop"}) == {
        "read:kpi", "read:threshold", "write:notification"}
    assert scopes_for({"occupancy_anomaly"}) == {
        "read:kpi", "read:threshold", "write:notification"}
    # 全开 = 全集
    assert scopes_for({"device_offline", "revenue_drop", "occupancy_anomaly"}) == \
        ALL_POSSIBLE_SCOPES
    # 全关 → 空集
    assert scopes_for(set()) == set()


@pytest.mark.asyncio
async def test_revoke_must_call_u9_not_just_local_flag(monkeypatch):
    # #7：disable 全部规则后，read:kpi 等必须经 U9 上游吊销端点失效 —— 仅置本地 revoked 不足
    called = {"u9": False, "scopes": None}

    async def fake_revoke(store_id, scopes):
        called["u9"] = True
        called["scopes"] = list(scopes)
        return {"revoked": True}

    monkeypatch.setattr("apps.bot8p.alerts.credentials.revoke_via_u9", fake_revoke)
    await recompute_scope(_FakeConn(), store_id="S1", enabled_types=set())  # 全关
    assert called["u9"] is True, "本地 revoked 标志不足；必须调 U9 上游吊销端点"
    # 全关 → 4 个 scope 全部被吊销
    assert set(called["scopes"]) == ALL_POSSIBLE_SCOPES


@pytest.mark.asyncio
async def test_local_flag_only_revoke_is_insufficient(monkeypatch):
    # 反向：若实现只置本地 revoked 而不调 U9 —— 本测必须红（守 fail-closed 语义）
    async def boom(store_id, scopes):
        raise AssertionError("revoke_via_u9 必须被调用")

    monkeypatch.setattr("apps.bot8p.alerts.credentials.revoke_via_u9", boom)
    with pytest.raises(AssertionError):
        await recompute_scope(_FakeConn(), store_id="S1", enabled_types=set())


@pytest.mark.asyncio
async def test_recompute_revokes_only_removed_scopes(monkeypatch):
    # 仅启用 device_offline：保留 read:devices/read:threshold/write:notification，
    # 仅吊销不再需要的 read:kpi。
    set_active_key_id("A")
    called = {"scopes": None}

    async def fake_revoke(store_id, scopes):
        called["scopes"] = sorted(scopes)
        return {"revoked": True}

    monkeypatch.setattr("apps.bot8p.alerts.credentials.revoke_via_u9", fake_revoke)
    conn = _FakeConn()
    await recompute_scope(conn, store_id="S1", enabled_types={"device_offline"})
    assert called["scopes"] == ["read:kpi"]      # 唯一不再需要的 scope
    assert conn.executed, "新 scope 非空时应持久化（重签 + 落 scope_json）"


@pytest.mark.asyncio
async def test_recompute_full_enable_revokes_nothing(monkeypatch):
    # 全开 = 全集，removed 为空 → 不应调 U9 吊销
    set_active_key_id("A")
    called = {"u9": False}

    async def boom(store_id, scopes):
        called["u9"] = True
        raise AssertionError("removed 为空不应吊销")

    monkeypatch.setattr("apps.bot8p.alerts.credentials.revoke_via_u9", boom)
    await recompute_scope(
        _FakeConn(), store_id="S1",
        enabled_types={"device_offline", "revenue_drop", "occupancy_anomaly"},
    )
    assert called["u9"] is False


@pytest.mark.asyncio
async def test_recompute_propagates_revoke_failure(monkeypatch):
    # fail-closed：上游吊销失败必须抛出，不静默标记成功
    async def fail_revoke(store_id, scopes):
        raise RuntimeError("u9 down")

    monkeypatch.setattr("apps.bot8p.alerts.credentials.revoke_via_u9", fail_revoke)
    with pytest.raises(RuntimeError):
        await recompute_scope(_FakeConn(), store_id="S1", enabled_types=set())


@pytest.mark.asyncio
async def test_refresh_expiring_empty_returns_zero():
    # smoke：无临期行 → 0
    assert await refresh_expiring(_FakeConn(fetch_rows=[])) == 0
