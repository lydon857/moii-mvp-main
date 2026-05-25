import os


def client_mode(u: str) -> str:
    """读 BOT8P_<U>_MODE，默认 mock。real-switch 是独立 follow-up PR（本期不做）。"""
    return os.environ.get(f"BOT8P_{u.upper()}_MODE", "mock").lower()
