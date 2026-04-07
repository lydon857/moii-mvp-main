"""小屏幕显示模拟 — Mac 上用终端输出"""

FACES = {
    "idle":      "😴",
    "listening": "👂",
    "thinking":  "🤔",
    "speaking":  "🗣️",
    "happy":     "😊",
    "error":     "😵",
}


def show_face(state: str):
    """显示表情"""
    face = FACES.get(state, "😴")
    print(f"    {face}", end="")


def show_text(text: str, max_len: int = 60):
    """显示文字（截断）"""
    display = text[:max_len] + "..." if len(text) > max_len else text
    print(f"    📺 {display}")


def clear():
    pass
