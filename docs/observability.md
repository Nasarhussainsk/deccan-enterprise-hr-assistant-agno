# Local observability and tracing

## Activation and storage

Tracing is disabled by default. To enable it locally, set `AGNO_TRACING_ENABLED=true` in `.env` and start the API. Startup initializes Agno tracing once for that API process, before a request can create its Workflow, Team, and Agents. Repeated lifespan startup in the same process reuses the existing instrumentation. The application refuses to continue if another OpenTelemetry provider was installed first, because Agno's setup would otherwise silently skip its database exporter.

Traces are stored in `data/observability/agno_traces.sqlite` by default. `AGNO_TRACE_DB_PATH` can select another SQLite filename, but it must remain under the persistent `data/` directory and must not equal `DATABASE_PATH`. Docker Compose already mounts `./data:/app/data`, so this path persists with the application data volume. The trace store is separate from `data/database/deccan_hr.sqlite`; it contains no HR table and is never used for business queries. Setting `AGNO_TRACING_ENABLED=false` (the default) creates no trace database or trace tables. No hosted destination is configured.

The installed Agno version is pinned to 3.3.5. Its `agno[os]` extra supplies the optional SQLAlchemy and OpenInference instrumentation dependencies required by `agno.tracing.setup_tracing`. The lock resolves OpenTelemetry 1.45.3, matching Agno 3.3.5's `<1.46` requirement.

Verification evidence: the full automated suite passed with 73 tests. A live Employee chat through Docker increased the existing trace database from 4 traces / 42 spans to 5 traces / 52 spans. The API’s local SQLite trace persistence was read-only checked before and after the request; the application appended the request trace without deleting or recreating the trace database.

## Privacy boundary

The application forces these OpenInference settings on before instrumentation starts:

- `OPENINFERENCE_HIDE_INPUTS=true`
- `OPENINFERENCE_HIDE_OUTPUTS=true`
- `OPENINFERENCE_HIDE_RETRIEVAL_DOCUMENTS=true`
- `OPENINFERENCE_HIDE_LLM_INVOCATION_PARAMETERS=true`
- `OPENINFERENCE_HIDE_LLM_TOOLS=true`

Those instrumentor settings are a first layer only. The SQLite trace database adapter removes **all span attributes** and all span status text before persistence, and clears `Trace.user_id`. Stored records retain operation names, parent/trace IDs, status codes, durations, and timestamps so the span tree can show Workflow, Team, Agent, model-call and tool timing without storing prompts, model outputs, tool arguments/results, retrieved documents, custom attributes, or exception text. The application does not add JWTs or API keys to trace metadata. Do not add sensitive values to component names or trace IDs.

The attributes are also absent from the persisted trace DB in synthetic end-to-end tests. This protection applies to Agno's local SQLite exporter. If a future change adds a hosted exporter or other span processor, keep the storage-side policy and inspect that destination's emitted spans separately; the local DB scrubber cannot guarantee redaction at an unrelated exporter. Filesystem access controls, backup retention, and disk encryption remain the operator's responsibility. Tracing redaction does not change what the application sends to the model provider.

## Limits

Payload details are intentionally unavailable for debugging, including sensitive tool results. Use operation names, status, and duration to investigate latency and failures. This local SQLite trace file does not include a trace UI or hosted trace search. The database is append-oriented; set an operational retention/backup policy for the persistent data directory. Tracing is diagnostic, not an audit log or authorization record.
