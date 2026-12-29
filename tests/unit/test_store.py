from app.store import MemoryStore, cosine


def test_memory_store_put_get_list_round_trip():
    s = MemoryStore()
    rec = s.put("thing", {"name": "a"})
    assert s.get("thing", rec["id"])["name"] == "a"
    assert [r["name"] for r in s.list("thing")] == ["a"]
    assert s.get("thing", "missing") is None


def test_search_chunks_only_returns_requested_departments():
    s = MemoryStore()
    s.put_chunks([
        {"id": "1", "doc_id": "d1", "title": "t", "department": "A", "page": 1, "text": "x", "indexed_at": "", "embedding": [1.0, 0.0]},
        {"id": "2", "doc_id": "d2", "title": "t", "department": "B", "page": 1, "text": "y", "indexed_at": "", "embedding": [1.0, 0.0]},
    ])
    hits = s.search_chunks({"A"}, [1.0, 0.0], 5)
    assert [h["id"] for h in hits] == ["1"] and "embedding" not in hits[0]


def test_cosine_handles_zero_vectors():
    assert cosine([0.0, 0.0], [1.0, 0.0]) == 0.0
    assert round(cosine([1.0, 0.0], [1.0, 0.0]), 3) == 1.0
