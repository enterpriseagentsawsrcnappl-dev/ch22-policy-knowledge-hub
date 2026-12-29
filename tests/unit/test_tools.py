import pytest

from app import tools
from app.tools import PolicyError, mask_pii, scan_personal_data


def _user(store, uid):
    return store.get("user", uid)


def test_personal_data_kinds_are_detected():
    assert scan_personal_data("mail jane.doe@example.invalid") == ["email"]
    assert scan_personal_data("call 07700 900123") == ["phone"]
    assert scan_personal_data("NI AB 12 34 56 C on file") == ["national_insurance"]
    assert scan_personal_data("card 4111 1111 1111 1111") == ["card_number"]
    assert scan_personal_data("the speed limit is 20 miles per hour") == []


def test_mask_pii_masks_before_storage_and_replies():
    masked = mask_pii("email a@b.invalid card 4111 1111 1111 1111")
    assert "a@b.invalid" not in masked and "4111 1111" not in masked
    assert "[email masked]" in masked and "[card_number masked]" in masked


def test_documents_with_personal_data_are_flagged_before_indexing(store):
    # Acceptance: documents with personal data are flagged before indexing (seeded sample).
    flagged = [d for d in store.list("document") if d["status"] == "flagged"]
    assert [d["title"] for d in flagged] == ["Case File Sample"]
    assert flagged[0]["findings"] == {"1": ["email"]}
    assert store.chunk_count(flagged[0]["id"]) == 0


def test_flagged_document_pages_are_stored_masked(store, embedder):
    doc = tools.submit_document(store, _user(store, "u-transport-analyst"), "Leak", "Transport",
                                ["contact jane.doe@example.invalid"])
    assert doc["status"] == "flagged"
    assert "jane.doe@example.invalid" not in str(store.get("document", doc["id"]))


def test_clean_submission_waits_for_department_approval(store, embedder):
    doc = tools.submit_document(store, _user(store, "u-transport-analyst"), "New rule", "Transport",
                                ["Lorry weight limits are set by the regional office."])
    assert doc["status"] == "pending_approval"
    assert store.chunk_count(doc["id"]) == 0
    tools.approve_source(store, embedder, _user(store, "u-transport-lead"), doc["id"])
    assert store.chunk_count(doc["id"]) == 1


def test_analyst_cannot_approve_and_other_department_lead_cannot_approve(store, embedder):
    doc = tools.submit_document(store, _user(store, "u-transport-analyst"), "New rule", "Transport", ["a text about rules"])
    with pytest.raises(PolicyError) as analyst:
        tools.approve_source(store, embedder, _user(store, "u-transport-analyst"), doc["id"])
    assert analyst.value.status == 403
    with pytest.raises(PolicyError) as other:
        tools.approve_source(store, embedder, _user(store, "u-health-lead"), doc["id"])
    assert other.value.status == 403


def test_approval_twice_is_a_conflict(store, embedder):
    doc = next(d for d in store.list("document") if d["title"] == "Road Safety Standards 2026")
    with pytest.raises(PolicyError) as err:
        tools.approve_source(store, embedder, _user(store, "u-transport-lead"), doc["id"])
    assert err.value.status == 409


def test_analyst_cannot_submit_to_another_department(store):
    with pytest.raises(PolicyError) as err:
        tools.submit_document(store, _user(store, "u-transport-analyst"), "X", "Health", ["text"])
    assert err.value.status == 403


def test_withdrawn_document_disappears_from_search_immediately(store, embedder):
    # Acceptance: withdrawn documents disappear from answers within one hour (removal is immediate here).
    user = _user(store, "u-transport-analyst")
    before = tools.search_policy(store, embedder, user, "bus lane enforcement camera")
    assert before and before[0]["title"] == "Bus Lane Enforcement Policy"
    doc_id = before[0]["doc_id"]
    tools.withdraw_document(store, _user(store, "u-records-officer"), doc_id)
    assert store.chunk_count(doc_id) == 0
    assert all(h["doc_id"] != doc_id for h in tools.search_policy(store, embedder, user, "bus lane enforcement camera"))


def test_only_records_officer_can_withdraw(store):
    doc = next(d for d in store.list("document") if d["title"] == "Bus Lane Enforcement Policy")
    with pytest.raises(PolicyError) as err:
        tools.withdraw_document(store, _user(store, "u-transport-lead"), doc["id"])
    assert err.value.status == 403


def test_unknown_user_is_unauthenticated(store):
    with pytest.raises(PolicyError) as err:
        tools.list_documents(store, None)
    assert err.value.status == 401


def test_list_documents_is_limited_to_department_except_records_officer(store):
    transport = tools.list_documents(store, _user(store, "u-transport-analyst"))
    assert {d["department"] for d in transport} == {"Transport"}
    assert {d["department"] for d in tools.list_documents(store, _user(store, "u-records-officer"))} >= {"Transport", "Health"}


def test_search_filters_by_department_before_ranking(store, embedder):
    # The Health guidance mentions vaccination; a Transport user asking about it must get nothing from Health.
    hits = tools.search_policy(store, embedder, _user(store, "u-transport-analyst"), "vaccination programme guidance")
    assert all(h["title"] != "Vaccination Programme Guidance" for h in hits)
