"""LED 灯效控制 — Mac 上用终端颜色模拟"""

import sys

# ANSI 颜色码
COLORS = {
    "idle":      "\033[94m●\033[0m",   # 蓝色 — 待机
    "listening": "\033[92m●\033[0m",   # 绿色 — 监听中
    "thinking":  "\033[93m●\033[0m",   # 黄色 — 思考中
    "speaking":  "\033[95m●\033[0m",   # 紫色 — 播放中
    "error":     "\033[91m●\033[0m",   # 红色 — 错误
}


def set_state(state: str):
    """设置 LED 状态（Mac 上打印彩色圆点模拟）"""
    icon = COLORS.get(state, COLORS["idle"])
    labels = {
        "idle": "待机",
        "listening": "监听中",
        "thinking": "思考中",
        "speaking": "播放中",
        "error": "错误",
    }
    label = labels.get(state, state)
    sys.stdout.write(f"\r  LED {icon} {label}    ")
    sys.stdout.flush()


def off():
    """关闭 LED"""
    sys.stdout.write("\r              \r")
    sys.stdout.flush()
