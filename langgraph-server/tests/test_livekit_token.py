"""W4 H0 (#94) — POST /v1/livekit/token 端点测试

不接真 LiveKit server SDK，import 走桩；只验路由行为：
- LIVEKIT_ENABLED=false → 503
- 凭证缺失 → 500
- 缺 site_id / machine_no → 400
- 正常 → 调 lk_api.AccessToken 链式构造，返回 url + token + room + identity
"""

from __future__ import annotations

import sys
import types
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient


def _install_fake_livekit() -> MagicMock:
    """注入桩 livekit.api 模块，返回 AccessToken mock 便于断言。"""
    fake_token = MagicMock()
    fake_token.with_identity.return_value = fake_token
    fake_token.with_name.return_value = fake_token
    fake_token.with_ttl.return_value = fake_token
    fake_token.with_grants.return_value = fake_token
    fake_token.to_jwt.return_value = "FAKE.JWT.TOKEN"

    fake_access_token_cls = MagicMock(return_value=fake_token)
    fake_video_grants_cls = MagicMock()

    fake_api = types.ModuleType("livekit.api")
    fake_api.AccessToken = fake_access_token_cls
    fake_api.VideoGrants = fake_video_grants_cls

    fake_pkg = types.ModuleType("livekit")
    fake_pkg.api = fake_api

    sys.modules["livekit"] = fake_pkg
    sys.modules["livekit.api"] = fake_api
    return fake_access_token_cls


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr("core.config.LIVEKIT_ENABLED", True)
    monkeypatch.setattr("core.config.LIVEKIT_API_KEY", "key-abc")
    monkeypatch.setattr("core.config.LIVEKIT_API_SECRET", "secret-xyz")
    monkeypatch.setattr("core.config.LIVEKIT_URL", "ws://livekit:7880")
    monkeypatch.setattr("core.config.LIVEKIT_TOKEN_TTL_SEC", 600)
    # 默认 deploy site_id 为空，等于关闭多店隔离检查；单个测试想开启就自己 patch
    monkeypatch.setattr("core.config.UPSTREAM_AUTH_USERNAME", "")

    # 重新 import 模块，让它读最新 monkeypatch 的 module-level 常量
    import importlib
    import apps.moii.api_livekit as livekit_mod
    importlib.reload(livekit_mod)

    app = FastAPI()
    app.include_router(livekit_mod.router)
    return TestClient(app)


@pytest.fixture
def client_with_deploy_site_id(monkeypatch):
    """UPSTREAM_AUTH_USERNAME=store-1 → 多店隔离生效"""
    monkeypatch.setattr("core.config.LIVEKIT_ENABLED", True)
    monkeypatch.setattr("core.config.LIVEKIT_API_KEY", "key-abc")
    monkeypatch.setattr("core.config.LIVEKIT_API_SECRET", "secret-xyz")
    monkeypatch.setattr("core.config.LIVEKIT_URL", "ws://livekit:7880")
    monkeypatch.setattr("core.config.LIVEKIT_TOKEN_TTL_SEC", 600)
    monkeypatch.setattr("core.config.UPSTREAM_AUTH_USERNAME", "store-1")

    import importlib
    import apps.moii.api_livekit as livekit_mod
    importlib.reload(livekit_mod)

    app = FastAPI()
    app.include_router(livekit_mod.router)
    return TestClient(app)


def test_returns_503_when_disabled(monkeypatch):
    monkeypatch.setattr("core.config.LIVEKIT_ENABLED", False)
    import importlib
    import apps.moii.api_livekit as livekit_mod
    importlib.reload(livekit_mod)

    app = FastAPI()
    app.include_router(livekit_mod.router)
    c = TestClient(app)
    r = c.post("/v1/livekit/token", json={"site_id": "s1", "machine_no": "PC1"})
    assert r.status_code == 503
    assert "disabled" in r.json()["error"].lower()


def test_returns_500_when_secret_missing(monkeypatch):
    monkeypatch.setattr("core.config.LIVEKIT_ENABLED", True)
    monkeypatch.setattr("core.config.LIVEKIT_API_KEY", "")
    monkeypatch.setattr("core.config.LIVEKIT_API_SECRET", "")
    import importlib
    import apps.moii.api_livekit as livekit_mod
    importlib.reload(livekit_mod)

    app = FastAPI()
    app.include_router(livekit_mod.router)
    c = TestClient(app)
    r = c.post("/v1/livekit/token", json={"site_id": "s1", "machine_no": "PC1"})
    assert r.status_code == 500
    assert "credentials missing" in r.json()["error"]


def test_returns_400_when_site_id_blank(client):
    _install_fake_livekit()
    r = client.post("/v1/livekit/token", json={"site_id": "", "machine_no": "PC1"})
    assert r.status_code == 400


def test_returns_400_when_machine_no_blank(client):
    _install_fake_livekit()
    r = client.post("/v1/livekit/token", json={"site_id": "s1", "machine_no": ""})
    assert r.status_code == 400


def test_happy_path_signs_token_and_returns_room(client):
    fake_at = _install_fake_livekit()
    r = client.post(
        "/v1/livekit/token",
        json={"site_id": "store-1", "machine_no": "PC017"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["token"] == "FAKE.JWT.TOKEN"
    assert body["url"] == "ws://livekit:7880"
    assert body["room"].startswith("moii-store-1-PC017")
    assert body["identity"].startswith("store-1-PC017-")
    assert isinstance(body["expires_at"], int) and body["expires_at"] > 0
    fake_at.assert_called_once_with("key-abc", "secret-xyz")


def test_room_field_rejected_with_422(client):
    """W4 H0 review fix：客户端传 room 被 pydantic extra=forbid 拒"""
    _install_fake_livekit()
    r = client.post(
        "/v1/livekit/token",
        json={"site_id": "s1", "machine_no": "PC1", "room": "attacker-lobby"},
    )
    assert r.status_code == 422  # pydantic 拒绝 extra 字段
    # pydantic v2 错误里会提到 extra_forbidden / room
    body = r.json()
    assert any("room" in str(item).lower() for item in body.get("detail", []))


def test_room_always_generated_server_side(client):
    """不论请求怎么写，room 都由服务端按 site+machine 生成"""
    _install_fake_livekit()
    r = client.post(
        "/v1/livekit/token",
        json={"site_id": "s1", "machine_no": "PC1"},
    )
    assert r.status_code == 200
    # 固定前缀 moii-<site>-<machine>，客户端无法伪造
    assert r.json()["room"] == "moii-s1-PC1"


def test_site_id_mismatch_rejected(client_with_deploy_site_id):
    """W4 H0 review fix：部署 site_id=store-1 时，请求 site_id=store-2 应拒绝"""
    _install_fake_livekit()
    r = client_with_deploy_site_id.post(
        "/v1/livekit/token",
        json={"site_id": "store-2", "machine_no": "PC1"},
    )
    assert r.status_code == 400
    assert "site_id 不一致" in r.json()["error"]


def test_site_id_match_accepted(client_with_deploy_site_id):
    """部署 site_id=store-1，请求 site_id=store-1 → 签发"""
    _install_fake_livekit()
    r = client_with_deploy_site_id.post(
        "/v1/livekit/token",
        json={"site_id": "store-1", "machine_no": "PC1"},
    )
    assert r.status_code == 200
    assert r.json()["room"] == "moii-store-1-PC1"


def test_no_deploy_site_id_skips_isolation(client):
    """部署未配 UPSTREAM_AUTH_USERNAME 时，不做多店隔离（dev/demo 场景）"""
    _install_fake_livekit()
    r = client.post(
        "/v1/livekit/token",
        json={"site_id": "any-site", "machine_no": "PC1"},
    )
    assert r.status_code == 200


def test_returns_500_when_livekit_sdk_missing(monkeypatch):
    monkeypatch.setattr("core.config.LIVEKIT_ENABLED", True)
    monkeypatch.setattr("core.config.LIVEKIT_API_KEY", "k")
    monkeypatch.setattr("core.config.LIVEKIT_API_SECRET", "s")
    # 让 `from livekit import api` 必失败：CI 现在装了 livekit-api，sys.modules.pop
    # 之后 reload 又会从磁盘拉回真包。把 sys.modules[key] 设为 None 会让 import
    # 机制直接 raise ModuleNotFoundError（"import of X halted; None in sys.modules"）。
    monkeypatch.setitem(sys.modules, "livekit", None)
    monkeypatch.setitem(sys.modules, "livekit.api", None)

    import importlib
    import apps.moii.api_livekit as livekit_mod
    importlib.reload(livekit_mod)

    app = FastAPI()
    app.include_router(livekit_mod.router)
    c = TestClient(app)
    r = c.post("/v1/livekit/token", json={"site_id": "s1", "machine_no": "PC1"})
    assert r.status_code == 500
    assert "livekit-api not installed" in r.json()["error"]


def test_slug_strips_unsafe_chars(client):
    _install_fake_livekit()
    r = client.post(
        "/v1/livekit/token",
        json={"site_id": "店一/A", "machine_no": "P C 1"},
    )
    assert r.status_code == 200
    # site_id/machine_no 里的非 ASCII 字符被替换为 -，不影响签发
    assert "/" not in r.json()["room"]
    assert " " not in r.json()["room"]


def test_build_helpers_directly():
    from apps.moii.api_livekit import build_identity, build_room_name
    assert build_room_name("s1", "PC1") == "moii-s1-PC1"
    ident = build_identity("s1", "PC1")
    assert ident.startswith("s1-PC1-")
    assert len(ident.split("-")[-1]) == 8  # uuid hex 8 位
