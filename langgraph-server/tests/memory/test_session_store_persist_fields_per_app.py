"""F9：PERSIST_FIELDS 按 app 切，跨 app 字段隔离。"""
from memory.session_store import PERSIST_FIELDS

_SHARED = {"machine_id", "user_name", "site_id", "session_id", "last_intent",
           "recent_queries"}  # [Q5/MOII-324] care_rules behavior trigger 跨 app


def test_persist_fields_is_dict_by_app():
    assert isinstance(PERSIST_FIELDS, dict)
    assert set(PERSIST_FIELDS) == {"moii", "bot8p"}


def test_no_cross_pollution_outside_shared():
    moii_only = set(PERSIST_FIELDS["moii"]) - _SHARED
    bot8p_only = set(PERSIST_FIELDS["bot8p"]) - _SHARED
    assert moii_only.isdisjoint(bot8p_only)


def test_user_memory_and_paper_id_only_moii():
    assert "user_memory" not in PERSIST_FIELDS["bot8p"]
    assert "paper_id" not in PERSIST_FIELDS["bot8p"]
    assert "user_memory" in PERSIST_FIELDS["moii"]
    assert "paper_id" in PERSIST_FIELDS["moii"]


def test_last_clarify_query_only_bot8p():
    assert "last_clarify_query" not in PERSIST_FIELDS["moii"]
    assert "last_clarify_query" in PERSIST_FIELDS["bot8p"]


def test_shared_fields_present_in_both():
    for app in ("moii", "bot8p"):
        assert _SHARED.issubset(set(PERSIST_FIELDS[app]))


def test_clarify_pending_only_bot8p():
    """[J6] clarify_pending 仅 bot8p 持久化；不得泄漏到 moii。"""
    assert "clarify_pending" in PERSIST_FIELDS["bot8p"]
    assert "clarify_pending" not in PERSIST_FIELDS["moii"]
