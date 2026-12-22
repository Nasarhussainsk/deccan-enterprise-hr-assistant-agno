"""OIDC/JWKS verification using local keys, local JWKS HTTP, and disposable SQLite."""
from __future__ import annotations

import base64
import json
import shutil
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from hr_assistant import api
from hr_assistant.config import Settings

SOURCE = Path(__file__).parents[1] / "data/database/deccan_hr.sqlite"
ISSUER = "https://local-test.invalid/issuer"
AUDIENCE = "deccan-hr-test-client"
USER = "USR1072"

def b64url_int(value: int) -> str:
    raw = value.to_bytes((value.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

def jwk_for(key, kid: str):
    numbers = key.public_key().public_numbers()
    return {"kty": "RSA", "use": "sig", "alg": "RS256", "kid": kid, "n": b64url_int(numbers.n), "e": b64url_int(numbers.e)}

class LocalJwks:
    def __init__(self, body: bytes):
        self.body = body
        owner = self
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(owner.body)
            def log_message(self, *_args):
                return
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/jwks.json"
    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

@pytest.fixture
def oidc_env(tmp_path, monkeypatch):
    db_path = tmp_path / "oidc_synthetic.sqlite"
    shutil.copy2(SOURCE, db_path)
    key_a = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key_b = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwks = LocalJwks(json.dumps({"keys": [jwk_for(key_a, "key-a")]}).encode())
    cfg = Settings(
        database_path=str(db_path), app_env="test", demo_auth_enabled=False,
        oidc_issuer=ISSUER, oidc_audience=AUDIENCE, oidc_jwks_url=jwks.url,
        _env_file=None,
    )
    monkeypatch.setattr(api, "cfg", cfg)
    try:
        yield {"path": db_path, "a": key_a, "b": key_b, "jwks": jwks, "cfg": cfg}
    finally:
        jwks.close()

def token(key, kid="key-a", **claims):
    now = int(time.time())
    payload = {"sub": USER, "iss": ISSUER, "aud": AUDIENCE, "iat": now, "exp": now + 300}
    payload.update(claims)
    return jwt.encode(payload, key, algorithm="RS256", headers={"kid": kid})

def request(tok: str, **headers):
    all_headers = {"Authorization": f"Bearer {tok}"}
    all_headers.update(headers)
    return TestClient(api.app).get("/me", headers=all_headers)

def test_valid_jwt_resolves_identity_and_role_from_sqlite(oidc_env):
    response = request(token(oidc_env["a"]))
    assert response.status_code == 200
    assert response.json() == {"username": "kavya.gill", "role": "EMPLOYEE", "employee_id": "DFS1072", "access_tier": "ALL"}

@pytest.mark.parametrize("reason", ["bad_signature", "expired", "issuer", "audience", "missing_sub", "missing_exp", "missing_iat", "unknown_kid", "malformed_token"])
def test_invalid_tokens_are_unauthorized(oidc_env, reason):
    if reason == "bad_signature": value = token(oidc_env["b"])
    elif reason == "expired": value = token(oidc_env["a"], exp=int(time.time()) - 30)
    elif reason == "issuer": value = token(oidc_env["a"], iss="https://wrong.invalid")
    elif reason == "audience": value = token(oidc_env["a"], aud="wrong-audience")
    elif reason == "missing_sub": value = token(oidc_env["a"], sub=None)
    elif reason == "missing_exp": value = token(oidc_env["a"], exp=None)
    elif reason == "missing_iat": value = token(oidc_env["a"], iat=None)
    elif reason == "unknown_kid": value = token(oidc_env["a"], kid="not-in-jwks")
    else: value = "not.a.jwt"
    response = request(value)
    assert response.status_code == 401
    assert "not.a.jwt" not in response.text

def test_unknown_and_inactive_sqlite_users_are_rejected(oidc_env):
    unknown = request(token(oidc_env["a"], sub="USR9999"))
    assert unknown.status_code == 401
    import sqlite3
    write = sqlite3.connect(oidc_env["path"])
    try:
        write.execute("UPDATE users_roles SET is_active=0 WHERE user_id=?", (USER,))
        write.commit()
    finally:
        write.close()
    inactive = request(token(oidc_env["a"]))
    assert inactive.status_code == 401

def test_token_role_and_employee_claims_cannot_override_sqlite_mapping(oidc_env):
    value = token(oidc_env["a"], role="HR_ADMIN", employee_id="DFS1001", access_tier="HR", username="sai.joseph")
    response = request(value, **{"X-Role": "HR_ADMIN", "X-Employee-Id": "DFS1001", "X-User-Id": "USR1015"})
    assert response.status_code == 200
    assert response.json()["role"] == "EMPLOYEE"
    assert response.json()["employee_id"] == "DFS1072"
    assert response.json()["username"] == "kavya.gill"

def test_spoofed_identity_payload_is_rejected_before_database_access(oidc_env, monkeypatch):
    opens = []
    real = api.database
    @contextmanager
    def counted():
        opens.append(True)
        with real() as db: yield db
    monkeypatch.setattr(api, "database", counted)
    response = TestClient(api.app).post(
        "/chat", headers={"Authorization": f"Bearer {token(oidc_env['a'])}"},
        json={"question": "show my profile", "employee_id": "DFS1001"},
    )
    assert response.status_code == 403
    assert opens == []

def test_invalid_oidc_is_rejected_before_sqlite_identity_or_business_access(oidc_env, monkeypatch):
    opens = []
    real = api.database
    @contextmanager
    def counted():
        opens.append(True)
        with real() as db: yield db
    monkeypatch.setattr(api, "database", counted)
    bad = token(oidc_env["b"])
    response = request(bad)
    assert response.status_code == 401
    assert opens == []

def test_invalid_oidc_chat_is_rejected_before_business_database_or_tools(oidc_env, monkeypatch):
    monkeypatch.setattr(api, "cfg", oidc_env["cfg"].model_copy(update={"openai_api_key": "synthetic-only"}))
    opens = []
    real = api.database
    @contextmanager
    def counted():
        opens.append(True)
        with real() as db: yield db
    monkeypatch.setattr(api, "database", counted)
    response = TestClient(api.app).post(
        "/chat", headers={"Authorization": f"Bearer {token(oidc_env['b'])}"},
        json={"question": "retrieve handbook policy"},
    )
    assert response.status_code == 401
    assert opens == []

def test_tampered_and_malformed_jwks_are_rejected_safely(oidc_env):
    oidc_env["jwks"].body = json.dumps({"keys": []}).encode()
    missing_key = request(token(oidc_env["a"]))
    assert missing_key.status_code == 401
    oidc_env["jwks"].body = b'{"keys":[{"kty":"RSA","kid":"key-a","n":"!","e":"AQAB"}]}'
    malformed_key = request(token(oidc_env["a"]))
    assert malformed_key.status_code == 401
    oidc_env["jwks"].body = b"not-json"
    malformed_document = request(token(oidc_env["a"]))
    assert malformed_document.status_code == 401
    oidc_env["jwks"].body = json.dumps({"keys": [{"kty": "RSA", "use": "sig", "alg": "RS256", "kid": "key-a", "n": "AQAB", "e": "AQAB"}]}).encode()
    tampered = request(token(oidc_env["a"]))
    assert tampered.status_code == 401

def test_jwks_rotation_accepts_new_key_and_rejects_unknown_kid(oidc_env):
    old = token(oidc_env["a"], kid="key-a")
    assert request(old).status_code == 200
    oidc_env["jwks"].body = json.dumps({"keys": [jwk_for(oidc_env["b"], "key-b")]}).encode()
    new = token(oidc_env["b"], kid="key-b")
    assert request(new).status_code == 200
    assert request(old).status_code == 401
    unknown = token(oidc_env["b"], kid="key-c")
    assert request(unknown).status_code == 401

def test_authentication_errors_do_not_log_tokens_or_jwks_secrets(oidc_env, caplog):
    secret_marker = "PRIVATE-TEST-TOKEN-MARKER"
    value = token(oidc_env["b"], sub=secret_marker)
    response = request(value)
    assert response.status_code == 401
    assert secret_marker not in caplog.text
    assert value not in caplog.text
    assert secret_marker not in response.text

def test_malformed_authorization_header_is_rejected(oidc_env):
    response = TestClient(api.app).get("/me", headers={"Authorization": "Basic nonsense"})
    assert response.status_code == 401

