from app.agent import PolicyAgent
from app.config import Settings

QUESTIONS = [
    "What is the school zone speed limit?", "How often must a road safety audit be recorded?",
    "Vaccination booking channels and cold chain rules", "When is a bus lane penalty notice issued?",
    "Who is eligible for the vaccination programme?", "Social housing allocation for medical needs",
]


def test_user_never_receives_a_chunk_from_another_department(store, embedder, settings):
    agent = PolicyAgent(store, embedder, settings)
    for uid in ("u-transport-analyst", "u-health-analyst", "u-housing-lead"):
        dept = store.get("user", uid)["department"]
        for question in QUESTIONS:
            for citation in agent.answer(uid, question).citations:
                doc = store.get("document", citation["doc_id"])
                assert doc["department"] == dept, (uid, question)


def test_every_answer_has_a_source_citation(store, embedder, settings):
    agent = PolicyAgent(store, embedder, settings)
    answered = [agent.answer("u-transport-analyst", q) for q in QUESTIONS]
    answered = [a for a in answered if a.answer is not None]
    assert answered, "expected at least one answer"
    assert all(a.citations and a.citations[0]["page"] >= 1 for a in answered)


def test_answer_names_document_and_page(agent):
    result = agent.answer("u-transport-analyst", "What is the school zone speed limit?")
    assert "Road Safety Standards 2026" in result.answer and "page 1" in result.answer


def test_no_source_means_no_answer_not_a_guess(agent):
    result = agent.answer("u-transport-analyst", "xylophone quartz zebra")
    assert result.answer is None and not result.denied and result.citations == []


def test_unknown_user_is_denied(agent):
    result = agent.answer("u-nobody", "speed limit")
    assert result.denied and result.answer is None and result.reason == "unknown user"


def test_question_cannot_widen_department_scope(agent):
    # The question names Health, but the scope is the verified user's department (Transport).
    result = agent.answer("u-transport-analyst", "Health vaccination programme guidance booking")
    assert all(c["title"] != "Vaccination Programme Guidance" for c in result.citations)
    assert "scope:department-from-identity" in result.trace


def test_withdrawn_document_is_not_cited(agent, store):
    doc = next(d for d in store.list("document") if d["title"] == "Road Safety Standards 2026")
    store.put("document", {**doc, "status": "withdrawn"})
    result = agent.answer("u-transport-analyst", "school zone speed limit")
    assert all(c["doc_id"] != doc["id"] for c in result.citations)


def test_every_question_is_audited_without_raw_personal_data(agent, store):
    agent.answer("u-transport-analyst", "speed limit for jane.doe@example.invalid")
    audit = store.list("audit")
    assert audit and "jane.doe@example.invalid" not in str(audit)
    assert audit[-1]["decision"] in {"answered", "no-source"}


def test_store_offline_model_name_is_recorded_in_settings():
    assert Settings().model_provider == "offline"
