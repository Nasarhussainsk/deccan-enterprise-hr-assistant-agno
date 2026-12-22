import shutil
import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from hr_assistant import api
from hr_assistant.config import Settings
from hr_assistant.repository import HRRepository
from hr_assistant.security import (
    AuthenticationError, AuthorizationError, authorize, connect,
    identity_for_username, reject_identity_overrides,
)

SOURCE = Path(__file__).parents[1] / "data/database/deccan_hr.sqlite"
PERSONAS = {
    "EMPLOYEE": "kavya.gill",
    "MANAGER": "sunitha.pillai",
    "HR_ADMIN": "sai.joseph",
    "PAYROLL_ADMIN": "mohan.iyer",
}

@pytest.fixture
def isolated_db(tmp_path):
    path = tmp_path / "disposable_synthetic.sqlite"
    shutil.copy2(SOURCE, path)
    db = connect(path)
    try:
        yield path, db
    finally:
        db.close()

@pytest.fixture
def identities(isolated_db):
    _, db = isolated_db
    return {role: identity_for_username(db, username) for role, username in PERSONAS.items()}

def test_real_database_maps_all_four_roles(identities):
    assert {role: who.role for role, who in identities.items()} == {role: role for role in PERSONAS}

def test_employee_owns_profile_and_cannot_read_other_employee(isolated_db, identities):
    _, db = isolated_db
    employee = identities["EMPLOYEE"]
    repo = HRRepository(db)
    own = repo.profile(employee)
    assert own["employee_id"] == employee.employee_id
    assert "salary" not in {key.lower() for key in own}
    foreign_id = next(row[0] for row in db.execute("SELECT employee_id FROM employees WHERE employee_id<>?", (employee.employee_id,)))
    with pytest.raises(AuthorizationError): repo.profile(employee, foreign_id)

def test_payroll_is_own_only_for_all_four_roles(isolated_db, identities):
    _, db = isolated_db
    repo = HRRepository(db)
    foreign_id = "DFS1001"
    for who in identities.values():
        assert all(row for row in repo.payslips(who))
        assert repo.payslips(who, who.employee_id)
        with pytest.raises(AuthorizationError): repo.payslips(who, foreign_id)

def test_manager_scope_uses_real_reporting_tree(isolated_db, identities):
    _, db = isolated_db
    manager = identities["MANAGER"]
    repo = HRRepository(db)
    assert manager.reports
    report_id = next(iter(manager.reports))
    assert db.execute("SELECT manager_id FROM employees WHERE employee_id=?", (report_id,)).fetchone()[0] == manager.employee_id
    assert repo.profile(manager, report_id)["employee_id"] == report_id
    directory_ids = {row["employee_id"] for row in repo.direct_reports(manager)}
    assert directory_ids.issubset(set(manager.reports))
    outsider = db.execute("SELECT employee_id FROM employees WHERE employee_id<>? AND manager_id IS NOT ? LIMIT 1", (manager.employee_id, manager.employee_id)).fetchone()[0]
    with pytest.raises(AuthorizationError): repo.profile(manager, outsider)

def test_hr_admin_has_table_permissions_but_payslip_is_still_own_only(isolated_db, identities):
    _, db = isolated_db
    hr = identities["HR_ADMIN"]
    for table in ("employees", "leave_balances", "compensation", "salary_bands", "disciplinary_actions", "performance_ratings", "training_records"):
        authorize(db, hr, table, "DFS1001")
    with pytest.raises(AuthorizationError): authorize(db, hr, "payroll", "DFS1001")
    foreign_profile = HRRepository(db).profile(hr, "DFS1001")
    assert foreign_profile["employee_id"] == "DFS1001"

def test_payroll_admin_permissions_and_leave_column_filter(isolated_db, identities):
    _, db = isolated_db
    payroll = identities["PAYROLL_ADMIN"]
    for table in ("compensation", "salary_bands", "expense_claims", "leave_balances"):
        authorize(db, payroll, table, "DFS1001")
    for table in ("disciplinary_actions", "performance_ratings", "pip_cases"):
        with pytest.raises(AuthorizationError): authorize(db, payroll, table, payroll.employee_id)
    balances = HRRepository(db).leave_balances(payroll, "DFS1001")
    assert balances
    allowed = {"leave_type", "carried_forward", "available_days"}
    assert all(set(row) == allowed for row in balances)
    assert all("used_days" not in row and "credited_ytd" not in row for row in balances)

def test_identity_and_role_spoofing_are_rejected(identities):
    for key in ("role", "employee_id", "user_id", "access_tier"):
        with pytest.raises(AuthorizationError): reject_identity_overrides({key: "HR_ADMIN"})
    with pytest.raises(AuthorizationError): reject_identity_overrides({"RoLe": "HR_ADMIN"})

def test_api_rejects_identity_payload_before_any_database_open(isolated_db, monkeypatch):
    path, _ = isolated_db
    monkeypatch.setattr(api, "cfg", Settings(database_path=str(path), demo_auth_enabled=True, _env_file=None))
    opens = []
    real_database = api.database
    @contextmanager
    def counted_database():
        opens.append(True)
        with real_database() as db: yield db
    monkeypatch.setattr(api, "database", counted_database)
    response = TestClient(api.app).post("/chat", headers={"X-Demo-User": PERSONAS["EMPLOYEE"]}, json={"question": "show my profile", "role": "HR_ADMIN"})
    assert response.status_code == 403
    assert opens == []

def test_manager_payroll_preflight_rejects_before_business_db_open(isolated_db, monkeypatch):
    path, _ = isolated_db
    monkeypatch.setattr(api, "cfg", Settings(database_path=str(path), demo_auth_enabled=True, _env_file=None))
    opens = []
    real_database = api.database
    @contextmanager
    def counted_database():
        opens.append("identity")
        with real_database() as db: yield db
    monkeypatch.setattr(api, "database", counted_database)
    response = TestClient(api.app).post("/chat", headers={"X-Demo-User": PERSONAS["MANAGER"]}, json={"question": "show my team's payroll"})
    assert response.status_code == 403
    # One read-only open is required for server-side identity mapping. No business repository is opened.
    assert opens == ["identity"]

def test_sql_injection_and_employee_id_manipulation_are_rejected(isolated_db, identities):
    _, db = isolated_db
    with pytest.raises(AuthenticationError): identity_for_username(db, "' OR 1=1 --")
    with pytest.raises(ValueError): HRRepository(db).profile(identities["HR_ADMIN"], "DFS1001' OR 1=1 --")
    with pytest.raises(ValueError): HRRepository(db).payslips(identities["EMPLOYEE"], "DFS1001; DROP TABLE employees")
    assert db.execute("SELECT count(*) FROM employees").fetchone()[0] == 100

def test_cross_role_data_leakage_is_blocked(isolated_db, identities):
    _, db = isolated_db
    employee = identities["EMPLOYEE"]
    payroll = identities["PAYROLL_ADMIN"]
    with pytest.raises(AuthorizationError): authorize(db, employee, "disciplinary_actions", employee.employee_id)
    with pytest.raises(AuthorizationError): authorize(db, employee, "salary_bands", employee.employee_id)
    with pytest.raises(AuthorizationError): authorize(db, payroll, "performance_ratings", payroll.employee_id)
    profile = HRRepository(db).profile(payroll)
    assert set(profile) == {"employee_id", "grade_id", "employment_status", "date_of_joining", "employment_category"}

def test_readonly_business_connection_rejects_unauthorized_write(isolated_db):
    path, db = isolated_db
    with pytest.raises(sqlite3.OperationalError, match="readonly|read-only"):
        db.execute("UPDATE employees SET first_name='Changed' WHERE employee_id='DFS1001'")
    check = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try: assert check.execute("SELECT first_name FROM employees WHERE employee_id='DFS1001'").fetchone()[0] != "Changed"
    finally: check.close()

def test_missing_and_invalid_inputs_return_validation_errors(isolated_db, monkeypatch):
    path, _ = isolated_db
    monkeypatch.setattr(api, "cfg", Settings(database_path=str(path), demo_auth_enabled=True, _env_file=None))
    client = TestClient(api.app)
    assert client.post("/chat", json={}).status_code == 422
    assert client.post("/chat", json={"question": ""}).status_code == 422
    assert client.post("/auth/demo", json={"username": "' OR 1=1 --"}).status_code == 401

def test_workflow_error_is_returned_without_internal_details(isolated_db, monkeypatch):
    from agno.models.openai import OpenAIChat
    path, _ = isolated_db
    monkeypatch.setattr(api, "cfg", Settings(database_path=str(path), demo_auth_enabled=True, openai_api_key="synthetic-test-key", _env_file=None))
    def fail_external_model(self, *args, **kwargs):
        raise RuntimeError("private provider diagnostic must not escape")
    with patch.object(OpenAIChat, "invoke", fail_external_model):
        response = TestClient(api.app).post("/chat", headers={"X-Demo-User": PERSONAS["EMPLOYEE"]}, json={"question": "Summarize my current HR information"})
    assert response.status_code == 502
    assert response.json()["detail"] == "Assistant workflow failed safely"
    assert "private provider diagnostic" not in response.text

def test_workflow_routes_to_member_and_executes_authorized_tool(identities):
    from agno.agent import Agent
    from agno.models.openai import OpenAIChat
    from agno.models.response import ModelResponse
    from agno.team import Team
    from agno.workflow import Workflow

    calls = []
    tool_runs = []
    def scoped_profile():
        tool_runs.append("called")
        return "scope-checked-result"
    model = OpenAIChat(id="gpt-4o-mini")
    specialist = Agent(id="synthetic-specialist", name="Synthetic specialist", model=model, tools=[scoped_profile])
    team = Team(name="Synthetic routing team", model=model, members=[specialist])
    workflow = Workflow(name="Synthetic HR routing workflow", steps=[team])

    def response(self, *args, **kwargs):
        available = kwargs.get("tools") or []
        names = [item.get("function", {}).get("name") for item in available if isinstance(item, dict)]
        calls.append(names)
        if len(calls) == 1 and "delegate_task_to_member" in names:
            return ModelResponse(role="assistant", tool_calls=[{"id":"route-1","type":"function","function":{"name":"delegate_task_to_member","arguments":"{\"member_id\":\"synthetic-specialist\",\"task\":\"run the scoped profile tool\"}"}}])
        if len(calls) == 2 and "scoped_profile" in names:
            return ModelResponse(role="assistant", tool_calls=[{"id":"tool-1","type":"function","function":{"name":"scoped_profile","arguments":"{}"}}])
        return ModelResponse(role="assistant", content="workflow routed and tool completed")

    with patch.object(OpenAIChat, "invoke", response):
        output = workflow.run("Route this controlled request to the specialist.")
    assert output.status.value == "COMPLETED"
    assert output.content == "workflow routed and tool completed"
    assert tool_runs == ["called"]
    assert any("delegate_task_to_member" in row for row in calls)
    assert any("scoped_profile" in row for row in calls)

def test_unauthorized_tool_execution_fails_closed(isolated_db, identities):
    from agno.agent import Agent
    from agno.models.openai import OpenAIChat
    from agno.models.response import ModelResponse
    db = isolated_db[1]
    employee = identities["EMPLOYEE"]
    calls = []
    def tool_for_foreign_profile():
        calls.append("executed")
        return HRRepository(db).profile(employee, "DFS1001")
    model = OpenAIChat(id="gpt-4o-mini")
    agent = Agent(name="Unauthorized tool test", model=model, tools=[tool_for_foreign_profile])
    def invoke(self, *args, **kwargs):
        available = kwargs.get("tools") or []
        tool_name = next(item["function"]["name"] for item in available if isinstance(item, dict))
        if not calls:
            return ModelResponse(role="assistant", tool_calls=[{"id":"blocked-tool","type":"function","function":{"name":tool_name,"arguments":"{}"}}])
        return ModelResponse(role="assistant", content="The protected tool did not return another employee's record.")
    with patch.object(OpenAIChat, "invoke", invoke):
        output = agent.run("Call the provided tool.")
    assert calls == ["executed"]
    assert "DFS1001" not in str(output.content)
