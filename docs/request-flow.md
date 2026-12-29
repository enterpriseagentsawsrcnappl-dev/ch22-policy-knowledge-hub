# Request Flow: One Policy Question (ch22)

This sequence follows `POST /v1/questions` from the verified identity through the department-scoped search, the audit row and the cited answer. The department is read from the user record, never from the question, and the question is masked before it is audited. A question with no source in the user's department returns a no-source answer rather than a guess.

```mermaid
sequenceDiagram
    participant Client as Employee client
    participant API as app/main.py
    participant Agent as PolicyAgent
    participant Tools as app/tools.py
    participant Embed as Embedder
    participant Store as Store
    Client->>API: POST /v1/questions with X-User-Id
    API->>Store: load user (verified identity)
    API->>Agent: answer(user_id, question)
    Agent->>Tools: search_policy (user department only)
    Tools->>Embed: embed(question)
    Tools->>Store: search_chunks for the department
    Store-->>Tools: candidate chunks
    Tools->>Store: check document is indexed and same department
    Tools-->>Agent: hits above min_score
    Agent->>Store: audit row (masked question, decision)
    alt hits found
        Agent-->>API: Answer with citations
    else no hits
        Agent-->>API: no source in your department
    end
    API-->>Client: 200 AnswerOut
```
