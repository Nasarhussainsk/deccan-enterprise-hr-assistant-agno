# Security design and limits

## Enforced controls

- Identity and role come from active SQLite `users_roles` joined to `roles`; request identity overrides are rejected.
- When OIDC is configured, bearer JWT signature, issuer, audience, `sub`, `exp`, and `iat` are checked against the configured JWKS before SQLite mapping. Only `sub` selects the active user; role, username, employee ID and access tier claims/headers do not override database values. Invalid token/JWKS details are reduced to a generic 401 without logging credentials.
- Business connections open SQLite with `mode=ro`. SQL is fixed and parameterized. The only interpolated SQL fragment is placeholder count from already-authorized manager report IDs.
- Table scope comes from `access_rules`; manager targets are confirmed against `employees.manager_id`; payroll is explicitly own-only for every role.
- Handbook retrieval verifies request identity against active SQLite mapping, derives the role's handbook tiers from `access_rules`, filters Chroma, and rechecks section/chapter/page/tier/version metadata against SQLite. Known prompt-injection patterns are filtered both from ingestion metadata and retrieved text.
- Agent tools close over a server-created Identity. No tool accepts a role or user ID parameter.
- Audit entries exclude the question and returned records.
- Docker build context excludes `.env`, virtual environments, persistent Chroma data and traces. Compose passes runtime configuration to the API from `.env`; the frontend receives the internal API URL. Local container logs were scanned during integration checks without outputting their contents.

## Important limits

Demo login is username-only and is unsafe outside local synthetic demonstrations. OIDC tests use local generated RSA keys and a local JWKS server; no real provider or production deployment was assessed. Request preflight is currently phrase based and does not provide robust intent classification. No sensitive data should be used. The application does not implement leave approvals, payroll writes, or other transactions.

Agno instructions are not an authorization boundary. Python tools and SQL authorization are. Retrieved handbook text is passed as explicitly untrusted evidence. RAG prompt injection screening is a phrase heuristic, not a complete detector. Citation checks verify metadata correspondence but cannot prove semantic entailment. See [testing.md](testing.md) for tested cases and remaining gaps.
