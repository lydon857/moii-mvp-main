#!/usr/bin/env python3
"""重新生成 knowledge-base/game/_index.md 的"游戏速查表"段落。

每次运营/开发增删 game/<cat>/<slug>.md 后跑一次。

用法:
    python3 scripts/regen_game_index.py
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KB = ROOT / "knowledge-base" / "game"
INDEX = KB / "_index.md"
SEP_HEADING = "# 游戏速查表（按名称排序）"

# 游戏数据子目录（按 split_kb.py 的拆分输出）
CAT_DIRS = ["rpg", "fps", "moba", "roguelike", "casual", "strategy",
            "sandbox", "sports", "action", "fighting", "online"]


def parse_title_from_md(md_path: Path) -> str | None:
    """从 md 文件 frontmatter / 第一个 # heading 提取游戏标题。"""
    try:
        text = md_path.read_text(encoding="utf-8")
    except OSError:
        return None
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end > 0:
            for line in text[4:end].splitlines():
                if line.startswith("title:"):
                    return line.split(":", 1)[1].strip()
    # fallback: first # heading
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return None


def collect_games() -> list[tuple[str, str, str]]:
    """返回 [(title, cat, relative_path), ...]。"""
    games: list[tuple[str, str, str]] = []
    for cat in CAT_DIRS:
        sub = KB / cat
        if not sub.exists():
            continue
        for md in sorted(sub.glob("*.md")):
            if md.name.startswith("_"):
                continue
            title = parse_title_from_md(md)
            if not title:
                continue
            rel = md.relative_to(KB).as_posix()
            games.append((title, cat, rel))
    games.sort(key=lambda x: x[0])
    return games


def regen() -> None:
    games = collect_games()
    table = [SEP_HEADING + "\n"]
    table.append(
        "> 自动生成。增删 `game/<cat>/<slug>.md` 后跑 "
        "`python3 scripts/regen_game_index.py` 重生成。\n"
    )
    table.append(f"\n共 **{len(games)}** 款游戏。\n\n")
    table.append("| 游戏 | 分类 | 文档 |")
    table.append("|---|---|---|")
    for title, cat, rel in games:
        table.append(f"| {title} | {cat} | [{rel}](./{rel}) |")

    text = INDEX.read_text(encoding="utf-8")
    cut = text.find("\n\n---\n\n" + SEP_HEADING)
    if cut >= 0:
        text = text[:cut]
    new_text = text.rstrip() + "\n\n---\n\n" + "\n".join(table) + "\n"
    INDEX.write_text(new_text, encoding="utf-8")
    print(f"✓ {INDEX.relative_to(ROOT)} 重生成，共 {len(games)} 款游戏")


if __name__ == "__main__":
    regen()
