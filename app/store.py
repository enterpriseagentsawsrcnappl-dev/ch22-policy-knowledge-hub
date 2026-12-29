"""Store for the policy hub.

MemoryStore serves tests and the local demo. PostgresStore serves the compose stack: records (users,
documents, audit) live in one JSONB table, and chunks carry an embedding in a pgvector column.
The department filter runs before ranking, so other departments are never scored.
"""

from __future__ import annotations

import json
import math
import uuid
from typing import Any, Protocol

from app.llm import EMBEDDING_DIM


class Store(Protocol):
    def put(self, kind: str, record: dict[str, Any]) -> dict[str, Any]: ...
    def get(self, kind: str, record_id: str) -> dict[str, Any] | None: ...
    def list(self, kind: str) -> list[dict[str, Any]]: ...
    def put_chunks(self, chunks: list[dict[str, Any]]) -> None: ...
    def delete_chunks(self, doc_id: str) -> None: ...
    def chunk_count(self, doc_id: str) -> int: ...
    def search_chunks(self, departments: set[str], vector: list[float], limit: int) -> list[dict[str, Any]]: ...


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class MemoryStore:
    def __init__(self) -> None:
        self._data: dict[tuple[str, str], dict[str, Any]] = {}
        self._chunks: dict[str, dict[str, Any]] = {}

    def put(self, kind: str, record: dict[str, Any]) -> dict[str, Any]:
        rec = dict(record)
        rec.setdefault("id", str(uuid.uuid4()))
        self._data[(kind, rec["id"])] = rec
        return dict(rec)

    def get(self, kind: str, record_id: str) -> dict[str, Any] | None:
        rec = self._data.get((kind, record_id))
        return dict(rec) if rec else None

    def list(self, kind: str) -> list[dict[str, Any]]:
        return [dict(v) for (k, _), v in self._data.items() if k == kind]

    def put_chunks(self, chunks: list[dict[str, Any]]) -> None:
        for chunk in chunks:
            self._chunks[chunk["id"]] = dict(chunk)

    def delete_chunks(self, doc_id: str) -> None:
        for chunk_id in [cid for cid, c in self._chunks.items() if c["doc_id"] == doc_id]:
            del self._chunks[chunk_id]

    def chunk_count(self, doc_id: str) -> int:
        return sum(1 for c in self._chunks.values() if c["doc_id"] == doc_id)

    def search_chunks(self, departments: set[str], vector: list[float], limit: int) -> list[dict[str, Any]]:
        scored = [(cosine(vector, c["embedding"]), c) for c in self._chunks.values() if c["department"] in departments]
        scored.sort(key=lambda s: (-s[0], s[1]["id"]))
        return [{**{k: v for k, v in c.items() if k != "embedding"}, "score": round(s, 4)} for s, c in scored[:limit]]


class PostgresStore:  # pragma: no cover (exercised by compose check)
    """JSONB records plus a pgvector `chunks` table. Creates its schema on first use."""

    def __init__(self, database_url: str) -> None:
        import psycopg

        self._conn = psycopg.connect(database_url, autocommit=True)
        self._conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS records ("
            " kind text NOT NULL, id text NOT NULL, data jsonb NOT NULL,"
            " created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (kind, id))"
        )
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS chunks ("
            f" id text PRIMARY KEY, doc_id text NOT NULL, title text NOT NULL, department text NOT NULL,"
            f" page int NOT NULL, text text NOT NULL, indexed_at text NOT NULL, embedding vector({EMBEDDING_DIM}) NOT NULL)"
        )

    def put(self, kind: str, record: dict[str, Any]) -> dict[str, Any]:
        rec = dict(record)
        rec.setdefault("id", str(uuid.uuid4()))
        self._conn.execute(
            "INSERT INTO records (kind, id, data) VALUES (%s, %s, %s::jsonb) "
            "ON CONFLICT (kind, id) DO UPDATE SET data = EXCLUDED.data",
            (kind, rec["id"], json.dumps(rec)),
        )
        return rec

    def get(self, kind: str, record_id: str) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT data FROM records WHERE kind = %s AND id = %s", (kind, record_id)).fetchone()
        return row[0] if row else None

    def list(self, kind: str) -> list[dict[str, Any]]:
        rows = self._conn.execute("SELECT data FROM records WHERE kind = %s ORDER BY created_at", (kind,)).fetchall()
        return [r[0] for r in rows]

    def put_chunks(self, chunks: list[dict[str, Any]]) -> None:
        for c in chunks:
            vec = "[" + ",".join(str(x) for x in c["embedding"]) + "]"
            self._conn.execute(
                "INSERT INTO chunks (id, doc_id, title, department, page, text, indexed_at, embedding) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s::vector) ON CONFLICT (id) DO NOTHING",
                (c["id"], c["doc_id"], c["title"], c["department"], c["page"], c["text"], c["indexed_at"], vec),
            )

    def delete_chunks(self, doc_id: str) -> None:
        self._conn.execute("DELETE FROM chunks WHERE doc_id = %s", (doc_id,))

    def chunk_count(self, doc_id: str) -> int:
        return self._conn.execute("SELECT count(*) FROM chunks WHERE doc_id = %s", (doc_id,)).fetchone()[0]

    def search_chunks(self, departments: set[str], vector: list[float], limit: int) -> list[dict[str, Any]]:
        vec = "[" + ",".join(str(x) for x in vector) + "]"
        rows = self._conn.execute(
            "SELECT id, doc_id, title, department, page, text, indexed_at, 1 - (embedding <=> %s::vector) AS score "
            "FROM chunks WHERE department = ANY(%s) ORDER BY embedding <=> %s::vector LIMIT %s",
            (vec, list(departments), vec, limit),
        ).fetchall()
        keys = ("id", "doc_id", "title", "department", "page", "text", "indexed_at", "score")
        return [{**dict(zip(keys, r[:-1])), "score": round(float(r[-1]), 4)} for r in rows]


def build_store(database_url: str | None) -> Store:
    return PostgresStore(database_url) if database_url else MemoryStore()
