from core.pii import PHONE_RE, ID_RE, sanitize_for_audit, mask_pii_for_reply

def test_phone_re_word_boundary_no_false_positive_order_id():
    # 含 11 位连续数字段但前后有数字 → 不脱敏（订单号 / 金额）
    assert PHONE_RE.search("190000000231234") is None
    assert PHONE_RE.search("123413900001234") is None

def test_phone_re_matches_real_phone():
    assert PHONE_RE.search("我的手机是 13900001234").group() == "13900001234"

def test_id_re_word_boundary():
    assert ID_RE.search("11010519900101001X").group() == "11010519900101001X"
    assert ID_RE.search("abc11010519900101001X123") is None

def test_sanitize_for_audit_nested_dict():
    raw = {"customer": {"phone": "13900001234", "note": "二号机"}, "amount": 100}
    r = sanitize_for_audit(raw)
    assert "139****1234" in r["customer"]["phone"]
    assert r["amount"] == 100

def test_mask_pii_for_reply_string():
    assert "139****1234" in mask_pii_for_reply("联系 13900001234")
