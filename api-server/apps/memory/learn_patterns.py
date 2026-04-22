"""自动画像学习 — 游戏/饮食关键词正则。

修改时请保持（regex → 规范名）形式，services.py 按这个约定做抽取。
"""
from __future__ import annotations


GAME_PATTERNS: dict[str, str] = {
    r"\bLOL\b|英雄联盟": "英雄联盟",
    r"\bCS2?\b|反恐精英": "CS2",
    r"\bAPEX\b|Apex": "APEX",
    r"\bVALORANT\b|无畏契约|瓦罗兰特": "VALORANT",
    r"\bPUBG\b|绝地求生|吃鸡": "PUBG",
    r"永劫无间|永劫": "永劫无间",
    r"原神": "原神",
    r"黑神话|悟空": "黑神话悟空",
    r"DOTA": "DOTA2",
    r"怪物猎人|怪猎|MHW": "怪物猎人",
}


FOOD_PATTERNS: dict[str, str] = {
    r"可乐": "可乐",
    r"红牛": "红牛",
    r"泡面": "泡面",
    r"薯片": "薯片",
    r"雪碧": "雪碧",
    r"奶茶": "奶茶",
    r"咖啡": "咖啡",
    r"炒饭": "炒饭",
    r"汉堡": "汉堡",
}


# 画像 summary 里用于分组呈现 favorite_food 的类别
DRINK_KEYWORDS = {
    "可乐", "红牛", "雪碧", "奶茶", "咖啡", "矿泉水", "果汁", "冰茶", "脉动", "柠檬茶",
}

FOOD_KEYWORDS = {
    "泡面", "薯片", "辣条", "炒饭", "汉堡", "热狗", "鸡翅",
    "面包", "鸡爪", "炒面", "鸡排饭", "火腿肠",
}
