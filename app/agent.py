"""Policy question-answering agent: one plain loop per question.

Steps: resolve the user from the verified identity -> search only the user's department -> answer
with citations, or say no source was found. It never guesses, and it cannot widen its own scope:
the department comes from the user record, never from the question. Each question writes an audit row.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.config import Settings
from app.llm import Embedder
from app.store import Store
from app.tools import iso, mask_pii, search_policy, utcnow


@dataclass
class Answer:
    answer: str | None
    citations: list[dict[str, Any]] = field(default_factory=list)
    denied: bool = False
    reason: str = ""
    trace: list[str] = field(default_factory=list)


class PolicyAgent:
    def __init__(self, store: Store, embedder: Embedder, settings: Settings) -> None:
        self._store = store
        self._embedder = embedder
        self._settings = settings

    def answer(self, user_id: str, question: str) -> Answer:
        trace: list[str] = []
        user = self._store.get("user", user_id)
        if user is None:
            trace.append("user:unknown")
            return Answer(None, denied=True, reason="unknown user", trace=trace)
        trace.append(f"user:{user['department']}:{user['role']}")
        trace.append("scope:department-from-identity")

        hits = search_policy(self._store, self._embedder, user, question, min_score=self._settings.min_score)
        trace.append(f"search:{len(hits)}")
        decision = "answered" if hits else "no-source"
        self._store.put("audit", {"user_id": user_id, "department": user["department"], "decision": decision,
                                  "doc_ids": [h["doc_id"] for h in hits], "question": mask_pii(question)[:200],
                                  "at": iso(utcnow())})
        if not hits:
            return Answer(None, reason="no source in your department", trace=trace)

        best = hits[0]
        text = f"According to {best['title']} (page {best['page']}): {best['excerpt']}"
        return Answer(mask_pii(text), citations=hits, reason="answered from department sources", trace=trace)
