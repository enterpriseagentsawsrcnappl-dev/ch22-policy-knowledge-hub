import pytest
from fastapi.testclient import TestClient

from app import main
from app.agent import PolicyAgent
from app.config import Settings
from app.llm import OfflineEmbedder
from app.seed import seed
from app.store import MemoryStore


@pytest.fixture
def client():
    store = MemoryStore()
    embedder = OfflineEmbedder()
    seed(store, embedder)
    main._state.update(store=store, embedder=embedder, agent=PolicyAgent(store, embedder, Settings()))
    return TestClient(main.app)


def h(uid):
    return {"X-User-Id": uid}


def test_health(client):
    assert client.get("/health/live").json() == {"status": "ok"}


def test_missing_identity_is_unauthenticated(client):
    r = client.post("/v1/questions", json={"question": "speed limit"})
    assert r.status_code == 401 and r.json()["code"] == "unauthenticated"


def test_unknown_user_is_denied(client):
    r = client.get("/v1/me", headers=h("u-nobody"))
    assert r.status_code == 401


def test_me_returns_department_and_role(client):
    body = client.get("/v1/me", headers=h("u-health-analyst")).json()
    assert body["department"] == "Health" and body["role"] == "policy_analyst"


def test_question_returns_answer_with_citation(client):
    r = client.post("/v1/questions", json={"question": "school zone speed limit"}, headers=h("u-transport-analyst"))
    body = r.json()
    assert r.status_code == 200 and body["answer"] and body["citations"][0]["page"] == 1


def test_empty_question_is_rejected(client):
    r = client.post("/v1/questions", json={"question": ""}, headers=h("u-transport-analyst"))
    assert r.status_code == 422


def test_documents_are_scoped_to_department(client):
    depts = {d["department"] for d in client.get("/v1/documents", headers=h("u-health-analyst")).json()}
    assert depts == {"Health"}


def test_analyst_cannot_read_another_departments_document(client):
    docs = client.get("/v1/documents", headers=h("u-health-analyst")).json()
    transport = client.get("/v1/documents", headers=h("u-transport-analyst")).json()
    r = client.get(f"/v1/documents/{transport[0]['id']}", headers=h("u-health-analyst"))
    assert r.status_code == 403 and r.json()["code"] == "forbidden"
    assert docs


def test_submit_returns_201_and_flags_personal_data(client):
    r = client.post("/v1/documents", json={"title": "Note", "department": "Transport",
                                           "pages": ["reach me at a.b@example.invalid"]},
                    headers=h("u-transport-analyst"))
    assert r.status_code == 201 and r.json()["status"] == "flagged" and r.json()["findings"] == {"1": ["email"]}


def test_analyst_cannot_approve(client):
    doc = client.post("/v1/documents", json={"title": "New", "department": "Transport", "pages": ["plain policy text"]},
                      headers=h("u-transport-analyst")).json()
    r = client.post(f"/v1/documents/{doc['id']}/approve", headers=h("u-transport-analyst"))
    assert r.status_code == 403


def test_lead_approves_then_records_officer_withdraws(client):
    doc = client.post("/v1/documents", json={"title": "New", "department": "Transport", "pages": ["plain policy text"]},
                      headers=h("u-transport-analyst")).json()
    approved = client.post(f"/v1/documents/{doc['id']}/approve", headers=h("u-transport-lead")).json()
    assert approved["status"] == "indexed" and approved["approved_by"] == "u-transport-lead"
    assert client.post(f"/v1/documents/{doc['id']}/withdraw", headers=h("u-transport-analyst")).status_code == 403
    withdrawn = client.post(f"/v1/documents/{doc['id']}/withdraw", headers=h("u-records-officer"))
    assert withdrawn.status_code == 200 and withdrawn.json()["status"] == "withdrawn"


def test_unknown_document_is_404(client):
    assert client.post("/v1/documents/nope/approve", headers=h("u-transport-lead")).status_code == 404


def test_openapi_documents_every_route_with_summary(client):
    spec = client.get("/openapi.json").json()
    for path in ("/v1/me", "/v1/questions", "/v1/documents", "/v1/documents/{doc_id}", "/v1/documents/{doc_id}/approve",
                 "/v1/documents/{doc_id}/withdraw"):
        assert path in spec["paths"]
        assert all("summary" in op and "tags" in op for op in spec["paths"][path].values())
