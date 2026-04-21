"""读取 VERSION 文件。

生产容器：release.sh 将仓库根 VERSION 拷到 langgraph-server/VERSION，
Dockerfile `COPY . .` 后位于 /app/VERSION。
本地开发：向上回溯查找仓库根的 VERSION。
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def get_version() -> str:
    candidates: list[Path] = []
    here = Path(__file__).resolve()
    candidates.append(here.parent.parent / "VERSION")
    for parent in here.parents:
        candidates.append(parent / "VERSION")
        if parent.parent == parent:
            break

    for p in candidates:
        try:
            if p.is_file():
                v = p.read_text(encoding="utf-8").strip()
                if v:
                    return v
        except OSError:
            continue
    return "unknown"
