"""RAG 评估脚本 — 对比 Dify keyword_search 与 LightRAG naive 的召回质量

用法：
  # 对比两个后端，生成 markdown 报告
  python tests/rag_eval/run_eval.py --backends dify,lightrag

  # 只跑一个后端
  python tests/rag_eval/run_eval.py --backends lightrag

  # 指定评估集和输出目录
  python tests/rag_eval/run_eval.py --eval-set eval_set_v1.yaml --out reports/

  # 覆盖 Dify / LightRAG 地址
  DIFY_API_BASE=http://localhost/v1 \\
  LIGHTRAG_URL=http://localhost:9621 \\
  python tests/rag_eval/run_eval.py

环境变量：
  DIFY_API_BASE             默认 http://localhost/v1
  DIFY_DATASET_API_KEY      必填（dify 后端）
  DIFY_GAME_KB_ID           必填（dify 后端，游戏知识库）
  DIFY_FAQ_KB_ID            必填（dify 后端，FAQ 知识库）
  LIGHTRAG_URL              默认 http://localhost:9621
  LIGHTRAG_API_KEY          可选
  TOP_K                     默认 5

指标（见 eval_set_v1.yaml 标注规范）：
  - top1_hit_rate   top_k[0] 包含任一 expected_keyword 的比例
  - recall_at_5     top_k[:5] 任一条包含 expected_keyword 的比例
  - mrr_at_5        平均倒数排名（第一个命中的 1/rank，无命中为 0）
  - p95_latency_ms  单次检索 95 分位耗时
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_EVAL_SET = Path(__file__).parent / "eval_set_v1.yaml"
DEFAULT_REPORT_DIR = Path(__file__).parent / "reports"

DIFY_API_BASE = os.getenv("DIFY_API_BASE", "http://localhost/v1")
DIFY_API_KEY = os.getenv("DIFY_DATASET_API_KEY", "")
DIFY_GAME_KB = os.getenv("DIFY_GAME_KB_ID", "")
DIFY_FAQ_KB = os.getenv("DIFY_FAQ_KB_ID", "")
LIGHTRAG_URL = os.getenv("LIGHTRAG_URL", "http://localhost:9621")
LIGHTRAG_API_KEY = os.getenv("LIGHTRAG_API_KEY", "")
TOP_K = int(os.getenv("TOP_K", "5"))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("rag-eval")


# ─────────────────────────────────────────────────────────────
# 数据结构
# ─────────────────────────────────────────────────────────────

@dataclass
class EvalCase:
    query: str
    expected_keywords: list[str]
    expected_doc: str | None = None
    tags: list[str] = field(default_factory=list)
    note: str | None = None


@dataclass
class CaseResult:
    query: str
    backend: str
    latency_ms: float
    top_1_hit: bool
    recall_at_5: bool
    mrr: float
    top_chunks: list[str]
    tags: list[str]
    error: str | None = None


# ─────────────────────────────────────────────────────────────
# 后端检索
# ─────────────────────────────────────────────────────────────

async def retrieve_dify(client: httpx.AsyncClient, query: str, kb_id: str) -> list[str]:
    """返回 chunks 的 content 列表（按相关度降序）。"""
    if not (DIFY_API_KEY and kb_id):
        raise RuntimeError("DIFY_DATASET_API_KEY / DIFY_*_KB_ID 未配置")
    r = await client.post(
        f"{DIFY_API_BASE}/datasets/{kb_id}/retrieve",
        json={
            "query": query[:250],
            "retrieval_model": {
                "search_method": "keyword_search",
                "reranking_enable": False,
                "top_k": TOP_K,
                "score_threshold_enabled": False,
                "score_threshold": 0.0,
            },
        },
        headers={"Authorization": f"Bearer {DIFY_API_KEY}"},
        timeout=15,
    )
    r.raise_for_status()
    records = r.json().get("records", [])
    return [rec.get("segment", {}).get("content", "") for rec in records]


import re as _re

_LR_JSON_BLOCK_RE = _re.compile(r"```json\s*\n(.+?)```", _re.DOTALL)


async def retrieve_lightrag(client: httpx.AsyncClient, query: str) -> list[str]:
    """返回 chunks 的 content 列表（与 langgraph-server rag.py 解析逻辑保持一致）"""
    headers = {}
    if LIGHTRAG_API_KEY:
        headers["Authorization"] = f"Bearer {LIGHTRAG_API_KEY}"
    r = await client.post(
        f"{LIGHTRAG_URL}/query",
        json={
            "query": query[:500],
            "mode": "naive",
            "top_k": TOP_K,
            "only_need_context": True,
        },
        headers=headers,
        timeout=15,
    )
    r.raise_for_status()
    data = r.json()
    if not isinstance(data, dict):
        return []

    # 形态 1：response 字符串里嵌 ```json 代码块，每行一个 {"reference_id":"","content":"..."}
    resp = data.get("response")
    if isinstance(resp, str) and resp:
        m = _LR_JSON_BLOCK_RE.search(resp)
        if m:
            out: list[str] = []
            for line in m.group(1).strip().splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                c = obj.get("content", "")
                if c:
                    out.append(c)
            if out:
                return out[:TOP_K]
        # fallback：按空行切当单段
        return [p.strip() for p in resp.split("\n\n") if p.strip()][:TOP_K]

    # 形态 2：直接返回 chunks list
    if isinstance(data.get("chunks"), list):
        return [c.get("content", "") for c in data["chunks"]][:TOP_K]
    return []


# ─────────────────────────────────────────────────────────────
# 命中判定 & 指标
# ─────────────────────────────────────────────────────────────

def _match(chunk: str, keywords: list[str]) -> bool:
    chunk_lower = chunk.lower()
    return any(kw.lower() in chunk_lower for kw in keywords)


def score_case(chunks: list[str], case: EvalCase) -> tuple[bool, bool, float]:
    """返回 (top_1_hit, recall_at_5, mrr)"""
    if not chunks:
        return (False, False, 0.0)
    top_1 = _match(chunks[0], case.expected_keywords)
    recall = any(_match(c, case.expected_keywords) for c in chunks[:5])
    mrr = 0.0
    for idx, c in enumerate(chunks[:5]):
        if _match(c, case.expected_keywords):
            mrr = 1.0 / (idx + 1)
            break
    return (top_1, recall, mrr)


# ─────────────────────────────────────────────────────────────
# 评估执行
# ─────────────────────────────────────────────────────────────

async def eval_case_dify(client: httpx.AsyncClient, case: EvalCase) -> CaseResult:
    """Dify 后端：按 namespace 选 KB（game / faq / 其他统一走 faq）"""
    ns = case.tags[0] if case.tags else "faq"
    kb_id = DIFY_GAME_KB if ns == "game" else DIFY_FAQ_KB

    t0 = time.perf_counter()
    try:
        chunks = await retrieve_dify(client, case.query, kb_id)
        latency = (time.perf_counter() - t0) * 1000
        t1, r5, mrr = score_case(chunks, case)
        return CaseResult(
            query=case.query, backend="dify", latency_ms=latency,
            top_1_hit=t1, recall_at_5=r5, mrr=mrr,
            top_chunks=chunks[:3], tags=case.tags,
        )
    except Exception as e:
        return CaseResult(
            query=case.query, backend="dify", latency_ms=0,
            top_1_hit=False, recall_at_5=False, mrr=0.0,
            top_chunks=[], tags=case.tags, error=str(e),
        )


async def eval_case_lightrag(client: httpx.AsyncClient, case: EvalCase) -> CaseResult:
    t0 = time.perf_counter()
    try:
        chunks = await retrieve_lightrag(client, case.query)
        latency = (time.perf_counter() - t0) * 1000
        t1, r5, mrr = score_case(chunks, case)
        return CaseResult(
            query=case.query, backend="lightrag", latency_ms=latency,
            top_1_hit=t1, recall_at_5=r5, mrr=mrr,
            top_chunks=chunks[:3], tags=case.tags,
        )
    except Exception as e:
        return CaseResult(
            query=case.query, backend="lightrag", latency_ms=0,
            top_1_hit=False, recall_at_5=False, mrr=0.0,
            top_chunks=[], tags=case.tags, error=str(e),
        )


# ─────────────────────────────────────────────────────────────
# 报告生成
# ─────────────────────────────────────────────────────────────

def summarize(results: list[CaseResult]) -> dict:
    if not results:
        return {}
    valid = [r for r in results if r.error is None]
    n = len(valid) or 1
    latencies = [r.latency_ms for r in valid] or [0]
    return {
        "backend": results[0].backend,
        "total": len(results),
        "errors": len(results) - len(valid),
        "top1_hit_rate": sum(r.top_1_hit for r in valid) / n,
        "recall_at_5": sum(r.recall_at_5 for r in valid) / n,
        "mrr_at_5": sum(r.mrr for r in valid) / n,
        "latency_p50_ms": statistics.median(latencies),
        "latency_p95_ms": statistics.quantiles(latencies, n=20)[-1] if len(latencies) >= 20 else max(latencies),
    }


def render_markdown(summaries: list[dict], results: dict[str, list[CaseResult]], cases: list[EvalCase]) -> str:
    lines = [
        "# RAG 评估报告",
        "",
        f"- 评估集规模：{len(cases)} 条",
        f"- 后端：{', '.join(s['backend'] for s in summaries)}",
        "",
        "## 一、汇总指标",
        "",
        "| 指标 | " + " | ".join(s["backend"] for s in summaries) + " |",
        "|---|" + "|".join(["---"] * len(summaries)) + "|",
    ]
    for metric, fmt in [
        ("total", "{}"), ("errors", "{}"),
        ("top1_hit_rate", "{:.1%}"), ("recall_at_5", "{:.1%}"), ("mrr_at_5", "{:.3f}"),
        ("latency_p50_ms", "{:.0f}ms"), ("latency_p95_ms", "{:.0f}ms"),
    ]:
        row = f"| {metric} |"
        for s in summaries:
            v = s.get(metric, "-")
            row += " " + (fmt.format(v) if isinstance(v, (int, float)) else str(v)) + " |"
        lines.append(row)

    lines += ["", "## 二、逐条对比（前 30 条）", ""]
    backends = list(results.keys())
    for i, case in enumerate(cases[:30]):
        lines.append(f"### {i+1}. `{case.query}`")
        lines.append(f"- tags: `{case.tags}`  · keywords: `{case.expected_keywords}`")
        if case.note:
            lines.append(f"- note: {case.note}")
        for be in backends:
            r = results[be][i] if i < len(results[be]) else None
            if not r:
                continue
            status = "✅" if r.top_1_hit else ("🟡" if r.recall_at_5 else "❌")
            err = f" ERROR: {r.error}" if r.error else ""
            lines.append(
                f"- **{be}** {status} top1={r.top_1_hit} recall5={r.recall_at_5} "
                f"mrr={r.mrr:.2f} · {r.latency_ms:.0f}ms{err}"
            )
        lines.append("")

    lines += ["## 三、按 tag 分桶命中率", ""]
    for be in backends:
        lines.append(f"### {be}")
        by_tag: dict[str, list[CaseResult]] = {}
        for r in results[be]:
            key = r.tags[0] if r.tags else "untagged"
            by_tag.setdefault(key, []).append(r)
        lines.append("| namespace | 条数 | top1 | recall@5 | mrr |")
        lines.append("|---|---|---|---|---|")
        for ns, items in sorted(by_tag.items()):
            n = len(items)
            lines.append(
                f"| {ns} | {n} | "
                f"{sum(r.top_1_hit for r in items)/n:.1%} | "
                f"{sum(r.recall_at_5 for r in items)/n:.1%} | "
                f"{sum(r.mrr for r in items)/n:.3f} |"
            )
        lines.append("")
    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────
# 入口
# ─────────────────────────────────────────────────────────────

def load_eval_set(path: Path) -> list[EvalCase]:
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return [EvalCase(**c) for c in data.get("cases", [])]


async def run(backends: list[str], cases: list[EvalCase]) -> tuple[list[dict], dict[str, list[CaseResult]]]:
    summaries: list[dict] = []
    results: dict[str, list[CaseResult]] = {}

    async with httpx.AsyncClient() as client:
        for be in backends:
            log.info("── 评估 %s ──", be)
            if be == "dify":
                coros = [eval_case_dify(client, c) for c in cases]
            elif be == "lightrag":
                coros = [eval_case_lightrag(client, c) for c in cases]
            else:
                log.error("未知后端: %s", be)
                continue
            # 串行跑，避免打爆下游
            res: list[CaseResult] = []
            for coro in coros:
                res.append(await coro)
            results[be] = res
            summaries.append(summarize(res))

    return summaries, results


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backends", default="lightrag",
                        help="逗号分隔：dify,lightrag（默认 lightrag）")
    parser.add_argument("--eval-set", default=str(DEFAULT_EVAL_SET), help="评估集 YAML 路径")
    parser.add_argument("--out", default=str(DEFAULT_REPORT_DIR), help="报告输出目录")
    args = parser.parse_args()

    eval_set_path = Path(args.eval_set)
    if not eval_set_path.exists():
        log.error("评估集文件不存在: %s", eval_set_path)
        sys.exit(1)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    cases = load_eval_set(eval_set_path)
    log.info("加载评估集 %d 条", len(cases))
    backends = [b.strip() for b in args.backends.split(",") if b.strip()]

    summaries, results = asyncio.run(run(backends, cases))

    ts = time.strftime("%Y%m%d-%H%M%S")
    md_path = out_dir / f"rag_eval_{ts}.md"
    json_path = out_dir / f"rag_eval_{ts}.json"

    md = render_markdown(summaries, results, cases)
    md_path.write_text(md, encoding="utf-8")

    json_path.write_text(
        json.dumps({
            "summaries": summaries,
            "results": {
                be: [r.__dict__ for r in rs] for be, rs in results.items()
            },
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    log.info("报告已写入: %s", md_path)
    log.info("原始数据: %s", json_path)
    # 控制台也 print summary
    for s in summaries:
        log.info("[%s] top1=%.1f%% recall@5=%.1f%% mrr=%.3f p95=%.0fms",
                 s["backend"], s["top1_hit_rate"] * 100,
                 s["recall_at_5"] * 100, s["mrr_at_5"], s["latency_p95_ms"])


if __name__ == "__main__":
    main()
