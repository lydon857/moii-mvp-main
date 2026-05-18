#!/usr/bin/env python3
"""LightRAG ingest 占位脚本（暂未启用）。

LightRAG 真上线后填充实现，从 knowledge-base/{game,faq}/*.md 同步索引。

设计：
- 每个 KB 一个 LightRAG instance（game / faq 互不串）
- frontmatter 关键字段（title / category / keywords）拼到内容头，
  让 LightRAG entity 抽取阶段能用上
- 跳过 _index.md / _INDEX.md / _template.md 等元文件

用法（待实现）：
    python scripts/ingest_lightrag.py --kb game
    python scripts/ingest_lightrag.py --kb faq
    python scripts/ingest_lightrag.py --kb all

详见 docs/architecture/rag/MIGRATION-LIGHTRAG.md
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KB_ROOT = ROOT / "knowledge-base"


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """超简易 frontmatter 解析；返回 (元信息, 正文)。"""
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end < 0:
        return {}, text
    fm: dict = {}
    for line in text[4:end].splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            fm[k.strip()] = v.strip()
    body = text[end + 5:]
    return fm, body


def build_ingest_payload(md_path: Path) -> str:
    """把 frontmatter 拼到内容头便于 LightRAG entity 抽取。"""
    text = md_path.read_text(encoding="utf-8")
    fm, body = parse_frontmatter(text)
    title = fm.get("title", md_path.stem)
    cat = fm.get("category") or fm.get("domain", "")
    keywords = fm.get("keywords", "")
    header_lines = [f"# {title}"]
    if cat:
        header_lines.append(f"分类: {cat}")
    if keywords:
        header_lines.append(f"关键词: {keywords}")
    header_lines.append("")
    return "\n".join(header_lines) + "\n" + body


def discover_docs(kb_name: str) -> list[Path]:
    """收集要 ingest 的文档：跳过 _ 开头文件（路由/模板/索引）。"""
    base = KB_ROOT / kb_name
    if not base.exists():
        return []
    return [
        p for p in sorted(base.glob("*.md"))
        if not p.name.startswith("_")
    ]


async def ingest_kb(kb_name: str) -> None:
    """把指定 KB 的所有 .md 同步进 LightRAG。

    待 LightRAG 上线后实现：
        from lightrag import LightRAG
        rag = LightRAG(working_dir=f"./lightrag_data/{kb_name}", ...)
        for md in discover_docs(kb_name):
            payload = build_ingest_payload(md)
            await rag.ainsert(payload)
            print(f"  ingested {md.relative_to(KB_ROOT)}")
    """
    docs = discover_docs(kb_name)
    print(f"[dry-run] {kb_name}: {len(docs)} 文档待 ingest")
    for md in docs:
        payload = build_ingest_payload(md)
        size = len(payload)
        print(f"  - {md.relative_to(KB_ROOT)}  ({size} chars)")
    print("\nLightRAG 未启用；要实际 ingest，先按 MIGRATION-LIGHTRAG.md 部署 LightRAG 后")
    print("把 ingest_kb() 里的占位实现替换成真实 LightRAG.ainsert 调用。")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--kb", choices=["game", "faq", "all"], default="all")
    args = ap.parse_args()

    targets = ["game", "faq"] if args.kb == "all" else [args.kb]

    import asyncio
    for kb in targets:
        print(f"\n=== {kb} ===")
        asyncio.run(ingest_kb(kb))

    return 0


if __name__ == "__main__":
    sys.exit(main())
