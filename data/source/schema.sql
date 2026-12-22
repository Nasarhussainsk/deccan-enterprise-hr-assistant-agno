
PRAGMA foreign_keys = ON;
-- =====================================================================
-- Deccan Financial Services - HR sample database (FICTIONAL, 100 employees)
-- Snapshot date: 2026-12-07. Aligned with Employee Handbook v7.0 (DFS-HR-HB-2027-V7).
-- ACCESS TIERS (see access_rules): ALL < MGR < HR.
-- =====================================================================
CREATE TABLE departments (
  department_id INTEGER PRIMARY KEY,
  department_name TEXT NOT NULL UNIQUE,
  function_head_id TEXT,
  description TEXT
);
CREATE TABLE locations (
  location_id INTEGER PRIMARY KEY,
  location_name TEXT NOT NULL UNIQUE,
  location_type TEXT NOT NULL CHECK(location_type IN ('HQ','Hub','Branch')),
  city TEXT NOT NULL,
  state TEXT NOT NULL
);
CREATE TABLE grades (
  grade_id INTEGER PRIMARY KEY CHECK(grade_id BETWEEN 1 AND 5),
  grade_name TEXT NOT NULL,
  typical_titles TEXT,
  probation_days INTEGER NOT NULL,
  annual_learning_budget INTEGER NOT NULL,
  hotel_limit_per_night_metro INTEGER NOT NULL,
  daily_allowance_metro INTEGER NOT NULL
);
-- HR & FINANCE ONLY (Handbook DFS-HRF-28.2)
CREATE TABLE salary_bands (
  grade_id INTEGER PRIMARY KEY REFERENCES grades(grade_id),
  min_ctc INTEGER NOT NULL, mid_ctc INTEGER NOT NULL, max_ctc INTEGER NOT NULL
);
CREATE TABLE employees (
  employee_id TEXT PRIMARY KEY,
  first_name TEXT NOT NULL, last_name TEXT NOT NULL,
  gender TEXT NOT NULL CHECK(gender IN ('F','M')),
  email TEXT NOT NULL UNIQUE,
  work_phone TEXT,
  department_id INTEGER NOT NULL REFERENCES departments(department_id),
  designation TEXT NOT NULL,
  grade_id INTEGER NOT NULL REFERENCES grades(grade_id),
  manager_id TEXT REFERENCES employees(employee_id),
  location_id INTEGER NOT NULL REFERENCES locations(location_id),
  date_of_joining TEXT NOT NULL,
  employment_category TEXT NOT NULL CHECK(employment_category IN
    ('Permanent - Confirmed','Permanent - On Probation','Fixed-Term Contract','Part-Time','Intern/Trainee')),
  employment_status TEXT NOT NULL CHECK(employment_status IN ('Active','On Leave','Notice Period','Exited')),
  work_model TEXT NOT NULL CHECK(work_model IN ('On-site','Hybrid','Remote-first','Fully remote')),
  shift TEXT NOT NULL CHECK(shift IN ('General','Early','Evening','Night')),
  weekly_hours INTEGER NOT NULL DEFAULT 40,
  probation_end_date TEXT,
  probation_extended INTEGER NOT NULL DEFAULT 0,
  confirmation_date TEXT,
  contract_end_date TEXT
);
CREATE TABLE roles (
  role TEXT PRIMARY KEY,
  access_tier TEXT NOT NULL CHECK(access_tier IN ('ALL','MGR','HR')),
  description TEXT
);
CREATE TABLE users_roles (
  user_id TEXT PRIMARY KEY,
  employee_id TEXT NOT NULL UNIQUE REFERENCES employees(employee_id),
  username TEXT NOT NULL UNIQUE,
  role TEXT NOT NULL REFERENCES roles(role),
  access_tier TEXT NOT NULL CHECK(access_tier IN ('ALL','MGR','HR')),
  is_active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE leave_types (
  leave_type TEXT PRIMARY KEY,
  leave_name TEXT NOT NULL,
  annual_entitlement REAL,
  accrual TEXT, carry_forward_cap REAL, encashable INTEGER NOT NULL DEFAULT 0,
  rules TEXT, policy_id TEXT
);
CREATE TABLE leave_balances (
  balance_id INTEGER PRIMARY KEY AUTOINCREMENT,
  employee_id TEXT NOT NULL REFERENCES employees(employee_id),
  leave_year INTEGER NOT NULL,
  leave_type TEXT NOT NULL REFERENCES leave_types(leave_type),
  carried_forward REAL NOT NULL DEFAULT 0,
  credited_ytd REAL NOT NULL,
  used_days REAL NOT NULL,
  scheduled_days REAL NOT NULL,
  pending_days REAL NOT NULL,
  available_days REAL NOT NULL,
  can_avail INTEGER NOT NULL DEFAULT 1,
  as_of_date TEXT NOT NULL,
  UNIQUE(employee_id, leave_year, leave_type)
);
CREATE TABLE leave_applications (
  application_id TEXT PRIMARY KEY,
  employee_id TEXT NOT NULL REFERENCES employees(employee_id),
  leave_type TEXT NOT NULL REFERENCES leave_types(leave_type),
  start_date TEXT NOT NULL, end_date TEXT NOT NULL,
  days_requested REAL NOT NULL,
  reason TEXT,
  application_status TEXT NOT NULL CHECK(application_status IN ('Pending','Approved','Rejected','Cancelled')),
  applied_on TEXT NOT NULL,
  reviewed_by TEXT REFERENCES employees(employee_id),
  reviewed_on TEXT,
  escalated_to TEXT REFERENCES employees(employee_id),
  reviewer_comment TEXT,
  certificate_attached INTEGER,
  cover_employee_id TEXT REFERENCES employees(employee_id)
);
CREATE TABLE holidays (
  holiday_id INTEGER PRIMARY KEY AUTOINCREMENT,
  holiday_year INTEGER NOT NULL, holiday_name TEXT NOT NULL, holiday_date TEXT NOT NULL,
  weekday TEXT NOT NULL, holiday_type TEXT NOT NULL CHECK(holiday_type IN ('Fixed','Optional')),
  is_indicative INTEGER NOT NULL DEFAULT 0
);
-- HR & FINANCE ONLY
CREATE TABLE compensation (
  employee_id TEXT PRIMARY KEY REFERENCES employees(employee_id),
  annual_ctc INTEGER, monthly_stipend INTEGER,
  previous_ctc INTEGER, effective_from TEXT NOT NULL, notes TEXT
);
CREATE TABLE payroll (
  payroll_id TEXT PRIMARY KEY,
  employee_id TEXT NOT NULL REFERENCES employees(employee_id),
  pay_period TEXT NOT NULL,
  paid_days REAL NOT NULL, lop_days REAL NOT NULL DEFAULT 0,
  basic_pay REAL NOT NULL, hra REAL NOT NULL, special_allowance REAL NOT NULL,
  lta REAL NOT NULL, statutory_bonus REAL NOT NULL, shift_allowance REAL NOT NULL DEFAULT 0,
  gross_earnings REAL NOT NULL,
  employee_pf REAL NOT NULL, professional_tax REAL NOT NULL, employee_esi REAL NOT NULL DEFAULT 0,
  tds REAL NOT NULL DEFAULT 0, lop_deduction REAL NOT NULL DEFAULT 0,
  total_deductions REAL NOT NULL, net_pay REAL NOT NULL,
  payment_status TEXT NOT NULL CHECK(payment_status IN ('Paid','Processing','On Hold')),
  payment_date TEXT, remarks TEXT,
  UNIQUE(employee_id, pay_period)
);
CREATE TABLE performance_ratings (
  rating_id INTEGER PRIMARY KEY AUTOINCREMENT,
  employee_id TEXT NOT NULL REFERENCES employees(employee_id),
  cycle TEXT NOT NULL, rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
  rating_label TEXT NOT NULL, goal_delivery_score REAL, values_conduct_score REAL,
  rated_by TEXT REFERENCES employees(employee_id), rated_on TEXT,
  increment_pct REAL, promoted INTEGER NOT NULL DEFAULT 0,
  UNIQUE(employee_id, cycle)
);
CREATE TABLE pip_cases (
  pip_id TEXT PRIMARY KEY, employee_id TEXT NOT NULL REFERENCES employees(employee_id),
  start_date TEXT NOT NULL, planned_end_date TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('In progress','Closed - successful','Extended','Closed - not met')),
  manager_id TEXT REFERENCES employees(employee_id)
);
CREATE TABLE disciplinary_actions (
  case_id TEXT PRIMARY KEY, employee_id TEXT NOT NULL REFERENCES employees(employee_id),
  category TEXT NOT NULL, action TEXT NOT NULL, issued_on TEXT NOT NULL,
  record_retained_until TEXT, status TEXT NOT NULL CHECK(status IN ('Active','Expired','Closed'))
);
CREATE TABLE separations (
  separation_id TEXT PRIMARY KEY, employee_id TEXT NOT NULL UNIQUE REFERENCES employees(employee_id),
  separation_type TEXT NOT NULL, resignation_date TEXT, notice_days INTEGER,
  last_working_day TEXT NOT NULL, fnf_status TEXT NOT NULL, fnf_due_date TEXT, exit_interview_done INTEGER
);
CREATE TABLE training_courses (
  course_code TEXT PRIMARY KEY, course_name TEXT NOT NULL, frequency TEXT, applies_to TEXT, policy_id TEXT
);
CREATE TABLE training_records (
  record_id INTEGER PRIMARY KEY AUTOINCREMENT,
  employee_id TEXT NOT NULL REFERENCES employees(employee_id),
  course_code TEXT NOT NULL REFERENCES training_courses(course_code),
  cycle TEXT NOT NULL, due_date TEXT NOT NULL, completed_on TEXT,
  status TEXT NOT NULL CHECK(status IN ('Completed','Pending','Overdue')),
  UNIQUE(employee_id, course_code, cycle)
);
CREATE TABLE expense_claims (
  claim_id TEXT PRIMARY KEY, employee_id TEXT NOT NULL REFERENCES employees(employee_id),
  claim_type TEXT NOT NULL, expense_date TEXT NOT NULL, submitted_on TEXT NOT NULL,
  amount REAL NOT NULL, quantity_km REAL, bills_attached INTEGER,
  status TEXT NOT NULL CHECK(status IN ('Submitted','Approved','Rejected','Paid')),
  approver_id TEXT REFERENCES employees(employee_id), decision_comment TEXT
);
CREATE TABLE handbook_chapters (
  chapter_no TEXT PRIMARY KEY, series_code TEXT NOT NULL, title TEXT NOT NULL,
  access_tier TEXT NOT NULL CHECK(access_tier IN ('ALL','MGR','HR')), page_start INTEGER
);
CREATE TABLE handbook_sections (
  policy_id TEXT PRIMARY KEY, chapter_no TEXT NOT NULL REFERENCES handbook_chapters(chapter_no),
  section_no TEXT NOT NULL, title TEXT NOT NULL,
  access_tier TEXT NOT NULL CHECK(access_tier IN ('ALL','MGR','HR')), page_start INTEGER
);
CREATE TABLE access_rules (
  rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
  role TEXT NOT NULL REFERENCES roles(role), table_name TEXT NOT NULL,
  scope TEXT NOT NULL CHECK(scope IN ('own','direct_reports','all','none','directory_columns_only')),
  allowed_columns TEXT, notes TEXT, UNIQUE(role, table_name)
);
CREATE TABLE audit_log (
  log_id INTEGER PRIMARY KEY AUTOINCREMENT,
  event_time TEXT NOT NULL DEFAULT (datetime('now')),
  user_id TEXT, role TEXT, implementation TEXT, question TEXT, tool_called TEXT,
  decision TEXT CHECK(decision IN ('allowed','blocked','refused','escalated')), reason TEXT
);
CREATE INDEX ix_emp_dept ON employees(department_id);
CREATE INDEX ix_emp_mgr ON employees(manager_id);
CREATE INDEX ix_leave_app_emp ON leave_applications(employee_id, start_date);
CREATE INDEX ix_leave_app_status ON leave_applications(application_status);
CREATE INDEX ix_payroll_emp ON payroll(employee_id, pay_period);
CREATE INDEX ix_training_emp ON training_records(employee_id);
CREATE INDEX ix_sections_chapter ON handbook_sections(chapter_no);
-- Safe-for-everyone directory view (no phone, gender, dates of birth or pay)
CREATE VIEW v_employee_directory AS
SELECT e.employee_id, e.first_name || ' ' || e.last_name AS full_name, e.email, d.department_name,
       e.designation, l.location_name, m.first_name || ' ' || m.last_name AS manager_name
FROM employees e JOIN departments d USING(department_id) JOIN locations l USING(location_id)
LEFT JOIN employees m ON m.employee_id = e.manager_id
WHERE e.employment_status <> 'Exited';
CREATE VIEW v_headcount_by_department AS
SELECT d.department_name, COUNT(*) AS headcount
FROM employees e JOIN departments d USING(department_id)
WHERE e.employment_status <> 'Exited' GROUP BY d.department_name;
