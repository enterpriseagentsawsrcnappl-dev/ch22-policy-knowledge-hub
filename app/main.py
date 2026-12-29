"""HTTP API for the policy knowledge hub. Swagger UI is served at /docs, OpenAPI at /openapi.json.

Identity comes from the X-User-Id header set by the gateway. Department and role come from the user record.
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import mcp_server
from app import tools as policy_tools
from app.agent import PolicyAgent
from app.config import Settings, get_settings
from app.llm import Embedder, build_embedder
from app.seed import seed
from app.store import Store, build_store
from app.tools import PolicyError

app = FastAPI(
    title="Government Policy Knowledge Hub (ch22)",
    version="0.1.0",
    description="Answers policy questions from department-scoped documents, with a citation for every answer. "
                "Personal data is flagged before indexing; new sources need department lead approval. "
                "PRD: PRD-CH22-POLICY-KNOWLEDGE-HUB.",
)


class QuestionIn(BaseModel):
    question: str = Field(min_length=1, max_length=500, examples=["What is the school zone speed limit?"])


class CitationOut(BaseModel):
    doc_id: str
    title: str
    page: int
    score: float
    excerpt: str


class AnswerOut(BaseModel):
    answer: str | None = Field(description="Answer text, or null when no source applies.")
    citations: list[CitationOut]
    denied: bool
    reason: str
    trace: list[str]


class DocumentIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    department: str = Field(min_length=1, max_length=60)
    pages: list[str] = Field(min_length=1, max_length=50)


class DocumentOut(BaseModel):
    id: str
    title: str
    department: str
    status: str
    findings: dict[str, list[str]] = Field(description="Personal-data kinds found, by page number.")
    approved_by: str | None
    indexed_at: str | None
    withdrawn_at: str | None


class DocumentSummaryOut(BaseModel):
    id: str
    title: str
    department: str
    status: str
    page_count: int


class MeOut(BaseModel):
    id: str
    name: str
    department: str
    role: str


class ErrorOut(BaseModel):
    code: str
    message: str


_state: dict[str, Any] = {}


def get_store() -> Store:
    return _state["store"]


def get_embedder() -> Embedder:
    return _state["embedder"]


def get_agent() -> PolicyAgent:
    return _state["agent"]


def current_user(request: Request) -> dict[str, Any]:
    """The verified user comes from the X-User-Id header set by the gateway, never from the body."""
    user_id = request.headers.get("X-User-Id")
    if not user_id:
        raise PolicyError(401, "unauthenticated", "X-User-Id header is required")
    user = get_store().get("user", user_id)
    if user is None:
        raise PolicyError(401, "unauthenticated", "unknown user")
    return user


@app.on_event("startup")
def startup() -> None:
    settings: Settings = get_settings()
    store = build_store(settings.database_url)
    embedder = build_embedder(settings)
    seed(store, embedder)
    _state.update(store=store, embedder=embedder, agent=PolicyAgent(store, embedder, settings))
    mcp_server.bind(store, embedder)


@app.exception_handler(PolicyError)
async def policy_error(request: Request, exc: PolicyError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"code": exc.code, "message": exc.message})


@app.get("/health/live", tags=["health"], summary="Liveness probe")
def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"], summary="Readiness probe")
def ready() -> dict[str, str]:
    return {"status": "ok", "store": "postgres" if get_settings().database_url else "memory"}


@app.get("/v1/me", response_model=MeOut, tags=["identity"], summary="The verified user and their scope",
         responses={401: {"model": ErrorOut}})
def me(user: dict[str, Any] = Depends(current_user)) -> MeOut:
    return MeOut(id=user["id"], name=user["name"], department=user["department"], role=user["role"])


@app.post("/v1/questions", response_model=AnswerOut, tags=["questions"],
          summary="Ask a policy question; answers use only the user's department",
          responses={401: {"model": ErrorOut}})
def ask(body: QuestionIn, user: dict[str, Any] = Depends(current_user)) -> AnswerOut:
    result = get_agent().answer(user["id"], body.question)
    return AnswerOut(answer=result.answer, citations=[CitationOut(**c) for c in result.citations],
                     denied=result.denied, reason=result.reason, trace=result.trace)


@app.get("/v1/documents", response_model=list[DocumentSummaryOut], tags=["documents"],
         summary="Documents visible to the user", responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def list_documents(user: dict[str, Any] = Depends(current_user)) -> list[DocumentSummaryOut]:
    return [DocumentSummaryOut(**d) for d in policy_tools.list_documents(get_store(), user)]


@app.post("/v1/documents", response_model=DocumentOut, status_code=201, tags=["documents"],
          summary="Submit a document; personal data flags it before indexing",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def submit(body: DocumentIn, user: dict[str, Any] = Depends(current_user)) -> DocumentOut:
    doc = policy_tools.submit_document(get_store(), user, body.title, body.department, body.pages)
    return _doc_out(doc)


@app.get("/v1/documents/{doc_id}", response_model=DocumentOut, tags=["documents"],
         summary="Status of one document in the user's department",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}})
def get_document(doc_id: str, user: dict[str, Any] = Depends(current_user)) -> DocumentOut:
    doc = get_store().get("document", doc_id)
    if doc is None:
        raise PolicyError(404, "not_found", "document not found")
    if user["role"] != "records_officer" and doc["department"] != user["department"]:
        raise PolicyError(403, "forbidden", "document belongs to another department")
    return _doc_out(doc)


@app.post("/v1/documents/{doc_id}/approve", response_model=DocumentOut, tags=["documents"],
          summary="Department lead approves a clean document and it is indexed",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}, 409: {"model": ErrorOut}})
def approve(doc_id: str, user: dict[str, Any] = Depends(current_user)) -> DocumentOut:
    return _doc_out(policy_tools.approve_source(get_store(), get_embedder(), user, doc_id))


@app.post("/v1/documents/{doc_id}/withdraw", response_model=DocumentOut, tags=["documents"],
          summary="Withdraw a document from search (records officers)",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}})
def withdraw(doc_id: str, user: dict[str, Any] = Depends(current_user)) -> DocumentOut:
    return _doc_out(policy_tools.withdraw_document(get_store(), user, doc_id))


def _doc_out(doc: dict[str, Any]) -> DocumentOut:
    return DocumentOut(id=doc["id"], title=doc["title"], department=doc["department"], status=doc["status"],
                       findings=doc.get("findings", {}), approved_by=doc.get("approved_by"),
                       indexed_at=doc.get("indexed_at"), withdrawn_at=doc.get("withdrawn_at"))
