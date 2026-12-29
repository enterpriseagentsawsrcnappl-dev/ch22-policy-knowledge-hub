# Agentic Flow: Question Loop and Document Lifecycle (ch22)

This state diagram covers the agent's one-loop answer path from `PolicyAgent.answer`, together with the document lifecycle that decides what the search can see. A question is answered only from indexed documents in the asker's department, and every question ends in an audit row. A document is indexed only after a department lead approves it, and withdrawal removes its chunks at once.

```mermaid
stateDiagram-v2
    [*] --> ResolveUser
    ResolveUser --> Denied: unknown user
    ResolveUser --> Search: department from identity
    Search --> Answered: hits above min_score
    Search --> NoSource: no hits in department
    Answered --> Audited
    NoSource --> Audited
    Audited --> [*]
    Denied --> [*]

    [*] --> Scan: document submitted
    Scan --> Flagged: personal data found, never indexed
    Scan --> PendingApproval: clean
    PendingApproval --> Indexed: department lead approves
    Indexed --> Withdrawn: records officer withdraws, chunks deleted
    Flagged --> [*]
    Withdrawn --> [*]
```
