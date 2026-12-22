from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from textwrap import dedent

from fastapi.testclient import TestClient

from hr_assistant import api
from hr_assistant.config import Settings
from hr_assistant.observability import initialize_tracing

ROOT = Path(__file__).parents[1]


def disposable_trace_dir() -> tempfile.TemporaryDirectory:
    return tempfile.TemporaryDirectory(prefix="pytest-trace-")


def test_tracing_disabled_does_not_create_trace_database(monkeypatch):
    with disposable_trace_dir() as temporary:
        trace_path = Path(temporary) / "disabled.sqlite"
        cfg = Settings(
            agno_tracing_enabled=False,
            agno_trace_db_path=str(trace_path),
            _env_file=None,
        )
        monkeypatch.setattr(api, "cfg", cfg)
        with TestClient(api.app) as client:
            assert client.get("/health").status_code == 200
        assert initialize_tracing(cfg) is False
        assert not trace_path.exists()


def test_enabled_tracing_spans_are_persisted_and_payloads_never_reach_sqlite():
    with disposable_trace_dir() as temporary:
        trace_path = Path(temporary) / "data" / "observability" / "traces.sqlite"
        code = dedent(
            r'''
            import json, sys, time
            from pathlib import Path
            import httpx
            from openai import OpenAI
            from fastapi.testclient import TestClient
            from agno.agent import Agent
            from agno.models.openai import OpenAIChat
            from agno.team import Team
            from agno.workflow import Workflow
            from hr_assistant import api
            from hr_assistant.config import Settings
            from hr_assistant.observability import initialize_tracing

            test_root = Path(sys.argv[1])
            class IsolatedSettings(Settings):
                def path(self, value):
                    path = Path(value)
                    return path if path.is_absolute() else test_root / path

            cfg = IsolatedSettings(agno_tracing_enabled=True, agno_trace_db_path='data/observability/traces.sqlite', _env_file=None)
            api.cfg = cfg
            with TestClient(api.app) as client:
                assert client.get('/health').status_code == 200
                assert initialize_tracing(cfg) is True
                assert initialize_tracing(cfg) is True

                calls = {'route': False, 'tool': False}
                def response(req):
                    body = json.loads(req.content)
                    names = [x.get('function', {}).get('name') for x in body.get('tools', [])]
                    if 'delegate_task_to_member' in names and not calls['route']:
                        calls['route'] = True
                        message = {'role': 'assistant', 'content': None, 'tool_calls': [
                            {'id': 'route', 'type': 'function', 'function': {
                                'name': 'delegate_task_to_member',
                                'arguments': '{"member_id":"synthetic-specialist","task":"jwt-marker-eyJhbGciOi employee-marker-DFS9999 payroll-marker-USD999"}'
                            }}
                        ]}
                        finish = 'tool_calls'
                    elif 'handbook_search' in names and not calls['tool']:
                        calls['tool'] = True
                        message = {'role': 'assistant', 'content': None, 'tool_calls': [
                            {'id': 'lookup', 'type': 'function', 'function': {
                                'name': 'handbook_search',
                                'arguments': '{"query":"synthetic-tool-argument-marker employee-marker-DFS9999"}'
                            }}
                        ]}
                        finish = 'tool_calls'
                    else:
                        message = {'role': 'assistant', 'content': 'synthetic-output-marker payroll-marker-USD999', 'tool_calls': []}
                        finish = 'stop'
                    return httpx.Response(200, json={
                        'id': 'chatcmpl-synthetic', 'object': 'chat.completion', 'created': int(time.time()),
                        'model': 'gpt-4o-mini', 'choices': [{'index': 0, 'message': message, 'finish_reason': finish}],
                        'usage': {'prompt_tokens': 5, 'completion_tokens': 5, 'total_tokens': 10}
                    })

                http = httpx.Client(transport=httpx.MockTransport(response))
                sdk = OpenAI(api_key='synthetic-api-key-marker', http_client=http, max_retries=0)
                def model():
                    return OpenAIChat(id='gpt-4o-mini', client=sdk, api_key='synthetic-api-key-marker')
                def handbook_search(query: str):
                    from opentelemetry import trace
                    trace.get_current_span().set_attribute('custom.employee_record', 'employee-marker-DFS9999')
                    return {'document': 'synthetic-retrieval-marker payroll-marker-USD999', 'query': query}

                member = Agent(name='Synthetic Specialist', id='synthetic-specialist', model=model(), tools=[handbook_search])
                team = Team(name='Synthetic Team', id='synthetic-team', model=model(), members=[member])
                workflow = Workflow(name='Synthetic Workflow', id='synthetic-workflow', steps=[team])
                result = workflow.run('synthetic-input-marker jwt-marker-eyJhbGciOi employee-marker-DFS9999 payroll-marker-USD999')
                assert getattr(result.status, 'value', result.status) == 'COMPLETED'
                assert calls == {'route': True, 'tool': True}
                http.close()
            '''
        )
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT / "src")
        completed = subprocess.run(
            [sys.executable, "-c", code, str(temporary)],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=90,
        )
        assert completed.returncode == 0, completed.stderr
        assert trace_path.exists()

        # Opening through a fresh DB object after the child process exited verifies
        # that completed traces survive an application-process restart.
        from agno.db.sqlite import SqliteDb

        db = SqliteDb(db_file=str(trace_path))
        try:
            traces, total = db.get_traces(limit=20)
            assert total >= 1
            spans = [span for trace in traces for span in db.get_spans(trace_id=trace.trace_id)]
            names = {span.name for span in spans}
            assert "Synthetic_Workflow.run" in names
            assert "Synthetic_Team.run" in names
            assert "Synthetic_Specialist.run" in names
            assert "OpenAIChat.invoke" in names
            assert "handbook_search" in names

            markers = (
                "synthetic-input-marker", "synthetic-output-marker", "synthetic-tool-argument-marker",
                "synthetic-retrieval-marker", "synthetic-api-key-marker", "jwt-marker",
                "employee-marker", "payroll-marker", "custom.employee_record",
            )
            stored = repr(traces) + repr(spans)
            assert all(marker not in stored for marker in markers)
            assert all(span.attributes == {} for span in spans)
            assert all(span.status_message is None for span in spans)
            assert all(trace.user_id is None for trace in traces)
        finally:
            db.close()
