"""商品/订单 mock DDL + seed 数据 — 严格对齐《商品 API.md》示例"""
from __future__ import annotations

DEFAULT_SITE_ID = "5009992233"


DDL = """
CREATE TABLE IF NOT EXISTS goods_categories (
    id              INTEGER PRIMARY KEY,
    site_id         VARCHAR(32) NOT NULL,
    name            VARCHAR(64),
    sort            INTEGER DEFAULT 0,
    parent_id       INTEGER DEFAULT 0,
    type_id         INTEGER DEFAULT 1,
    type            INTEGER DEFAULT 1,
    type_value      INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS goods_items (
    id              INTEGER PRIMARY KEY,
    site_id         VARCHAR(32) NOT NULL,
    goods_name      VARCHAR(128) NOT NULL,
    goods_images    TEXT,
    type_id         INTEGER DEFAULT 1,
    select_num      INTEGER DEFAULT 0,
    category_id     INTEGER,
    sale_address    VARCHAR(64),
    is_hote         INTEGER DEFAULT 0,
    is_recomme      INTEGER DEFAULT 0,
    sale_price      INTEGER
);

CREATE TABLE IF NOT EXISTS goods_prices (
    id              INTEGER PRIMARY KEY,
    goods_id        INTEGER NOT NULL,
    specification   VARCHAR(32),
    sale_price      INTEGER,
    activity_info   JSONB
);

CREATE TABLE IF NOT EXISTS goods_features (
    id              SERIAL PRIMARY KEY,
    goods_id        INTEGER NOT NULL,
    feature_id      INTEGER NOT NULL,
    name            VARCHAR(64),
    nature_list     JSONB
);

CREATE TABLE IF NOT EXISTS goods_materials (
    id              INTEGER PRIMARY KEY,
    goods_id        INTEGER NOT NULL,
    name            VARCHAR(64),
    price           INTEGER
);

CREATE TABLE IF NOT EXISTS goods_package_items (
    id              SERIAL PRIMARY KEY,
    package_id      INTEGER NOT NULL,
    goods_id        INTEGER NOT NULL,
    goods_name      VARCHAR(128),
    goods_images    TEXT,
    price_id        INTEGER,
    specification   VARCHAR(32),
    num             INTEGER DEFAULT 1,
    sale_price      INTEGER
);

CREATE TABLE IF NOT EXISTS goods_stock (
    goods_id        INTEGER NOT NULL,
    warehouse_id    INTEGER NOT NULL DEFAULT 1,
    inventory_num   INTEGER DEFAULT 0,
    PRIMARY KEY (goods_id, warehouse_id)
);

CREATE TABLE IF NOT EXISTS goods_activities (
    id              SERIAL PRIMARY KEY,
    goods_id        INTEGER,
    price_id        INTEGER,
    activity_text   VARCHAR(128),
    activity_detail JSONB
);

CREATE TABLE IF NOT EXISTS goods_orders (
    order_code      VARCHAR(64) PRIMARY KEY,
    site_id         VARCHAR(32) NOT NULL,
    order_status    INTEGER DEFAULT 1,
    total_price     INTEGER DEFAULT 0,
    pay_time        VARCHAR(32),
    user_name       VARCHAR(64),
    goods           JSONB,
    packages        JSONB,
    created_at      TIMESTAMP DEFAULT NOW()
);
"""


SEED_CATEGORIES = [
    (584, "商品套餐", 2, 0, 1, 2, 5),
    (278, "推荐", 3, 0, 1, 2, -1),
    (279, "限时促销", 4, 0, 1, 2, 1),
    (280, "买N件打折", 5, 0, 1, 2, 2),
    (281, "第N件打折", 6, 0, 1, 2, 3),
    (282, "满额立减", 7, 0, 1, 2, 4),
    (284, "饮料", 8, 0, 1, 1, 6),
    (285, "零食", 9, 0, 1, 1, 6),
    (286, "饮品", 10, 0, 3, 1, 6),
    (287, "面包", 11, 0, 3, 1, 6),
]

SEED_GOODS = [
    (823, "桂花龙井茶",
     "https://yedone.oss-cn-hangzhou.aliyuncs.com/goods/20251107/茶小开桂花龙井茶饮料_500ml.png",
     1, 0, 284, "1,2,3,5", 0, 1, 555),
    (46, "全选套餐",
     "http://yedone.oss-cn-hangzhou.aliyuncs.com/uploads/5009992233/20251211/693a717193a4b.jpg",
     5, 2, None, "0", 0, 0, 399),
    (933, "伊利安慕希原味酸奶",
     "https://yedone.oss-cn-hangzhou.aliyuncs.com/goods/20251107/伊利安慕希原味酸奶_205g.png",
     1, 0, 284, "2,3", 0, 0, 700),
    (824, "果缤纷阳光橙",
     "https://yedone.oss-cn-hangzhou.aliyuncs.com/goods/20251107/果缤纷阳光橙_450mL.jpg",
     1, 0, 284, "1,2,3", 0, 0, 200),
    (827, "顽皮兔每日果蔬胡萝卜果汁果冻",
     "https://yedone.oss-cn-hangzhou.aliyuncs.com/goods/20251107/顽皮兔每日果蔬胡萝卜果汁果冻_270g.jpg",
     1, 0, 285, "1,2,3", 0, 0, 12000),
    (829, "自制奶茶",
     "https://yedone.oss-cn-hangzhou.aliyuncs.com/uploads/5009992233/20251210/69395879b5fc6.blob",
     3, 0, 286, "1,2,3", 0, 1, 500),
    (995, "自制可乐",
     "https://yedone.oss-cn-hangzhou.aliyuncs.com/uploads/5009992233/20251218/694407e5209d6.blob",
     1, 0, 284, "1,2,3", 0, 0, 100),
]

SEED_PRICES = [
    (458, 829, "小", 1000, {"activity_detail": [{"activity_text": "第2件打10折", "num": 2, "ratio": 10, "total_price": None, "sub_price": None, "promotion_price": None}], "activity_text": "第2件打10折"}),
    (459, 829, "大", 4000, {"activity_detail": [{"activity_text": "第2件打2折", "num": 2, "ratio": 2, "total_price": None, "sub_price": None, "promotion_price": None}], "activity_text": "第2件打2折"}),
    (485, 829, "大大", 3000, {"activity_detail": [{"activity_text": "第2件打3折", "num": 2, "ratio": 3, "total_price": None, "sub_price": None, "promotion_price": None}], "activity_text": "第2件打3折"}),
    (486, 829, "小小", 500, {"activity_detail": [{"activity_text": "第2件打4折", "num": 2, "ratio": 4, "total_price": None, "sub_price": None, "promotion_price": None}], "activity_text": "第2件打4折"}),
    (505, 995, "大", 100, None),
    (506, 995, "中", 100, None),
]

SEED_FEATURES = [
    (823, 105, "温度", [{"_id": 105, "nature": "冰"}, {"_id": 105, "nature": "常温"}, {"_id": 105, "nature": "100°"}, {"_id": 105, "nature": "-100°"}]),
    (824, 105, "温度", [{"_id": 105, "nature": "冰"}, {"_id": 105, "nature": "常温"}, {"_id": 105, "nature": "100°"}, {"_id": 105, "nature": "-100°"}]),
    (829, 124, "温度", [{"_id": 124, "nature": "10°"}, {"_id": 124, "nature": "20°"}, {"_id": 124, "nature": "30°"}]),
]

SEED_MATERIALS = [
    (214, 829, "布丁", 200),
    (216, 829, "布丁", 200),
    (241, 829, "布丁", 1),
    (282, 829, "布丁", 200),
    (283, 829, "布丁", 200),
    (293, 829, "布丁", 200),
    (294, 829, "布丁", 200),
]

SEED_PACKAGE_ITEMS = [
    (46, 827, "顽皮兔每日果蔬胡萝卜果汁果冻",
     "https://yedone.oss-cn-hangzhou.aliyuncs.com/goods/20251107/顽皮兔每日果蔬胡萝卜果汁果冻_270g.jpg",
     None, None, 2, 1000),
    (46, 995, "自制可乐",
     "https://yedone.oss-cn-hangzhou.aliyuncs.com/uploads/5009992233/20251218/694407e5209d6.blob",
     506, "中", 3, 100),
]

SEED_STOCK = [
    (823, 1, 68),
    (824, 1, 100),
    (827, 1, 50),
    (829, 1, 30),
    (933, 1, 80),
    (995, 1, 120),
    (46, 1, 20),
]

SEED_ACTIVITIES_GOODS = [
    (823, "买2件打9折", [
        {"activity_text": "买2件打9折", "num": 2, "ratio": 9, "total_price": None, "sub_price": None, "promotion_price": None},
        {"activity_text": "买3件打8折", "num": 3, "ratio": 8, "total_price": None, "sub_price": None, "promotion_price": None},
        {"activity_text": "买4件打7折", "num": 4, "ratio": 7, "total_price": None, "sub_price": None, "promotion_price": None},
    ]),
    (824, "满10减1.1", [
        {"activity_text": "满10减1.1", "num": None, "ratio": None, "total_price": 1000, "sub_price": 110, "promotion_price": None},
        {"activity_text": "满20减2", "num": None, "ratio": None, "total_price": 2000, "sub_price": 200, "promotion_price": None},
        {"activity_text": "满30减5", "num": None, "ratio": None, "total_price": 3000, "sub_price": 500, "promotion_price": None},
    ]),
    (827, "限时促销", [
        {"activity_text": "限时促销", "num": None, "ratio": None, "total_price": None, "sub_price": None, "promotion_price": 12000},
    ]),
]
