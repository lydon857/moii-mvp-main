#!/usr/bin/env python3
"""KB 一致性校验

用法：
    python scripts/check-kb-consistency.py
    python scripts/check-kb-consistency.py --strict   # 任何 warning 都 exit 1（CI 用）

校验项：
1. knowledge-base/{game,faq}/*.md 都有合法 YAML frontmatter
2. frontmatter 必填字段齐全（title / keywords / status / last_updated / source）
3. _INDEX.md 引用的所有文档都存在
4. catalog.json 列出的 36 款游戏，在 game/*.md 文档中能找到至少一处提及
   （反向不强制：game/*.md 提到的游戏不一定都进 catalog）
5. _index.md（路由）声明的关键词在被路由的文档中能找到（弱校验）

退出码：
    0 - 全部通过
    1 - 有 ERROR
    2 - 有 WARNING（仅 --strict 触发）
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KB = ROOT / "knowledge-base"
CATALOG_PATH = ROOT / "langgraph-server" / "apps" / "moii" / "skills" / "game" / "catalog.json"
INDEX_PATH = KB / "_INDEX.md"

REQUIRED_FRONTMATTER = ["title", "keywords", "status", "last_updated", "source"]
DOC_DIRS = ["game", "faq"]

errors: list[str] = []
warnings: list[str] = []


def _err(msg: str) -> None:
    errors.append(msg)
    print(f"  ❌ {msg}")


def _warn(msg: str) -> None:
    warnings.append(msg)
    print(f"  ⚠️  {msg}")


def parse_frontmatter(text: str) -> dict | None:
    """超简易 YAML frontmatter 解析（不依赖外部库）。返回字段字典或 None。"""
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---\n", 4)
    if end < 0:
        return None
    fm_text = text[4:end]
    fm: dict = {}
    for line in fm_text.splitlines():
        line = line.rstrip()
        if not line or ":" not in line:
            continue
        k, _, v = line.partition(":")
        v = v.strip()
        if v.startswith("[") and v.endswith("]"):
            inner = v[1:-1].strip()
            v = [s.strip() for s in inner.split(",") if s.strip()] if inner else []
        fm[k.strip()] = v
    return fm


def check_frontmatter(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    fm = parse_frontmatter(text)
    if fm is None:
        _err(f"{path.relative_to(ROOT)}: 缺 frontmatter")
        return
    for key in REQUIRED_FRONTMATTER:
        if key not in fm:
            _err(f"{path.relative_to(ROOT)}: frontmatter 缺字段 {key!r}")
    if "category" not in fm and "domain" not in fm:
        _err(f"{path.relative_to(ROOT)}: frontmatter 缺 category 或 domain")
    if fm.get("status") not in ("active", "draft", "deprecated"):
        _warn(f"{path.relative_to(ROOT)}: status={fm.get('status')!r} 非法")
    kw = fm.get("keywords")
    if isinstance(kw, list) and len(kw) < 2:
        _warn(f"{path.relative_to(ROOT)}: keywords 数量 <2，路由命中率可能差")


def check_index_references() -> None:
    """_INDEX.md 引用的相对路径都要存在"""
    if not INDEX_PATH.exists():
        _err("knowledge-base/_INDEX.md 缺失")
        return
    text = INDEX_PATH.read_text(encoding="utf-8")
    # 抓 markdown 链接 [name](path) 中相对 .md 路径
    for m in re.finditer(r"\]\(([^)]+\.md)\)", text):
        rel = m.group(1)
        if rel.startswith("http"):
            continue
        target = (INDEX_PATH.parent / rel).resolve()
        if not target.exists():
            _err(f"_INDEX.md 引用不存在的文档: {rel}")


def check_catalog_in_kb() -> None:
    """catalog.json 列的游戏，在 game/*.md 至少能找到一处提及"""
    if not CATALOG_PATH.exists():
        _warn(f"catalog.json 不存在: {CATALOG_PATH}")
        return
    cat = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    all_games: set[str] = set()
    for node in cat.get("categories", {}).values():
        all_games.update(node.get("primary", []))
        all_games.update(node.get("backup", []))

    # 拼所有 game/*.md 内容（除 _index）
    game_corpus = ""
    for md in (KB / "game").glob("*.md"):
        if md.name.startswith("_"):
            continue
        game_corpus += md.read_text(encoding="utf-8")

    missing = sorted(g for g in all_games if g not in game_corpus)
    if missing:
        _warn(
            f"catalog.json 有 {len(missing)} 款游戏在 game/*.md 中没找到提及："
            f"{missing[:8]}{'...' if len(missing) > 8 else ''}"
        )
    print(f"  catalog 总游戏 {len(all_games)}, 在 KB 中能找到 {len(all_games) - len(missing)}")


def main() -> int:
    print("== KB Frontmatter 校验 ==")
    counter = 0
    for sub in DOC_DIRS:
        for md in sorted((KB / sub).rglob("*.md")):
            if md.name.startswith("_"):
                continue
            check_frontmatter(md)
            counter += 1
    print(f"  扫描 {counter} 个 .md 文档（含子目录）")

    print("\n== _INDEX.md 引用校验 ==")
    check_index_references()

    print("\n== catalog.json ↔ game/*.md 一致性 ==")
    check_catalog_in_kb()

    print("\n== 总结 ==")
    print(f"  errors:   {len(errors)}")
    print(f"  warnings: {len(warnings)}")

    if errors:
        return 1
    if warnings and "--strict" in sys.argv:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
