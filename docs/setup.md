# Setup guide

## Local installation

1. Install Python 3.11 or 3.12 and `uv`.
2. Use the project-created, owner-approved database at `data/database/deccan_hr.sqlite`, handbook at `data/source/handbook.pdf`, and schema at `data/source/schema.sql`.
3. Copy `.env.example` to `.env` locally. Configure `OPENAI_API_KEY` for chat and handbook embeddings. Never commit `.env`; it is for local credentials only. `.env.example` contains variable names and placeholders, not credentials.
4. Install the pinned environment with `uv sync --frozen --dev`; this uses the checked-in `uv.lock` without resolving new versions.
5. Run the API: `uv run uvicorn hr_assistant.api:app --app-dir src --host 127.0.0.1 --port 8000`.
6. Run the UI in another terminal: `uv run streamlit run src/hr_assistant/frontend.py --server.address 127.0.0.1`.

Health and demo identity routes can operate without an OpenAI key; chat and ingestion require the configured provider. Demo authentication is username-only and must stay on trusted local systems. OIDC/JWKS has automated tests using local keys, but no real provider configuration has been verified. To run local containers, use `docker compose up --build`; only the API receives the persistent `./data:/app/data` mount. The frontend reaches the API over the Compose network and has no data mount. Docker build context excludes all `data/`; Compose provides application data through the API bind mount.

## Handbook ingestion warning

Review [RAG documentation](rag.md) before ingestion. `uv run python scripts/ingest_handbook.py` deletes and recreates the configured `deccan_handbook_v1` collection in place. It can replace existing indexed data and may leave the collection incomplete if interrupted. Confirm the configured Chroma path and that replacing this collection is intended before running it.

For verified setup and test evidence, see [testing.md](testing.md). Docker and test results are local validation, not a production deployment review.
