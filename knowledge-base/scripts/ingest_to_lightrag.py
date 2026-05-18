"""将 knowledge-base/ 下的 Markdown 文档推送到 LightRAG

设计原则（见 docs/architecture/lightrag_naive_integration.md §1.5）：
- knowledge-base/ 是知识库的唯一真相（Git 仓库的 Markdown 文件）
- 所有一级子目录均纳入 ingest（game / faq / stores / billing / menu / ...）
- 切段策略：按 `##` 二级标题切，段落超长则按 CHUNK_MAX 二次切（含 overlap）
- 每段传 LightRAG `file_source` 字段 = `相对路径#段号`，让 doc_status.file_path
  能回溯到源 .md（旧代码传 description 不在 InsertTextRequest schema 里，被
  LightRAG 忽略，导致全部 chunks 落 `file_path: unknown_source`，检索无法归因）
- 幂等：LightRAG 会按 content hash 去重，重复运行不会造成重复入库

使用:
  # 全量
  python knowledge-base/scripts/ingest_to_lightrag.py

  # 指定子目录
  python knowledge-base/scripts/ingest_to_lightrag.py --dir game,faq

  # 单文件
  python knowledge-base/scripts/ingest_to_lightrag.py --file game/moba_games.md

  # 只打印不执行
  python knowledge-base/scripts/ingest_to_lightrag.py --dry-run

  # 覆盖 LightRAG 地址（默认 http://localhost:9621）
  LIGHTRAG_URL=http://lightrag:9621 python knowledge-base/scripts/ingest_to_lightrag.py
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import re
import sys
from pathlib import Path

import httpx

KB_ROOT = Path(__file__).resolve().parents[1]
LIGHTRAG_URL = os.getenv("LIGHTRAG_URL", "http://localhost:9621")
LIGHTRAG_API_KEY = os.getenv("LIGHTRAG_API_KEY", "")

# 分块参数 — 对齐方案文档中的默认
CHUNK_MAX = int(os.getenv("INGEST_CHUNK_MAX", "1000"))
CHUNK_OVERLAP = int(os.getenv("INGEST_CHUNK_OVERLAP", "200"))

# 并发：bge-m3 embedding 是瓶颈，过高会拖垮 Ollama
CONCURRENCY = int(os.getenv("INGEST_CONCURRENCY", "4"))
REQUEST_TIMEOUT = float(os.getenv("INGEST_REQUEST_TIMEOUT", "120"))

# 被忽略的一级子目录/文件（相对 KB_ROOT）
SKIP_NAMES = {"scripts", "README.md", "_archive", ".git"}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("ingest")


# ─────────────────────────────────────────────────────────────
# 切段
# ─────────────────────────────────────────────────────────────

def split_by_heading_and_size(text: str) -> list[str]:
    """按 `##` 切段；段落过长按 CHUNK_MAX 二次切，带 CHUNK_OVERLAP 重叠。

    naive 模式下，chunk 质量直接决定召回精度。这里选择的策略：
    - 优先保留 Markdown 的自然语义边界（## 标题）
    - 超长段落做滑窗，不丢信息
    """
    sections = re.split(r"(?=^## )", text, flags=re.M)
    chunks: list[str] = []
    for sec in sections:
        sec = sec.strip()
        if not sec:
            continue
        if len(sec) <= CHUNK_MAX:
            chunks.append(sec)
            continue
        step = max(1, CHUNK_MAX - CHUNK_OVERLAP)
        for i in range(0, len(sec), step):
            piece = sec[i : i + CHUNK_MAX]
            if piece.strip():
                chunks.append(piece)
    return chunks


# ─────────────────────────────────────────────────────────────
# 文件发现
# ─────────────────────────────────────────────────────────────

def discover_files(dirs: list[str] | None, single_file: str | None) -> list[Path]:
    """返回待 ingest 的 Markdown 文件列表（绝对路径）。"""
    if single_file:
        p = (KB_ROOT / single_file).resolve()
        if not p.exists() or p.suffix != ".md":
            log.error("文件不存在或非 .md: %s", p)
            return []
        return [p]

    if dirs:
        roots = [KB_ROOT / d for d in dirs]
    else:
        # 全量：扫 KB_ROOT 下所有一级子目录
        roots = [p for p in KB_ROOT.iterdir() if p.is_dir() and p.name not in SKIP_NAMES]

    files: list[Path] = []
    for root in roots:
        if not root.exists():
            log.warning("目录不存在，跳过: %s", root)
            continue
        for md in root.rglob("*.md"):
            # 跳过以 _ 开头的文件（_index.md 目录索引、_template.md 模板等）
            if md.name.startswith("_"):
                continue
            files.append(md)
    return sorted(files)


# ─────────────────────────────────────────────────────────────
# LightRAG 推送
# ─────────────────────────────────────────────────────────────

async def push_chunk(
    client: httpx.AsyncClient,
    text: str,
    file_source: str,
    dry_run: bool,
) -> bool:
    if dry_run:
        log.info("[dry-run] would push: %s (%d chars)", file_source, len(text))
        return True

    headers = {}
    if LIGHTRAG_API_KEY:
        headers["Authorization"] = f"Bearer {LIGHTRAG_API_KEY}"

    try:
        # LightRAG /documents/text 实际 schema：{text, file_source}
        # file_source 落到 doc_status.file_path，是检索结果回溯源 .md 的唯一字段
        r = await client.post(
            f"{LIGHTRAG_URL}/documents/text",
            json={"text": text, "file_source": file_source},
            headers=headers,
            timeout=REQUEST_TIMEOUT,
        )
        r.raise_for_status()
        return True
    except httpx.HTTPError as e:
        log.error("push failed [%s]: %s", file_source, e)
        return False


async def ingest_file(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    path: Path,
    dry_run: bool,
) -> tuple[int, int]:
    """返回 (成功, 失败) 计数。"""
    rel = path.relative_to(KB_ROOT)

    try:
        text = path.read_text(encoding="utf-8")
    except Exception as e:
        log.error("read failed %s: %s", rel, e)
        return (0, 1)

    chunks = split_by_heading_and_size(text)
    if not chunks:
        log.warning("empty file: %s", rel)
        return (0, 0)

    ok = failed = 0

    async def _push_one(idx: int, chunk: str):
        nonlocal ok, failed
        async with sem:
            # 相对路径 + #段号 — 让 doc_status.file_path 能定位到 .md 内具体段
            file_source = f"{rel}#{idx}"
            success = await push_chunk(client, chunk, file_source, dry_run)
            if success:
                ok += 1
            else:
                failed += 1

    await asyncio.gather(*(_push_one(i, c) for i, c in enumerate(chunks)))
    log.info("done %s → %d chunks (ok=%d, fail=%d)", rel, len(chunks), ok, failed)
    return (ok, failed)


# ─────────────────────────────────────────────────────────────
# 入口
# ─────────────────────────────────────────────────────────────

async def main_async(args: argparse.Namespace) -> int:
    files = discover_files(
        dirs=args.dir.split(",") if args.dir else None,
        single_file=args.file,
    )
    if not files:
        log.error("no files to ingest")
        return 1

    log.info("目标 LightRAG: %s", LIGHTRAG_URL)
    log.info("待 ingest 文件: %d", len(files))
    if args.dry_run:
        log.info("(dry-run 模式，不实际推送)")

    sem = asyncio.Semaphore(CONCURRENCY)
    total_ok = total_fail = 0

    # client 级 timeout 兜底：单 chunk 推送默认无 timeout 可能阻塞 ~2 分钟，
    # 给一个比 REQUEST_TIMEOUT 略宽的全局上限（read=connect=write=pool 都覆盖）
    async with httpx.AsyncClient(timeout=httpx.Timeout(REQUEST_TIMEOUT * 2)) as client:
        # 健康检查（非 dry-run 时）
        if not args.dry_run:
            try:
                r = await client.get(f"{LIGHTRAG_URL}/health", timeout=5)
                r.raise_for_status()
            except httpx.HTTPError as e:
                log.error("LightRAG 健康检查失败: %s (确认容器已启动)", e)
                return 2

        for path in files:
            ok, fail = await ingest_file(client, sem, path, args.dry_run)
            total_ok += ok
            total_fail += fail

    log.info("─" * 50)
    log.info("完成: 成功 %d chunks, 失败 %d chunks, 文件 %d 个", total_ok, total_fail, len(files))
    return 0 if total_fail == 0 else 3


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest knowledge-base/*.md to LightRAG")
    parser.add_argument("--dir", help="逗号分隔的一级子目录名（默认全量）")
    parser.add_argument("--file", help="单文件相对路径（相对 knowledge-base/）")
    parser.add_argument("--dry-run", action="store_true", help="只打印动作不调用 API")
    args = parser.parse_args()

    exit_code = asyncio.run(main_async(args))
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
