# Deccan Enterprise HR Assistant — Agno Edition

Independent implementation using Python, Agno, FastAPI, Streamlit, SQLite and ChromaDB. It is a local development demonstration, not a production HR system. See [security](docs/security.md), [known gaps](docs/known_gaps.md), and [test evidence](docs/testing.md).

## Setup

1. Install Python 3.11 or 3.12 and `uv`.
2. Use the project-created, owner-approved database and handbook at `data/database/deccan_hr.sqlite` and `data/source/handbook.pdf`. The schema is at `data/source/schema.sql`.
3. Copy `.env.example` to `.env` locally and set `OPENAI_API_KEY` for chat and embedding calls. Never commit `.env`; only `.env.example` belongs in the repository.
4. Install the locked dependencies with `uv sync --frozen --dev`.
5. Start the API with `uv run uvicorn hr_assistant.api:app --app-dir src --host 127.0.0.1 --port 8000`.
6. In another terminal start Streamlit with `uv run streamlit run src/hr_assistant/frontend.py --server.address 127.0.0.1`.
7. For handbook answers, run `uv run python scripts/ingest_handbook.py` after reviewing the ingestion warning in [RAG documentation](docs/rag.md). Ingestion deletes and recreates `deccan_handbook_v1` in place.

The demo auth header accepts a known username (for example, `kavya.gill`) without a password and is for trusted local demonstration only. API docs are at `/docs`. Compose keeps persistent data mounted on the API; the frontend has no data mount. Docker images are built without project `data/` contents.

## Architecture

See [architecture.md](docs/architecture.md). FastAPI resolves identity from SQLite, then invokes an Agno workflow containing a coordinator Team and specialist agents. Repository methods independently enforce SQL scope. Handbook retrieval applies access tier filters in Chroma. Model output does not supply SQL or user identity.

## Data and policies

The owner confirms that the employee/HR database records are fabricated project data approved for public publication, and that the project-authored handbook is cleared for public publication. Employee, manager, HR Admin and Payroll Admin permissions are table-specific; payroll remains own-only. No leave write or approval operation is implemented. See [database.md](docs/database.md).

## Verified status

- Latest completed full automated suite: **73 passed, 0 failed**.
- Docker Compose rebuild and runtime checks passed: both containers healthy, API and frontend returned HTTP 200, and the frontend reached the API through the internal Compose URL.
- One live Docker Employee handbook chat returned HTTP 200 and a verified citation: `DFS-LV-7.3`, page 23, version 7.0, effective 2027-01-01. The handbook states 8 annual Casual Leave days.
- Local Agno tracing persistence was verified. Tracing is opt-in and uses a dedicated trace database.

Original project-authored code is licensed under MIT. Third-party license texts and bundled notices are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md); separate asset scope and build-time dependencies are described in [licensing documentation](docs/licensing.md). See [testing.md](docs/testing.md) for verification scope and remaining limitations. These checks do not establish production readiness.

## Observability

Agno tracing is disabled by default. When explicitly enabled, local tracing uses a dedicated SQLite file below `data/observability/`. See [observability.md](docs/observability.md).
