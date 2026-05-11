"""读取 VERSION 文件。

候选路径优先级：
- 生产容器：/app/VERSION（Dockerfile `COPY . .` 后落到这里）
- release.sh 本地包：api-server/VERSION（写入 build context）
- 仓库根：<repo>/VERSION（fresh clone 直接 uvicorn 起服时用）
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def get_version() -> str:
    here = Path(__file__).resolve()
    candidates = [
        here.parent.parent / "VERSION",          # api-server/VERSION
        here.parent.parent.parent / "VERSION",   # 仓库根 VERSION
        Path("/app/VERSION"),                    # 生产容器
    ]
    for p in candidates:
        try:
            if p.is_file():
                v = p.read_text(encoding="utf-8").strip()
                if v:
                    return v
        except OSError:
            continue
    return "unknown"
