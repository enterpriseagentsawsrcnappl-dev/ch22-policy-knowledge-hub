# ch22 Policy Knowledge Hub

A small question-answering agent over government policy documents. Each user sees only their own
department's documents. Every answer cites the document and page, personal data is flagged before
indexing, and new sources need a department lead's approval. Synthetic data only.

## Architecture and flow diagrams

Short forms. Full diagrams with notes are in [docs/architecture.md](docs/architecture.md), [docs/request-flow.md](docs/request-flow.md), [docs/agentic-flow.md](docs/agentic-flow.md) and [docs/mcp-agent-invocations.md](docs/mcp-agent-invocations.md).

Components:

```mermaid
flowchart LR
    User["Employee (X-User-Id)"] --> API["app/main.py FastAPI"]
    API --> Agent["app/agent.py PolicyAgent"]
    Agent --> Tools["app/tools.py search_policy"]
    Tools --> Store["app/store.py Store (pgvector chunks)"]
```

Request flow:

```mermaid
sequenceDiagram
    participant Client as Employee client
    participant API as app/main.py
    participant Agent as PolicyAgent
    Client->>API: POST /v1/questions
    API->>Agent: answer(user_id, question)
    Agent-->>API: Answer with citations or no source
    API-->>Client: 200 AnswerOut
```

Agentic flow:

```mermaid
stateDiagram-v2
    [*] --> ResolveUser
    ResolveUser --> Denied: unknown user
    ResolveUser --> Search: department from identity
    Search --> Answered: hits
    Search --> NoSource: no hits
    Answered --> Audited
    NoSource --> Audited
    Audited --> [*]
    Denied --> [*]
```

MCP and tool invocations:

```mermaid
sequenceDiagram
    participant Agent as PolicyAgent
    participant MCP as app/mcp_server.py (FastMCP)
    participant Tools as app/tools.py
    Agent->>Tools: search_policy
    MCP->>Tools: policy.search, document.list, document.withdraw
```

## Architecture

- `app/agent.py`: one plain function-calling loop (no LangGraph; approval is a recorded decision in `tools.py`, not a graph). Steps: resolve the user from the verified identity,
  search only that user's department, answer with a citation or say no source applies. Each question
  writes an audit row without raw question text.
- `app/tools.py`: plain-Python tools (`submit_document`, `approve_source`, `withdraw_document`,
  `list_documents`, `search_policy`) plus the personal-data scanner and masking. Each write checks the
  caller's role. The department filter runs before ranking.
- `app/store.py`: `MemoryStore` for tests and `PostgresStore` for compose. Postgres uses JSONB records and a
  pgvector `chunks` table (`vector(256)`, cosine distance `<=>`).
- `app/llm.py`: `OfflineEmbedder` (deterministic hashed bag of words) and `BedrockEmbedder` (Titan Text
  Embeddings V2) selected by `POLICY_MODEL_PROVIDER=bedrock`.
- `app/mcp_server.py`: FastMCP server calling the same tools.
- `app/main.py`: FastAPI app. Identity comes from `X-User-Id`; errors use `{"code", "message"}`.

Document lifecycle: `submitted` → `flagged` (personal data found, never indexed) or `pending_approval` →
`indexed` (department lead approves) → `withdrawn` (records officer; chunks are deleted at once).

## Endpoints

| Method | Path | Who | Purpose |
|---|---|---|---|
| GET | `/health/live`, `/health/ready` | anyone | probes |
| GET | `/v1/me` | any known user | verified identity and scope |
| POST | `/v1/questions` | any known user | answer from own department, with citations |
| GET | `/v1/documents` | analysts, leads, records officer | documents in scope |
| POST | `/v1/documents` | analyst (own department), records officer | submit a document (201) |
| GET | `/v1/documents/{doc_id}` | own department | document status and findings |
| POST | `/v1/documents/{doc_id}/approve` | department lead | index a clean document |
| POST | `/v1/documents/{doc_id}/withdraw` | records officer | remove from search |

Swagger UI: `/docs`. OpenAPI: `/openapi.json`.

## MCP tools

- `policy.search(user_id, query)`
- `document.list(user_id)`
- `document.withdraw(user_id, doc_id)` (records officer only)

Run over stdio: `python -m app.mcp_server`.

## Run with Docker Compose

```
docker compose up --build
curl http://localhost:19022/health/live
curl -X POST http://localhost:19022/v1/questions -H 'Content-Type: application/json' \
  -H 'X-User-Id: u-transport-analyst' -d '{"question":"What is the school zone speed limit?"}'
```

API on port 19022, PostgreSQL with pgvector on port 25022. The database password in
`docker-compose.yml` is a local-only demo value.

## Tests

From this folder: `python -m pytest -q tests/unit --cov=app --cov-report=term`

Measured: **41 passed**, **94% line coverage** of `app/`. The `PostgresStore` and `BedrockEmbedder`
classes are excluded (`pragma: no cover`), since compose and AWS cover them.

Acceptance criteria tested offline:
- A user never receives a chunk from another department (all users, several questions).
- Documents with personal data are flagged before indexing (seeded sample) and never indexed.
- Every answer has a source citation (document and page).
- Withdrawn documents disappear from answers (removal is immediate; the 1-hour SLA is met a fortiori).

Safety rules tested: deny unknown users; question text cannot widen the department; only the owning
department's lead approves; analysts cannot approve or submit elsewhere; only records officers withdraw;
no guessing when no source exists; personal data is masked in stored pages and audit rows.

## Verification record

- Unit tests: 41 passed, 2 FastAPI deprecation warnings (`on_event`, same as the reference project).
- Docker Compose: API and Postgres (pgvector) healthy. `GET /health/live` returned `{"status":"ok"}`.
  `POST /v1/questions` as `u-transport-analyst` returned a Transport answer with a citation.
  `GET /v1/documents` as `u-health-analyst` returned only Health documents.
- `docker compose down` run after the checks.

## Not exercised

- AWS services: Amazon Bedrock (embeddings, `BedrockEmbedder`), Bedrock Knowledge Bases, OpenSearch
  Serverless, S3, Macie, Lake Formation and Cognito are not called by the tests or the compose stack.
  The app implements the logic locally.
- Acceptance criteria that need AWS or load: the 1-hour withdrawal SLA in a deployed index (checked locally
  only), Macie-grade sensitive-data detection (the local scanner uses four regular expressions),
  Lake Formation enforcement (department filtering is local code, not IAM), and the AWS deployment,
  dashboards and the week-2 runbook.
