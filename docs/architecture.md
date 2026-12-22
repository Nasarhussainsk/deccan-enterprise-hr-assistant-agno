# Architecture

```mermaid
flowchart LR
  UI[Streamlit] -->|demo header or bearer token| API[FastAPI]
  API --> Auth[server identity mapping]
  Auth --> ACL[SQLite access_rules + ownership checks]
  API --> Pre[deterministic preflight]
  Pre --> WF[Agno Workflow]
  WF --> Team[Agno Team coordinator]
  Team --> P[Policy agent]
  Team --> E[Employee agent]
  Team --> L[Leave agent]
  Team --> Y[Payroll agent]
  P --> RAG[Chroma tier-filtered retrieval]
  E --> DB[read-only SQLite repository]
  L --> DB
  Y --> DB
  API --> AUD[redacted operational audit rows]
  PDF[handbook PDF] --> ING[page-aware ingestion] --> RAG
  Team -. optional tracing .-> TRACE[Agno trace provider]
```

## Request flow

1. Resolve a demo identity against active `users_roles` data, or validate a configured OIDC JWT and map its subject to the same server-side record.
2. Reject identity fields supplied by the request. Apply role-specific preflight restrictions.
3. Create request-bound tool functions. Every SQL tool calls the repository authorization method; every handbook search obtains allowed tiers from `access_rules` and role qualification.
4. Run the Agno Team as the single step in an Agno Workflow. Specialists receive only their explicit tools.
5. Write an audit outcome without question or result contents.

Agno supports agents, teams and workflows as distinct primitives; this implementation uses a Team for specialist routing and a Workflow for the request execution envelope. The agent itself cannot choose a role or expand repository permissions.
