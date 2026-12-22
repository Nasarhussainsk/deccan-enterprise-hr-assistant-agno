"""Offline application-flow checks matching the Compose UI/API integration."""
from __future__ import annotations

import shutil
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import chromadb
import pytest
from agno.models.openai import OpenAIChat
from agno.models.response import ModelResponse
from fastapi.testclient import TestClient

from hr_assistant import api, rag
from hr_assistant.config import Settings
from hr_assistant.repository import HRRepository
from hr_assistant.security import connect, identity_for_username

ROOT = Path(__file__).parents[1]
SOURCE_DB = ROOT / "data/database/deccan_hr.sqlite"
HANDBOOK = ROOT / "data/source/handbook.pdf"
PERSONAS = {"EMPLOYEE":"kavya.gill", "MANAGER":"sunitha.pillai", "HR_ADMIN":"sai.joseph", "PAYROLL_ADMIN":"mohan.iyer"}

class FakeOpenAI:
    def __init__(self, api_key): self.embeddings = SimpleNamespace(create=self.create)
    def create(self, model, input):
        return SimpleNamespace(data=[SimpleNamespace(embedding=[1.0,0.0,0.0])])

@pytest.fixture
def app_env(tmp_path, monkeypatch):
    db_path = tmp_path / "compose_e2e.sqlite"
    shutil.copy2(SOURCE_DB, db_path)
    db = connect(db_path)
    store = tmp_path / "compose_chroma"
    chunks = rag.parse_pdf(HANDBOOK, db_path)
    all_chunk = next(item for item in chunks if item["metadata"]["access_tier"] == "ALL" and item["metadata"]["policy_id"] != "unmatched")
    collection = chromadb.PersistentClient(path=str(store)).create_collection("deccan_handbook_v1", metadata={"hnsw:space":"cosine"})
    collection.add(ids=["synthetic-policy"], documents=[all_chunk["text"]], embeddings=[[1.0,0.0,0.0]], metadatas=[all_chunk["metadata"]])
    identities = {role: identity_for_username(db, username) for role, username in PERSONAS.items()}
    db.close()
    monkeypatch.setattr(api, "cfg", Settings(database_path=str(db_path), handbook_path=str(HANDBOOK), chroma_path=str(store), openai_api_key="synthetic-only", demo_auth_enabled=True, _env_file=None))
    monkeypatch.setattr(rag, "OpenAI", FakeOpenAI)
    return {"db":db_path,"store":store,"identities":identities,"chunk":all_chunk}

@pytest.mark.parametrize("role,member,tool,question,arguments", [
    ("EMPLOYEE", "hr-policy-researcher", "handbook_search", "What does the handbook say about leave?", {"query":"leave policy"}),
    ("MANAGER", "leave-operations-specialist", "team_directory", "Show my direct report directory", {}),
    ("HR_ADMIN", "employee-information-specialist", "profile", "Show employee DFS1001 profile", {"employee_id":"DFS1001"}),
    ("PAYROLL_ADMIN", "payroll-specialist", "payslips", "Show my latest payslip", {}),
])
def test_synthetic_role_workflow_e2e(app_env, role, member, tool, question, arguments, monkeypatch):
    client = TestClient(api.app)
    persona = PERSONAS[role]
    calls = {"routed":False,"tool":False}
    def deterministic_model(self, *args, **kwargs):
        available = kwargs.get("tools") or []
        names = [item.get("function",{}).get("name") for item in available if isinstance(item,dict)]
        if "delegate_task_to_member" in names and not calls["routed"]:
            calls["routed"] = True
            return ModelResponse(role="assistant",tool_calls=[{"id":"route","type":"function","function":{"name":"delegate_task_to_member","arguments":f'{{"member_id":"{member}","task":"answer the controlled synthetic request"}}'}}])
        if tool in names and not calls["tool"]:
            calls["tool"] = True
            import json
            return ModelResponse(role="assistant",tool_calls=[{"id":"tool","type":"function","function":{"name":tool,"arguments":json.dumps(arguments)}}])
        if role == "EMPLOYEE":
            meta=app_env["chunk"]["metadata"]
            answer=f"The handbook policy is available [{meta['policy_id']}, p. {meta['page_number']}, v{meta['document_version']}, effective {meta['effective_date']}]"
        else:
            answer=f"Synthetic {role} request completed from authorized tool data."
        return ModelResponse(role="assistant",content=answer)
    with patch.object(OpenAIChat,"invoke",deterministic_model):
        response=client.post("/chat",headers={"X-Demo-User":persona},json={"question":question})
    assert response.status_code == 200
    assert calls == {"routed":True,"tool":True}
    payload=response.json()
    assert payload["role"] == role
    if role == "EMPLOYEE":
        assert payload["sources"] and payload["sources"][0]["policy_id"] == app_env["chunk"]["metadata"]["policy_id"]
    else:
        assert payload["answer"].startswith(f"Synthetic {role}")

def test_unauthorized_manager_request_stops_before_model_or_business_workflow(app_env, monkeypatch):
    invoked=[]
    def forbidden_model(*args,**kwargs):
        invoked.append(True)
        raise AssertionError("LLM should not be called for manager payroll request")
    with patch.object(OpenAIChat,"invoke",forbidden_model):
        response=TestClient(api.app).post("/chat",headers={"X-Demo-User":PERSONAS["MANAGER"]},json={"question":"Show team payroll"})
    assert response.status_code == 403
    assert invoked == []

def test_resolved_openai_key_is_passed_to_each_agno_model_without_logging(app_env, monkeypatch, caplog):
    from agno.models.openai import OpenAIChat as RealOpenAIChat
    import hr_assistant.orchestration as module
    marker = "synthetic-config-marker-do-not-log"
    cfg = Settings(openai_api_key=marker, openai_chat_model="gpt-4o-mini", database_path=str(app_env["db"]), handbook_path=str(HANDBOOK), chroma_path=str(app_env["store"]), _env_file=None)
    created = []
    def configured_model(**kwargs):
        created.append(kwargs.get("api_key"))
        return RealOpenAIChat(**kwargs)
    monkeypatch.setattr(module, "OpenAIChat", configured_model)
    db = connect(app_env["db"])
    try:
        who = identity_for_username(db, PERSONAS["EMPLOYEE"])
        module.build_workflow(who, HRRepository(db), cfg)
    finally:
        db.close()
    assert created == [marker] * 5
    assert marker not in caplog.text

def test_streamlit_uses_compose_internal_api_url(monkeypatch):
    from hr_assistant.frontend_config import get_api_url
    monkeypatch.setenv("API_URL", "http://api:8000")
    assert get_api_url() == "http://api:8000"

def test_streamlit_api_url_falls_back_when_unset(monkeypatch):
    from hr_assistant.frontend_config import DEFAULT_API_URL, get_api_url
    monkeypatch.delenv("API_URL", raising=False)
    assert get_api_url() == DEFAULT_API_URL == "http://127.0.0.1:8000"

@pytest.mark.parametrize("failure", ["connection", "http"])
def test_streamlit_handles_api_failures_without_traceback(monkeypatch, failure):
    import requests
    from unittest.mock import Mock
    from hr_assistant import frontend_api
    def failed_get(*args, **kwargs):
        if failure == "connection": raise requests.ConnectionError("synthetic offline marker")
        return Mock(ok=False, status_code=503)
    monkeypatch.setattr(frontend_api.requests, "get", failed_get)
    info, error = frontend_api.load_identity("http://api:8000", PERSONAS["EMPLOYEE"])
    assert info is None
    assert error == ("API is unavailable." if failure == "connection" else "Identity could not be resolved.")
    assert "synthetic offline marker" not in error

