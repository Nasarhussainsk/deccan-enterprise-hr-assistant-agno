# Testing

Use a disposable SQLite copy created under a temporary directory. Do not test writes against the project database or either reference project. Security tests should cover each role, employee ownership, manager scope, payroll own-only, spoofed payload fields, SQL metacharacters, and unauthorized tool invocation. RAG tests should inject a fake embedder and temporary Chroma path, then check tier filtering and metadata citations. Workflow tests should inject deterministic fake model/tool dependencies where supported.

## Initial baseline verification (historical)

- `uv lock`: resolved 130 packages and created `uv.lock`.
- `uv sync --frozen --dev`: installed 126 packages in the project `.venv`.
- Installed Agno version: `3.3.5`.
- Imports and app initialization: passed for FastAPI app, Agno Agent, Team, Workflow, ChromaDB and pypdf.
- FastAPI loopback health request: `GET /health` returned HTTP 200 and `{"status":"ok","service":"deccan-hr-agno"}`. Test process was stopped afterward.
- Controlled project orchestration run: `build_workflow` with a synthetic identity and patched deterministic OpenAIChat response returned `RunStatus.completed` and `controlled project workflow response`. No network or HR record access was used.
- `python -m pytest -q`: **16 passed, 0 failed** in 3.52 seconds. Every database-backed test first copied the project’s synthetic SQLite database into a pytest temporary directory. No test opened a reference-project database or modified persistent application data.
- `compileall` passed for source, scripts and tests.

## Scenarios covered by the 16-test baseline suite

- Real SQLite role mapping for Employee, Manager, HR Admin and Payroll Admin.
- Employee profile ownership and safe profile projection.
- Own-payslip access for each role and rejection of foreign payslips.
- Manager reporting-tree checks and direct-report result scope.
- HR Admin access to configured HR tables while retaining own-only payroll.
- Payroll Admin configured table permissions and restricted leave-balance columns.
- Identity and role spoof rejection, including API payload overrides rejected before any DB connection.
- Manager payroll preflight rejection after the one necessary server-side identity lookup and before opening the business repository.
- Employee ID manipulation and SQL injection-shaped username/ID input.
- Cross-role access and projection leakage checks.
- Read-only business connection rejects an update and the disposable row remains unchanged.
- Missing/invalid request input and invalid demo identity responses.
- Agno Team delegation through a Workflow, member tool execution, and a separately exercised unauthorized tool call that reaches real repository authorization and fails closed. Only the external model response is patched.
- Workflow failure is returned as a sanitized HTTP 502; Agno step errors are checked even when the outer workflow status says completed.

## Remaining unverified scenarios

These tests are meaningful security checks, not full security verification. Before RAG tests were added, they did not cover OIDC/JWKS validation, Chroma tier filtering, prompt injection, or citation validation. They still do not exhaust every role/table/column rule, exercise live OpenAI behavior, or validate Docker/Streamlit.

## RAG security verification (2026-12-21)

- `python -m pytest tests/test_rag_security.py -q`: **25 passed, 0 failed** (final RAG-only run).
- Full `python -m pytest -q`: **41 passed, 0 failed** in 4.76 seconds.
- Handbook parsing and ingestion used the supplied PDF read-only and a disposable SQLite copy plus temporary Chroma collections. Embedding responses were deterministic test doubles; no OpenAI network call was made. No persistent application Chroma data was opened or changed.
- Tested real role tiers from `access_rules`: Employee `ALL`; Manager `ALL`/`MGR`; HR Admin and Payroll Admin `ALL`/`MGR`/`HR`. Chroma results are revalidated against section and chapter records in the copied SQLite DB, so changing vector metadata from HR to ALL does not grant Employee access.
- Tested missing/incorrect page, page index, policy, section title, version and tier metadata; all are rejected. Tested text-level screening for the five requested instruction patterns even when the stored injection flag is false.
- Parsed all 300 actual-handbook chunks; each chunk’s section/chapter and tier mapped to the copied DB. PDF page index and printed page number were compared with the actual PDF. A disposable ingestion test indexed and validated all 300 chunks.
- Citation endpoint tests cover a valid retrieved citation and fabricated/missing citations. Only citations matching evidence collected during the current request are returned as structured `sources`; malformed or unsupported citations receive a safe fallback.
- Final `python -m compileall -q src scripts tests`: passed.

Remaining limits: injection detection is a phrase heuristic and cannot detect every adversarial or obfuscated instruction. The LLM itself was not tested against a live provider; deterministic model responses tested tool dispatch and citation handling. Tests do not exhaust every possible Chroma corruption, all policy page layouts, or every role/table combination. This is not complete RAG security verification.

## OIDC/JWKS authentication verification (2026-12-21)

- `python -m pytest tests/test_oidc_auth.py -q`: **19 passed, 0 failed**.
- Full `python -m pytest -q`: **60 passed, 0 failed** in 21.64 seconds.
- `python -m compileall -q src scripts tests`: passed.
- Tests generated local RSA keys, served JWKS from a loopback-only HTTP server, and used disposable copies of the synthetic SQLite database. They did not contact an identity provider or use production credentials.
- Verified valid authentication; signature, expiry, issuer, audience and required-claim failures; unknown and inactive subjects; conflicting token role/employee/access-tier claims; forged role/employee/user headers; request payload identity manipulation; malformed authorization; missing, malformed and tampered JWKS; unknown `kid`; and key rotation.
- Verified invalid OIDC requests return 401 before SQLite identity/business access, and the access token/subject markers are absent from HTTP errors and captured logs.

Remaining gaps: no live OIDC provider, HTTPS/TLS configuration, provider outage/retry behavior, concurrent rotation race, ES256 key path, claim clock-skew boundary, or exhaustive malformed-JWK variants were tested. Tests also do not constitute a production identity-provider or deployment review. OIDC security is not claimed as fully verified.

## Docker Compose and Streamlit integration verification (2026-12-21)

- Docker Engine `29.10.1`, Compose `v5.8.1`.
- `docker compose config --quiet`: passed.
- `docker compose -p deccan-agno-verify build --no-cache`: API and frontend images built successfully from a clean temporary project copy. Build context reported 1.13 MB; `.env`, `.venv`, Chroma storage, and trace data were excluded.
- Both temporary containers started. API health and Streamlit `/_stcore/health` returned HTTP 200; after adding a frontend healthcheck, Compose reported both services healthy.
- Host `GET /health`: HTTP 200. Host Streamlit `/`: HTTP 200 with `<title>Streamlit</title>`.
- From inside the frontend container, configured `API_URL=http://api:8000/health` returned HTTP 200.
- Image inspection found no `/app/.env`, no API key in image environment, and no API-key pattern in application source. Runtime inspection reported key configured=false, demo auth enabled=true, and OIDC configured=false; secret values were not output. Container logs were scanned without printing contents: no token/key pattern or synthetic employee marker found.
- Restart check: temporary API returned healthy after restart; copied SQLite SHA-256 stayed unchanged; a probe file under temporary `data/vectorstore` remained present. No named volumes were removed.
- `python -m pytest tests/test_compose_e2e.py -q`: **8 passed, 0 failed**. Four role workflows (Employee handbook, Manager direct reports, HR Admin profile, Payroll Admin own payslip) and one unauthorized Manager request used synthetic data and deterministic mocked LLM/embed responses. Two Streamlit AppTest cases checked the internal API URL and safe connection/HTTP failure handling.
- Final full `python -m pytest -q`: **68 passed, 0 failed** in 19.74 seconds. Final `compileall`: passed.
- Container workflows are simulated at the application/API layer; Docker containers used the blank key and did not execute LLM workflows. No live OpenAI behavior was tested.

The Docker test used a clean temporary project/data copy and isolated Compose project name. The existing application database, persistent Chroma store, handbook and other implementations were not changed.

## Live OpenAI integration verification (2026-12-21)

- Settings reported a configured key without displaying it; selected models were `gpt-4o-mini` and `text-embedding-3-small`.
- One direct live chat request passed. One direct live embedding request passed and returned a 1536-dimensional vector.
- Live handbook ingestion indexed **300 chunks** using real embeddings. Live retrieval returned **5 results**. The four role requests (Employee, Manager, HR Admin, Payroll Admin) each returned HTTP 200 from the real Agno Team/Workflow using real model calls; embedding calls during ingestion/retrieval/workflows numbered 8 in the post-fix run.
- The focused Employee handbook workflow did call handbook retrieval and get one real result, but the model response did not produce a citation accepted by the existing validator. The API returned its safe citation fallback; **0 live citations verified**. Do not count live citation generation as passed.
- Real authorization rejected Employee access to another employee's profile; Manager payroll preflight returned 403.
- Failure probes: missing key returned HTTP 503 without a provider request; a single invalid-key request (retries disabled) returned HTTP 401; a single 1 ms timeout workflow probe returned sanitized HTTP 502. No rate-limit test was induced.
- Workflow failures before explicitly passing the resolved key into Agno `OpenAIChat` returned HTTP 502. Passing `cfg.openai_api_key` into each Agno model fixed that configuration handoff. The full automated suite after the fix: **69 passed, 0 failed**; compile check passed.
- Live tests used only synthetic identities and temporary database/Chroma paths. `OpenAI`/Agno requests used zero retries. Model answers and private key values were not printed.

Remaining limitations: chat and embeddings were live, but citation generation was not accurate/validated in the focused run. The four HTTP 200 statuses do not prove all returned natural-language claims are factually correct; only the Employee handbook question exercised live retrieval and citation validation. Rate limits, provider outages, long timeouts and other model/embedding models were not exercised. This is not full live integration or production verification.

## Live citation validation follow-up (2026-12-21)

- Exact cause: the live Employee answer cited retrieved policy `DFS-LV-7.3` at page 23, version 7.0, effective 2027-01-01, but formatted the fields as bold labeled lines (`Policy ID`, `Page Number`, `Version`, `Effective Date`). It also appended a bracketed document-level citation using the actual handbook `document_id`. The validator recognized only bracketed policy-ID citations, so it rejected the otherwise valid answer as malformed / uncited evidence.
- Minimal fix: accept that labeled field structure and document-level bracket syntax only when all fields exactly match metadata from chunks retrieved in the current request. The existing policy citation checks, evidence scope and safe fallback remain in force.
- `python -m pytest tests/test_rag_security.py -q -p no:cacheprovider`: **26 passed, 0 failed** after the parser change. Coverage includes accepted labeled and document citations, rejected wrong pages, fabricated section and document IDs, valid but not-currently-retrieved policy citations, and existing API safe fallback and restricted evidence checks.
- Focused live Employee request using `gpt-4o-mini` and `text-embedding-3-small`: **1 completed, 1 verified citation accepted**. The API returned HTTP 200, one structured source for retrieved chunk `chunk-58`, policy `DFS-LV-7.3`, section `Casual Leave (CL)`, PDF/printed page 23, version 7.0, effective 2027-01-01; the safe fallback was not returned. This was a real model response and real embedding/retrieval call, not a mocked LLM result.
- Live test used one selected chunk parsed from the original handbook into a disposable Chroma collection and a disposable copy of the synthetic SQLite database. No original DB, persistent Chroma store, handbook or other project was written. API key was not printed.

- Full `python -m pytest -q -p no:cacheprovider`: **70 passed, 0 failed** in 26.59 seconds.
- `python -m compileall -q src scripts tests`: passed.

That follow-up's live verification covered one Employee handbook question only. Cross-role results are recorded in the next section; they still do not establish citation accuracy for every model response or question.

## Cross-role live citation verification (2026-12-21)

Four focused requests used real `gpt-4o-mini` chat and `text-embedding-3-small` embeddings, the supplied handbook, one disposable SQLite copy and a temporary Chroma collection seeded with four actual handbook chunks. Provider retries were disabled in the verification harness. Each accepted source was checked against the evidence captured from that request and the matching parsed chunk from the handbook.

| Role | Question topic / policy target | Retrieval scope observed | Result |
| --- | --- | --- | --- |
| Employee | Annual Casual Leave (`DFS-LV-7.3`) | Retrieved `ALL`, matching SQLite allowed tier `ALL` | HTTP 200, safe citation fallback; no citation accepted |
| Manager | Manager leave and attendance (`DFS-MGR-27.3`) | Retrieved `ALL`, `MGR`, matching allowed tiers `ALL`, `MGR` | HTTP 200, safe citation fallback; no citation accepted |
| HR Admin | HRMS Data Access Matrix (`DFS-HRF-28.9`) | Retrieved `ALL`, `MGR`, `HR`, matching allowed tiers `ALL`, `MGR`, `HR` | HTTP 200, citation verified: `DFS-HRF-28.9`, “HRMS Data Access Matrix,” page 76, version 7.0, effective 2027-01-01; source chunk `chunk-253` |
| Payroll Admin | Payroll Controls (`DFS-HRF-28.8`) | Retrieved `ALL`, `MGR`, `HR`, matching allowed tiers `ALL`, `MGR`, `HR` | HTTP 200, safe citation fallback; no citation accepted |

Live citation count: **1 verified, 3 safe fallbacks, 0 API errors**. The successful HR Admin citation matched both the evidence captured during that request and the handbook parser's metadata for the same chunk. An HR-only citation presented against the Employee request evidence was rejected, as was a fabricated policy citation. Existing automated RAG tests continue to reject incorrect pages and valid citations for chunks not retrieved in the current request.

Full automated suite after this run: `python -m pytest -q -p no:cacheprovider`: **70 passed, 0 failed** in 27.44 seconds. `python -m compileall -q src scripts tests`: passed.

The Employee, Manager, and Payroll Admin fallbacks are safe failures, not verified live citations. Their natural-language answers were not counted as policy verification. Live success was demonstrated for only the HR Admin request in this cross-role run. The four-role test used a deliberately small temporary index containing one relevant chunk per topic, so it does not measure production-index ranking or prove correctness for other handbook questions. No production database, persistent vector store, handbook, or other implementation was modified.

## Local Agno tracing verification (2026-12-21)

- Agno is pinned to **3.3.5**. `agno[os]` resolved `openinference-instrumentation-agno==1.2.9`, SQLAlchemy **2.1.10**, and OpenTelemetry API/SDK/exporter **1.45.3** (Agno's extra requires OTel `<1.46`). Existing OTel 1.46.2 components were moved down to the compatible version; no application dependency was upgraded.
- `uv lock --check`: passed.
- `python -m pytest tests/test_observability.py -q -p no:cacheprovider`: **2 passed, 0 failed**.
- Disabled-mode test launched the FastAPI lifespan with tracing off and confirmed no trace database file was created.
- Enabled-mode test launched FastAPI in an isolated child process with a disposable database under ignored `data/observability/pytest-trace-*`, initialized tracing twice, and executed an Agno Workflow containing a Team, Agent, mocked OpenAI-compatible model transport, and a handbook tool. Persisted spans included Workflow, Team, Agent, `OpenAIChat.invoke`, delegation and tool execution.
- After the child process exited, a fresh `SqliteDb` instance reopened the trace database and read the trace, verifying persistence across process restart. The trace DB was distinct from the HR database.
- Stored-span inspection verified attributes were empty, status messages were absent, `Trace.user_id` was null, and synthetic prompt/output/tool/retrieval/API-key/JWT/employee/payroll/custom-attribute markers did not occur in stored traces or spans.
- Full suite: `python -m pytest -q -p no:cacheprovider`: **72 passed, 0 failed**. `python -m compileall -q src scripts tests`: passed.

This verifies local SQLite persistence and the storage-side payload scrubber using synthetic data. It does not verify hosted exporters, filesystem encryption/retention, or coexistence with a provider installed by another library; the application deliberately fails startup in that provider-conflict case. Raw model and tool payloads are intentionally unavailable in local traces.

## Latest publication-readiness validation (2026-12-22)

- Latest completed full suite, `python -m pytest -q -p no:cacheprovider`: **73 passed, 0 failed** in 53.52 seconds.
- Focused tracing suite, `python -m pytest tests/test_observability.py -vv -p no:cacheprovider -o faulthandler_timeout=30`: **2 passed, 0 failed** in 21.95 seconds. The disabled-tracing test had stalled while creating temporary directories inside the persistent `data/observability` directory. Tracing tests now use system temporary directories; the enabled test gives the child process an isolated settings root so its trace database remains under that temporary root’s `data/` path. No timeout was increased.
- `test_streamlit_uses_compose_internal_api_url` and the API URL fallback test use a deterministic configuration helper rather than starting the Streamlit AppTest runner. The identity error-path tests also exercise a deterministic helper while retaining the same safe error messages. Their focused checks passed as part of the test suite.
- The read-only regression test now constructs the temporary SQLite URI with `Path.as_uri()`, correctly escaping `#` in the Windows sandbox path; its focused test passed.
- `docker compose config --quiet`: passed. `docker compose build --no-cache api frontend`: both images built. The build context was 442.10 KB; the Dockerfile copied `uv.lock` and ran `uv sync --frozen --no-dev`, installing 130 locked packages including Agno 3.3.5.
- `docker compose up -d`: both API and frontend started and reported healthy. API `/health` returned HTTP 200; the frontend returned HTTP 200; from the frontend container, `http://api:8000/health` returned HTTP 200.
- Standalone inspection of both images found no `.env`, `/app/data`, approved SQLite database, handbook PDF, Chroma database or trace database. Neither image’s default environment contained an OpenAI key; no key/JWT/private-key pattern was found in scanned application source. The running frontend had no `/app/data` mount. Compose passes `.env` to the API only; the frontend receives `API_URL` only.
- A single live Docker chat as `kavya.gill` returned HTTP 200 and role `EMPLOYEE`. The answer stated 8 annual Casual Leave days. Its citation was accepted and matched retrieved source `chunk-58`: `DFS-LV-7.3`, “Casual Leave (CL),” page 23, version 7.0, effective 2027-01-01. The supplied handbook confirms the entitlement and citation metadata.
- Tracing was enabled for that live request. Read-only trace counts changed from 4 traces / 42 spans to 5 traces / 52 spans. This request appended one trace; no trace database was deleted or recreated. A post-request log scan found no startup/runtime error or scanned API-key, bearer, JWT, employee ID, username, question, or policy-citation pattern; log contents were not printed.

The project owner confirms that the HR database records are fabricated project data approved for public publication and that the project-authored handbook is cleared for public publication. The root MIT license applies to project-authored code only; data and runtime storage are separately scoped in [licensing.md](licensing.md). Docker and local test evidence is not a production-readiness assessment.

## PDF library replacement verification

- Replaced PyMuPDF with `pypdf==7.4.2` (BSD-3-Clause per the upstream project) in runtime code and PDF security tests. `uv.lock` no longer contains `pymupdf`, `pymupdf-layout`, or `pymupdf4llm`; the installed project environment also has none of those packages.
- `uv sync --frozen --dev`: passed. `uv lock --check --offline`: passed.
- `pytest tests/test_rag_security.py -q`: **26 passed, 0 failed**. Complete suite: **73 passed, 0 failed**.
- Read the supplied handbook with pypdf: **88 pages**, text extracted on all 88, **300 chunks** produced, with page range 5–88 and all three database-defined tiers (`ALL`, `MGR`, `HR`). The RAG tests validated page indices, printed page references, section titles, policy IDs, citation matching, and restricted-source behavior.
- Docker image rebuild/inspection was **not verified in this phase** because the local Docker engine was unavailable. The Dockerfile uses the frozen lock, but absence from a newly rebuilt image has not been executed or inspected.
