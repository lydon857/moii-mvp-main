"""#424 same_question hash 单测。"""

from engine.multi_policy.same_question import (
    hash_question,
    is_same_question,
    normalize,
)


def test_normalize_strips_punctuation_and_whitespace():
    assert normalize("  你好啊， 我想问 一下！  ") == "你好我想问"


def test_normalize_removes_stopwords():
    assert "请问" not in normalize("请问几点关门")
    assert "the" not in normalize("the price")


def test_normalize_empty_returns_empty():
    assert normalize("") == ""
    assert normalize("   ") == ""


def test_hash_question_stable():
    a = hash_question("今天有什么优惠")
    b = hash_question("今天有什么优惠")
    assert a == b
    assert len(a) == 16


def test_hash_question_empty_returns_empty():
    assert hash_question("") == ""
    assert hash_question("   ") == ""


def test_is_same_question_handles_polite_variants():
    assert is_same_question("请问几点关门？", "几点关门")
    assert is_same_question("帮我查一下余额啊", "查余额")


def test_is_same_question_distinguishes_meaning():
    assert not is_same_question("今天有什么优惠", "明天有什么优惠")


def test_is_same_question_both_empty_returns_false():
    """empty hash 不等于 empty hash —— 短路防 false-positive。"""
    assert not is_same_question("", "")
    assert not is_same_question("   ", "")


def test_normalize_chained_stopwords_does_not_explode_to_empty():
    """多个停用词嵌套场景：'能不能帮我看一下'（含 能不能/帮我/一下 三个停用词）→
    虽然几乎全是停用词，至少有 '看' 残留，hash 不应为空 → same_question 仍可识别"""
    n = normalize("能不能帮我看一下")
    assert "看" in n, f"剩余内容应包含非停用词字符，got {n!r}"
    assert hash_question("能不能帮我看一下") != ""


def test_normalize_set_iteration_order_does_not_affect_hash():
    """frozenset 迭代无序，但同输入应得到稳定 hash（10 次抽样不变）。"""
    text = "请问能不能帮我推荐一下"
    hashes = {hash_question(text) for _ in range(10)}
    assert len(hashes) == 1, f"同输入 hash 应稳定，got {hashes}"
