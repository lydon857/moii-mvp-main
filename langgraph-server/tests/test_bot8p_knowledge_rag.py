"""bot8p.tools.knowledge_rag 单元测试。"""

from __future__ import annotations

import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from apps.bot8p.tools.knowledge_rag import _parse_response_markdown, _normalize_chunks


# ── _parse_response_markdown 纯函数测试 ──────────────────────


class TestParseResponseMarkdown:
    def test_valid_chunks(self):
        md = """Entity:
```json
{"name": "test"}
```

Document Chunks (3):
```json
{"reference_id": "1", "content": "计费规则", "score": 0.9}
{"reference_id": "2", "content": "团购核销", "score": 0.8}
```
"""
        ref_map = {"1": "/docs/billing.md", "2": "/docs/group.md"}
        chunks = _parse_response_markdown(md, ref_map)
        assert len(chunks) == 2
        assert chunks[0]["content"] == "计费规则"
        assert chunks[0]["source"] == "/docs/billing.md"
        assert chunks[1]["source"] == "/docs/group.md"

    def test_no_chunks_section(self):
        chunks = _parse_response_markdown("No chunks here", {})
        assert chunks == []

    def test_empty_body(self):
        md = "Document Chunks:\n```json\n```"
        chunks = _parse_response_markdown(md, {})
        assert chunks == []

    def test_skips_invalid_json(self):
        md = """Document Chunks:
```json
{"content": "valid", "reference_id": "1"}
not json
{"content": "also valid", "reference_id": "2"}
```
"""
        chunks = _parse_response_markdown(md, {})
        assert len(chunks) == 2

    def test_skips_empty_content(self):
        md = """Document Chunks:
```json
{"content": "", "reference_id": "1"}
{"content": "real", "reference_id": "2"}
```
"""
        chunks = _parse_response_markdown(md, {})
        assert len(chunks) == 1
        assert chunks[0]["content"] == "real"

    def test_reference_id_mapping(self):
        md = """Document Chunks:
```json
{"content": "test", "reference_id": "42"}
```
"""
        ref_map = {"42": "/path/to/doc.md"}
        chunks = _parse_response_markdown(md, ref_map)
        assert chunks[0]["source"] == "/path/to/doc.md"


# ── _normalize_chunks 纯函数测试 ─────────────────────────────


class TestNormalizeChunks:
    def test_legacy_context_array(self):
        payload = {"context": [{"content": "test", "score": 0.9, "source": "/a.md"}]}
        result = _normalize_chunks(payload)
        assert result["total"] == 1
        assert result["chunks"][0]["content"] == "test"

    def test_legacy_data_array(self):
        payload = {"data": [{"content": "x", "score": 0.5}]}
        result = _normalize_chunks(payload)
        assert result["total"] == 1

    def test_1_4x_markdown_format(self):
        md = """Entity:
```json
{"name": "e1"}
```

Document Chunks:
```json
{"content": "chunk1", "reference_id": "1", "score": 0.9}
```
"""
        payload = {
            "response": md,
            "references": [{"reference_id": "1", "file_path": "/docs/test.md"}],
        }
        result = _normalize_chunks(payload)
        assert result["total"] == 1
        assert result["chunks"][0]["source"] == "/docs/test.md"

    def test_empty_payload(self):
        result = _normalize_chunks({})
        assert result["total"] == 0
        assert result["chunks"] == []

    def test_unknown_source_cleaned(self):
        payload = {"context": [{"content": "x", "source": "unknown_source"}]}
        result = _normalize_chunks(payload)
        assert result["chunks"][0]["source"] == ""

    def test_sorted_by_score(self):
        payload = {"context": [
            {"content": "low", "score": 0.1},
            {"content": "high", "score": 0.9},
        ]}
        result = _normalize_chunks(payload)
        assert result["chunks"][0]["score"] >= result["chunks"][1]["score"]


# ── knowledge_retrieve 集成测试 ──────────────────────────────


class TestKnowledgeRetrieve:
    @pytest.mark.asyncio
    async def test_url_not_configured(self):
        with patch("apps.bot8p.tools.knowledge_rag.LIGHTRAG_BOT8P_BASE_URL", ""):
            from apps.bot8p.tools.knowledge_rag import knowledge_retrieve
            from engine.tool_registry import UpstreamError
            with pytest.raises(UpstreamError, match="未配置"):
                await knowledge_retrieve({"query": "test"}, MagicMock())

    @pytest.mark.asyncio
    async def test_empty_query_raises(self):
        with patch("apps.bot8p.tools.knowledge_rag.LIGHTRAG_BOT8P_BASE_URL", "http://rag"):
            from apps.bot8p.tools.knowledge_rag import knowledge_retrieve
            from engine.tool_registry import UpstreamError
            with pytest.raises(UpstreamError, match="不能为空"):
                await knowledge_retrieve({"query": ""}, MagicMock())

    @pytest.mark.asyncio
    async def test_success(self):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"context": [{"content": "test", "score": 0.9}]}
        mock_client = AsyncMock()
        mock_client.post.return_value = mock_resp
        with patch("apps.bot8p.tools.knowledge_rag.LIGHTRAG_BOT8P_BASE_URL", "http://rag"):
            from apps.bot8p.tools.knowledge_rag import knowledge_retrieve
            result = await knowledge_retrieve({"query": "计费规则"}, mock_client)
            assert result["total"] >= 1

    @pytest.mark.asyncio
    async def test_http_error(self):
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_resp.text = "Internal Server Error"
        mock_client = AsyncMock()
        mock_client.post.return_value = mock_resp
        with patch("apps.bot8p.tools.knowledge_rag.LIGHTRAG_BOT8P_BASE_URL", "http://rag"):
            from apps.bot8p.tools.knowledge_rag import knowledge_retrieve
            from engine.tool_registry import UpstreamError
            with pytest.raises(UpstreamError, match="HTTP 500"):
                await knowledge_retrieve({"query": "test"}, mock_client)

    @pytest.mark.asyncio
    async def test_query_truncated(self):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"context": []}
        mock_client = AsyncMock()
        mock_client.post.return_value = mock_resp
        with patch("apps.bot8p.tools.knowledge_rag.LIGHTRAG_BOT8P_BASE_URL", "http://rag"):
            from apps.bot8p.tools.knowledge_rag import knowledge_retrieve
            long_query = "x" * 600
            await knowledge_retrieve({"query": long_query}, mock_client)
            body = mock_client.post.call_args[1].get("json") or mock_client.post.call_args[0][1]
            assert len(body["query"]) == 500
