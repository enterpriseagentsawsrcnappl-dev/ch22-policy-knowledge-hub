# Architecture: Policy Knowledge Hub (ch22)

This diagram shows the identity-scoped routes, the one-loop policy agent, the document tools with their role checks, and the store with its pgvector-style chunk table. The embedder is a local hashed bag-of-words by default, and no AWS search, Macie or Lake Formation service is called. Department scope comes from the verified user record, and the department filter runs before ranking.

```mermaid
flowchart LR
    User["Employee (X-User-Id)"] --> API["app/main.py FastAPI routes"]
    API --> Agent["app/agent.py PolicyAgent"]
    API --> Docs["app/tools.py submit, approve, withdraw"]
    Agent --> Search["app/tools.py search_policy (department filter first)"]
    Agent --> Audit["audit records (question masked)"]
    Search --> Embed["app/llm.py Embedder (offline or Titan Bedrock)"]
    Docs --> Scan["scan_personal_data and mask_pii"]
    Docs --> Embed
    Search --> Store["app/store.py Store (MemoryStore or PostgresStore)"]
    Docs --> Store
    Audit --> Store
    MCP["app/mcp_server.py FastMCP tools"] --> Search
    MCP --> Docs
```
