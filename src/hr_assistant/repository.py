"""Fixed SQL operations. LLM supplied text never becomes SQL."""
import sqlite3
from .security import Identity, authorize, safe_employee_id

class HRRepository:
    def __init__(self, db: sqlite3.Connection): self.db = db

    def profile(self, who: Identity, employee_id: str | None = None):
        target = safe_employee_id(employee_id or who.employee_id)
        authorize(self.db, who, "employees", target)
        if who.role == "EMPLOYEE":
            row = self.db.execute(
                "SELECT employee_id,full_name,email,department_name,designation,location_name,manager_name "
                "FROM v_employee_directory WHERE employee_id=?", (target,)
            ).fetchone()
            return dict(row) if row else None
        if who.role == "PAYROLL_ADMIN":
            row = self.db.execute(
                "SELECT employee_id,grade_id,employment_status,date_of_joining,employment_category "
                "FROM employees WHERE employee_id=?", (target,)
            ).fetchone()
            return dict(row) if row else None
        if who.role == "MANAGER" and target != who.employee_id:
            row = self.db.execute(
                "SELECT employee_id,first_name,last_name,email,department_id,designation,grade_id,location_id,date_of_joining,employment_category,employment_status,probation_end_date,confirmation_date "
                "FROM employees WHERE employee_id=? AND manager_id=?", (target, who.employee_id)
            ).fetchone()
            return dict(row) if row else None
        cols = "employee_id,first_name,last_name,designation,department_id,employment_status"
        row = self.db.execute(f"SELECT {cols} FROM employees WHERE employee_id=?", (target,)).fetchone()
        return dict(row) if row else None

    def leave_balances(self, who: Identity, employee_id: str | None = None):
        target = safe_employee_id(employee_id or who.employee_id)
        authorize(self.db, who, "leave_balances", target)
        if who.role == "PAYROLL_ADMIN":
            rows = self.db.execute("SELECT leave_type,carried_forward,available_days FROM leave_balances WHERE employee_id=? ORDER BY leave_type", (target,)).fetchall()
        else:
            rows = self.db.execute("SELECT leave_type,leave_year,carried_forward,credited_ytd,used_days,scheduled_days,available_days FROM leave_balances WHERE employee_id=? ORDER BY leave_type", (target,)).fetchall()
        return [dict(r) for r in rows]

    def payslips(self, who: Identity, employee_id: str | None = None):
        target = safe_employee_id(employee_id or who.employee_id)
        authorize(self.db, who, "payroll", target)
        rows = self.db.execute("SELECT pay_period,payment_status,basic_pay,hra,special_allowance,gross_earnings,employee_pf,professional_tax,tds,lop_deduction,net_pay FROM payroll WHERE employee_id=? ORDER BY pay_period DESC", (target,)).fetchall()
        return [dict(r) for r in rows]

    def direct_reports(self, who: Identity):
        authorize(self.db, who, "employees", who.employee_id)
        if who.role != "MANAGER": raise PermissionError("Manager role required")
        ids = sorted(who.reports)
        if not ids: return []
        marks = ",".join("?" for _ in ids)
        rows = self.db.execute(f"SELECT employee_id,full_name,department_name,designation,manager_name FROM v_employee_directory WHERE employee_id IN ({marks}) ORDER BY full_name", ids).fetchall()
        return [dict(r) for r in rows]

    def handbook_tiers(self, who: Identity):
        row = self.db.execute("SELECT allowed_columns FROM access_rules WHERE role=? AND table_name='handbook_sections'", (who.role,)).fetchone()
        declared = set(__import__('re').findall(r"'([A-Z]+)'", row[0] or "")) if row else set()
        allowed_by_role = {"EMPLOYEE":{"ALL"},"MANAGER":{"ALL","MGR"},"HR_ADMIN":{"ALL","MGR","HR"},"PAYROLL_ADMIN":{"ALL","MGR","HR"}}
        return sorted(declared & allowed_by_role.get(who.role,set()))

    def audit(self, who: Identity | None, tool: str, decision: str, reason: str=""):
        # Audit writes use a separate short-lived connection and never store the question or returned records.
        path = self.db.execute("PRAGMA database_list").fetchone()[2]
        conn = sqlite3.connect(path)
        try:
            conn.execute("INSERT INTO audit_log(user_id,role,implementation,question,tool_called,decision,reason) VALUES(?,?, 'agno', NULL,?,?,?)", (who.user_id if who else None, who.role if who else None, tool[:80], decision, reason[:200]))
            conn.commit()
        finally: conn.close()
