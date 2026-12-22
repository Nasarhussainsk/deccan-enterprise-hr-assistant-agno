# API reference

- `GET /health` returns service status.
- `POST /auth/demo` resolves a local demo username (development only).
- `GET /me` returns the authenticated user summary.
- `POST /chat` accepts `{ "question": "..." }`. Demo mode uses `X-Demo-User`; configured OIDC uses `Authorization: Bearer <token>`.

FastAPI serves the interactive OpenAPI schema at `/docs`. Authentication and identity are resolved server-side; identity fields in the chat payload are rejected. Errors use FastAPI status and detail responses.

`/chat` returns `answer`, `role`, and `sources`. Sources contain only citation records accepted against handbook chunks retrieved during that request. Unsupported or missing citations receive the safe fallback and do not become sources. The Streamlit frontend currently displays the answer and does not render the structured sources list.
