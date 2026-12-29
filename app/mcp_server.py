"""MCP server exposing the policy hub tools (Model Context Protocol, official Python SDK / FastMCP).

Run over stdio for an MCP client:  python -m app.mcp_server
Every tool takes the user_id the host has verified; scope always comes from that user's record.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from app import tools as policy_tools
from app.config import get_settings
from app.llm import Embedder, build_embedder
from app.store import Store, build_store

mcp = FastMCP("policy-knowledge-hub")
_ctx: dict[str, Any] = {}


def bind(store: Store, embedder: Embedder) -> None:
    _ctx["store"] = store
    _ctx["embedder"] = embedder


def _bind_default() -> None:
    if "store" not in _ctx:
        settings = get_settings()
        bind(build_store(settings.database_url), build_embedder(settings))


def _user(user_id: str) -> dict[str, Any] | None:
    _bind_default()
    return _ctx["store"].get("user", user_id)


@mcp.tool(name="policy.search")
def policy_search(user_id: str, query: str) -> list[dict[str, Any]]:
    """Passages from policy documents the user's department may read, each with document and page."""
    _bind_default()
    user = _user(user_id)
    if user is None:
        return []
    return policy_tools.search_policy(_ctx["store"], _ctx["embedder"], user, query, min_score=get_settings().min_score)


@mcp.tool(name="document.list")
def document_list(user_id: str) -> list[dict[str, Any]]:
    """Documents visible to the user (their department; records officers see all)."""
    _bind_default()
    return policy_tools.list_documents(_ctx["store"], _user(user_id))


@mcp.tool(name="document.withdraw")
def document_withdraw(user_id: str, doc_id: str) -> dict[str, Any]:
    """Withdraw a document from search. Records officers only; the write is an explicit tool call."""
    _bind_default()
    return policy_tools.withdraw_document(_ctx["store"], _user(user_id), doc_id)


if __name__ == "__main__":
    mcp.run()
