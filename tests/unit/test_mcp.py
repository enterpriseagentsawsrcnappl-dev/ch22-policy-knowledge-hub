import asyncio

import pytest

from app import mcp_server
from app.llm import OfflineEmbedder
from app.seed import seed
from app.store import MemoryStore


def _bind():
    store = MemoryStore()
    embedder = OfflineEmbedder()
    seed(store, embedder)
    mcp_server.bind(store, embedder)


def test_mcp_server_exposes_the_three_policy_tools():
    names = {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}
    assert names == {"policy.search", "document.list", "document.withdraw"}


def test_mcp_search_uses_the_verified_user_scope():
    _bind()
    result = asyncio.run(mcp_server.mcp.call_tool("policy.search", {"user_id": "u-transport-analyst", "query": "school zone speed limit"}))
    text = str(result)
    assert "Road Safety Standards 2026" in text and "Vaccination" not in text


def test_mcp_withdraw_requires_records_officer():
    _bind()
    with pytest.raises(Exception, match="cannot perform"):
        asyncio.run(mcp_server.mcp.call_tool("document.withdraw", {"user_id": "u-transport-analyst", "doc_id": "x"}))
