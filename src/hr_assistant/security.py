from dataclasses import dataclass
import re, sqlite3

class AuthenticationError(Exception): pass
class AuthorizationError(Exception): pass

@dataclass(frozen=True)
class Identity:
    user_id: str
    username: str
    employee_id: str
    role: str
    access_tier: str
    reports: frozenset[str] = frozenset()

def connect(path, readonly=True):
    resolved = path.resolve()
    target = f"{resolved.as_uri()}?mode=ro" if readonly else str(resolved)
    db = sqlite3.connect(target, uri=readonly)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db

def identity_for_username(db, username):
    row = db.execute("SELECT u.user_id,u.username,u.employee_id,u.role,r.access_tier FROM users_roles u JOIN roles r ON r.role=u.role WHERE u.username=? AND u.is_active=1 AND u.access_tier=r.access_tier", (username.strip(),)).fetchone()
    if not row: raise AuthenticationError("Unknown or inactive identity")
    reports = frozenset(r[0] for r in db.execute("SELECT employee_id FROM employees WHERE manager_id=?", (row["employee_id"],))) if row["role"] == "MANAGER" else frozenset()
    return Identity(*(str(row[k]) for k in ("user_id","username","employee_id","role","access_tier")), reports)

def authorize(db, identity, table, employee_id=None):
    row = db.execute("SELECT scope FROM access_rules WHERE role=? AND table_name=?", (identity.role, table)).fetchone()
    scope = str(row[0]) if row else "none"
    if table == "payroll":
        if employee_id not in (None, identity.employee_id): raise AuthorizationError("Payslip access is own only")
        return
    target = employee_id or identity.employee_id
    if scope == "none": raise AuthorizationError("Access denied")
    if scope in ("own", "directory_columns_only") and target != identity.employee_id: raise AuthorizationError("Access denied")
    if scope == "direct_reports" and target != identity.employee_id:
        ok = db.execute("SELECT 1 FROM employees WHERE employee_id=? AND manager_id=?", (target, identity.employee_id)).fetchone()
        if not ok: raise AuthorizationError("Access denied")
    if scope not in ("own", "directory_columns_only", "direct_reports", "all"): raise AuthorizationError("Access denied")

def reject_identity_overrides(payload):
    if {str(k).lower() for k in (payload or {})} & {"role","employee_id","user_id","access_tier"}:
        raise AuthorizationError("Client identity overrides are rejected")

def safe_employee_id(value):
    if not re.fullmatch(r"DFS\d{3,}", value or "", re.I): raise ValueError("Invalid employee identifier")
    return value.upper()
