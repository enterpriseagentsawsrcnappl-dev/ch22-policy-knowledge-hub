"""Demo data: synthetic users and synthetic policy documents. No real personal data.

Documents go through the real submit and approve tools, so the seed exercises the same gates as the API.
"""

from __future__ import annotations

from app.llm import Embedder
from app.store import Store
from app.tools import approve_source, submit_document

USERS = [
    {"id": "u-transport-analyst", "name": "Demo Analyst (Transport)", "department": "Transport", "role": "policy_analyst"},
    {"id": "u-transport-lead", "name": "Demo Lead (Transport)", "department": "Transport", "role": "department_lead"},
    {"id": "u-health-analyst", "name": "Demo Analyst (Health)", "department": "Health", "role": "policy_analyst"},
    {"id": "u-health-lead", "name": "Demo Lead (Health)", "department": "Health", "role": "department_lead"},
    {"id": "u-housing-lead", "name": "Demo Lead (Housing)", "department": "Housing", "role": "department_lead"},
    {"id": "u-records-officer", "name": "Demo Records Officer", "department": "Central", "role": "records_officer"},
]

DOCUMENTS = [
    {"title": "Road Safety Standards 2026", "department": "Transport", "submitter": "u-transport-analyst",
     "approver": "u-transport-lead", "pages": [
        "Road safety standards set the speed limits for school zones at twenty miles per hour during term time.",
        "Every road safety audit must record the date, the inspector and the remedial actions for each hazard.",
     ]},
    {"title": "Bus Lane Enforcement Policy", "department": "Transport", "submitter": "u-transport-analyst",
     "approver": "u-transport-lead", "pages": [
        "Bus lane enforcement uses camera evidence reviewed by a trained officer before any penalty notice is issued.",
     ]},
    {"title": "Vaccination Programme Guidance", "department": "Health", "submitter": "u-health-analyst",
     "approver": "u-health-lead", "pages": [
        "The vaccination programme guidance covers eligibility windows, booking channels and cold-chain storage rules.",
     ]},
    {"title": "Case File Sample", "department": "Transport", "submitter": "u-transport-analyst",
     "approver": None, "pages": [
        "Sample case note: the applicant can be reached at applicant.sample@example.invalid for follow-up.",
     ]},
    {"title": "Social Housing Allocation Policy", "department": "Housing", "submitter": "u-records-officer",
     "approver": None, "pages": [
        "Social housing allocation prioritises households with medical needs and families in temporary accommodation.",
     ]},
]


def seed(store: Store, embedder: Embedder) -> None:
    if store.list("user"):
        return
    for user in USERS:
        store.put("user", user)
    for spec in DOCUMENTS:
        doc = submit_document(store, store.get("user", spec["submitter"]), spec["title"], spec["department"], spec["pages"])
        if spec["approver"] is not None:
            approve_source(store, embedder, store.get("user", spec["approver"]), doc["id"])
