"""Tools for the policy hub. Plain Python: the agent, the REST API and the MCP server all call these.

Scope comes from the user record found by the verified identity, never from question text.
Writes happen only through explicit calls (submit, approve, withdraw), and each checks the caller's role.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from app.llm import Embedder
from app.store import Store

PATTERNS: dict[str, re.Pattern[str]] = {
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
    "phone": re.compile(r"(?:\+44\s?|\b0)7\d{3}\s?\d{6}\b"),
    "national_insurance": re.compile(r"\b[A-CEGHJ-PR-TW-Z]{2}\s?\d{2}\s?\d{2}\s?\d{2}\s?[A-D]\b"),
    "card_number": re.compile(r"\b\d(?:[ -]?\d){12,18}\b"),
}
ROLE_SUBMITTERS = {"policy_analyst", "records_officer"}


class PolicyError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def utcnow() -> datetime:
    return datetime.now(UTC)


def iso(moment: datetime) -> str:
    return moment.isoformat()


def scan_personal_data(text: str) -> list[str]:
    """Kinds of personal data found in the text (empty list means clean)."""
    return sorted(kind for kind, pattern in PATTERNS.items() if pattern.search(text))


def mask_pii(text: str) -> str:
    """Mask personal data before storage and before any reply."""
    for kind, pattern in PATTERNS.items():
        text = pattern.sub(f"[{kind} masked]", text)
    return text


def _require(user: dict[str, Any] | None, roles: set[str]) -> dict[str, Any]:
    if user is None:
        raise PolicyError(401, "unauthenticated", "unknown user")
    if user["role"] not in roles:
        raise PolicyError(403, "forbidden", f"role {user['role']} cannot perform this action")
    return user


def submit_document(store: Store, user: dict[str, Any] | None, title: str, department: str, pages: list[str]) -> dict[str, Any]:
    """Submit a document. Personal data flags it before indexing; clean documents wait for department approval."""
    user = _require(user, ROLE_SUBMITTERS)
    if user["role"] == "policy_analyst" and user["department"] != department:
        raise PolicyError(403, "forbidden", "analysts can only submit to their own department")
    findings = {str(i): scan_personal_data(p) for i, p in enumerate(pages, 1)}
    findings = {page: kinds for page, kinds in findings.items() if kinds}
    return store.put("document", {
        "title": title[:200], "department": department,
        "status": "flagged" if findings else "pending_approval",
        "pages": [mask_pii(p) for p in pages], "findings": findings,
        "submitted_by": user["id"], "submitted_at": iso(utcnow()),
        "approved_by": None, "indexed_at": None, "withdrawn_at": None,
    })


def approve_source(store: Store, embedder: Embedder, user: dict[str, Any] | None, doc_id: str) -> dict[str, Any]:
    """Department lead approves a clean document. Only then are its pages embedded and indexed."""
    user = _require(user, {"department_lead"})
    doc = store.get("document", doc_id)
    if doc is None:
        raise PolicyError(404, "not_found", "document not found")
    if user["department"] != doc["department"]:
        raise PolicyError(403, "forbidden", "only the lead of the owning department can approve")
    if doc["status"] != "pending_approval":
        raise PolicyError(409, "conflict", f"document is {doc['status']}, not pending approval")
    now = iso(utcnow())
    store.put_chunks([
        {"id": f"{doc_id}:p{n}", "doc_id": doc_id, "title": doc["title"], "department": doc["department"],
         "page": n, "text": text, "indexed_at": now, "embedding": embedder.embed(text)}
        for n, text in enumerate(doc["pages"], 1)
    ])
    doc.update(status="indexed", approved_by=user["id"], indexed_at=now)
    return store.put("document", doc)


def withdraw_document(store: Store, user: dict[str, Any] | None, doc_id: str) -> dict[str, Any]:
    """Records officer withdraws a document: its chunks leave the index at once."""
    _require(user, {"records_officer"})
    doc = store.get("document", doc_id)
    if doc is None:
        raise PolicyError(404, "not_found", "document not found")
    store.delete_chunks(doc_id)
    doc.update(status="withdrawn", withdrawn_at=iso(utcnow()))
    return store.put("document", doc)


def list_documents(store: Store, user: dict[str, Any] | None) -> list[dict[str, Any]]:
    user = _require(user, {"policy_analyst", "department_lead", "records_officer"})
    docs = store.list("document")
    if user["role"] != "records_officer":
        docs = [d for d in docs if d["department"] == user["department"]]
    return [{k: d[k] for k in ("id", "title", "department", "status")} | {"page_count": len(d["pages"])} for d in docs]


def search_policy(store: Store, embedder: Embedder, user: dict[str, Any], query: str,
                  limit: int = 3, min_score: float = 0.05) -> list[dict[str, Any]]:
    """Top passages the user's department may read. The filter runs before ranking."""
    rows = store.search_chunks({user["department"]}, embedder.embed(query), limit * 3)
    hits: list[dict[str, Any]] = []
    for row in rows:
        if row["score"] < min_score:
            continue
        doc = store.get("document", row["doc_id"])
        # Defence in depth: a withdrawn or foreign document never leaves the index, even if a chunk survived.
        if doc is None or doc["status"] != "indexed" or doc["department"] != user["department"]:
            continue
        hits.append({"doc_id": row["doc_id"], "title": row["title"], "page": row["page"],
                     "score": row["score"], "excerpt": row["text"][:200]})
        if len(hits) == limit:
            break
    return hits
