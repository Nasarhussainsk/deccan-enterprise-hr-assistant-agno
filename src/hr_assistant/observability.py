"""Opt-in local Agno tracing with storage-side removal of span payloads."""
from __future__ import annotations

import os
from pathlib import Path
from threading import RLock

_lock = RLock()
_trace_db = None
_trace_db_path: Path | None = None

_MASKING = {
    "OPENINFERENCE_HIDE_INPUTS": "true",
    "OPENINFERENCE_HIDE_OUTPUTS": "true",
    "OPENINFERENCE_HIDE_RETRIEVAL_DOCUMENTS": "true",
    "OPENINFERENCE_HIDE_LLM_INVOCATION_PARAMETERS": "true",
    "OPENINFERENCE_HIDE_LLM_TOOLS": "true",
}


def _trace_path(cfg) -> Path:
    path = cfg.path(cfg.agno_trace_db_path).resolve()
    data_dir = cfg.path("data").resolve()
    if not path.is_relative_to(data_dir):
        raise ValueError("Trace database must stay under the persistent data directory")
    if path == cfg.path(cfg.database_path).resolve():
        raise ValueError("Trace database must be separate from the HR database")
    return path


def initialize_tracing(cfg) -> bool:
    """Initialize Agno tracing once per process when explicitly enabled."""
    global _trace_db, _trace_db_path
    if not cfg.agno_tracing_enabled:
        return False

    path = _trace_path(cfg)
    with _lock:
        if _trace_db is not None:
            if _trace_db_path != path:
                raise RuntimeError("Tracing is already initialized with a different database")
            return True

        # Force safe OpenInference defaults before importing/initializing its
        # instrumentor. Storage below also removes every span attribute.
        os.environ.update(_MASKING)

        from agno.db.sqlite import SqliteDb
        from agno.tracing import setup_tracing
        from agno.tracing.setup import is_agno_tracing_active

        path.parent.mkdir(parents=True, exist_ok=True)

        class PrivacySqliteDb(SqliteDb):
            """Persist span timing and names, never span payload attributes."""

            def create_spans(self, spans):
                for span in spans:
                    span.attributes = {}
                    span.status_message = None
                return super().create_spans(spans)

            def upsert_trace(self, trace):
                # Runtime identity fields are not needed for local diagnostics.
                trace.user_id = None
                return super().upsert_trace(trace)

        trace_db = PrivacySqliteDb(db_file=str(path), id="agno-local-traces")
        try:
            setup_tracing(db=trace_db, batch_processing=False)
            if not is_agno_tracing_active():
                raise RuntimeError("Another OpenTelemetry provider is already installed")
        except Exception:
            trace_db.close()
            raise

        _trace_db = trace_db
        _trace_db_path = path
        return True


def shutdown_tracing() -> None:
    """Flush completed spans when the FastAPI process stops."""
    if _trace_db is None:
        return
    from opentelemetry import trace

    provider = trace.get_tracer_provider()
    force_flush = getattr(provider, "force_flush", None)
    if force_flush is not None:
        force_flush(timeout_millis=5000)

