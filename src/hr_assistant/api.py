from contextlib import asynccontextmanager, contextmanager
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from .config import settings
from .security import connect, identity_for_username, AuthenticationError, AuthorizationError, reject_identity_overrides
from .repository import HRRepository
from .orchestration import build_workflow
from .rag import CitationValidationError, validate_answer_citations
from .observability import initialize_tracing, shutdown_tracing

cfg=settings()

@asynccontextmanager
async def lifespan(_app):
    initialize_tracing(cfg)
    try:
        yield
    finally:
        shutdown_tracing()

app=FastAPI(title="Deccan Enterprise HR Assistant — Agno",version="0.1.0",lifespan=lifespan)

@contextmanager
def database():
    db=connect(cfg.path(cfg.database_path),readonly=True)
    try: yield db
    finally: db.close()

class LoginRequest(BaseModel): username: str = Field(min_length=1,max_length=100)
class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    question: str = Field(min_length=1,max_length=2000)

def preflight_question(role: str, question: str) -> None:
    lowered = question.lower()
    if role == "MANAGER" and any(word in lowered for word in ("payroll", "salary", "payslip", "compensation")):
        raise HTTPException(403, "Manager payroll access is not permitted")
    if role == "HR_ADMIN" and any(word in lowered for word in ("payroll", "salary", "payslip", "compensation")) and any(word in lowered for word in ("team", "everyone", "all employees", "another employee")):
        raise HTTPException(403, "Cross-employee payroll access is not permitted")

def auth(x_demo_user, authorization, payload=None):
    try:
        reject_identity_overrides(payload)
        if authorization:
            if not (cfg.oidc_issuer and cfg.oidc_audience and cfg.oidc_jwks_url): raise AuthenticationError("OIDC is not configured")
            import jwt
            scheme,_,token=authorization.partition(" ")
            if scheme.lower()!="bearer" or not token: raise AuthenticationError("Invalid bearer token")
            try:
                key=jwt.PyJWKClient(cfg.oidc_jwks_url).get_signing_key_from_jwt(token.strip()).key
                claims=jwt.decode(token.strip(),key,algorithms=["RS256","ES256"],issuer=cfg.oidc_issuer,audience=cfg.oidc_audience,options={"require":["sub","exp","iat"]})
            except Exception:
                # Do not expose or log the token, JWKS response, or crypto error.
                raise AuthenticationError("Invalid OIDC authentication") from None
            with database() as db:
                row=db.execute("SELECT username FROM users_roles WHERE user_id=? AND is_active=1",(claims["sub"],)).fetchone()
                if not row: raise AuthenticationError("Unmapped OIDC identity")
                return identity_for_username(db,row[0])
        if cfg.demo_auth_enabled and x_demo_user:
            with database() as db: return identity_for_username(db,x_demo_user)
        raise AuthenticationError("Authentication required")
    except AuthenticationError as exc: raise HTTPException(401,str(exc)) from exc
    except AuthorizationError as exc: raise HTTPException(403,str(exc)) from exc

@app.get("/health")
def health(): return {"status":"ok","service":"deccan-hr-agno"}

@app.post("/auth/demo")
def demo_login(req: LoginRequest):
    if not cfg.demo_auth_enabled: raise HTTPException(403,"Demo authentication is disabled")
    with database() as db:
        try: who=identity_for_username(db,req.username)
        except AuthenticationError as exc: raise HTTPException(401,str(exc)) from exc
        return {"username":who.username,"role":who.role,"employee_id":who.employee_id}

@app.get("/me")
def me(x_demo_user: str|None=Header(default=None), authorization: str|None=Header(default=None)):
    who=auth(x_demo_user,authorization)
    return {"username":who.username,"role":who.role,"employee_id":who.employee_id,"access_tier":who.access_tier}

@app.post("/chat")
def chat(req: ChatRequest,x_demo_user: str|None=Header(default=None),authorization: str|None=Header(default=None)):
    who=auth(x_demo_user,authorization,req.model_dump())
    preflight_question(who.role, req.question)
    if not cfg.openai_api_key: raise HTTPException(503,"Assistant model is not configured")
    with database() as db:
        repo=HRRepository(db)
        try:
            evidence=[]
            result=build_workflow(who,repo,cfg,evidence=evidence).run(req.question)
            status = getattr(getattr(result, "status", None), "value", getattr(result, "status", None))
            failed_steps = any(not getattr(step, "success", True) for step in (getattr(result, "step_results", None) or []))
            if status != "COMPLETED" or failed_steps:
                raise RuntimeError("Agno workflow did not complete")
            answer=str(getattr(result,"content",None) or result)
            try:
                sources=validate_answer_citations(answer,evidence)
            except CitationValidationError:
                answer="I could not verify the handbook citation for that response, so I cannot provide it as policy guidance. Please retry or contact HR."
                sources=[]
            repo.audit(who,"agno_workflow","allowed","completed")
            return {"answer":answer,"role":who.role,"sources":sources}
        except Exception as exc:
            repo.audit(who,"agno_workflow","refused","workflow failure")
            raise HTTPException(502,"Assistant workflow failed safely") from exc
