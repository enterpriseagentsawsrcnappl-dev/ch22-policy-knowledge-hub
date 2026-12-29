# MCP and Tool Invocations (ch22)

This sequence shows how the agent reaches search and how an MCP client reaches the same tools through the FastMCP server. Each MCP call resolves the user from its user_id argument, and the same role and department checks run inside the tool functions. Withdrawal through MCP is subject to the records-officer role check, the same as the REST route.

```mermaid
sequenceDiagram
    participant Agent as PolicyAgent
    participant Tools as app/tools.py
    participant MCPClient as MCP client (stdio)
    participant MCP as app/mcp_server.py
    participant Store as Store
    Agent->>Tools: search_policy (department from user record)
    Tools->>Store: search_chunks, then document checks
    MCPClient->>MCP: policy.search (user_id, query)
    MCP->>Tools: search_policy for that user
    MCPClient->>MCP: document.list (user_id)
    MCP->>Tools: list_documents (role and department checked)
    MCPClient->>MCP: document.withdraw (user_id, doc_id)
    MCP->>Tools: withdraw_document (records officer only)
    Tools->>Store: delete chunks, set status withdrawn
```
