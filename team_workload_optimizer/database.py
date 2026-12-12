"""database.py - all SQLite storage: schema, validation, CRUD and sample data."""
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, date, timedelta

import pandas as pd

import config

DB_PATH = os.environ.get("WORKLOAD_DB", os.path.join(config.BASE_DIR, "data", "workload.db"))
FMT = "%Y-%m-%d %H:%M:%S"


class ValidationError(ValueError):
    """Raised with a user-friendly message when input is invalid."""


SCHEMA = """
CREATE TABLE IF NOT EXISTS team_members (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    role TEXT NOT NULL DEFAULT 'Developer',
    skills TEXT NOT NULL,
    experience_years REAL NOT NULL CHECK (experience_years >= 0 AND experience_years <= 50),
    weekly_hours REAL NOT NULL CHECK (weekly_hours > 0 AND weekly_hours <= 80),
    availability TEXT NOT NULL CHECK (availability IN ('Available','Partially Available','Unavailable'))
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL UNIQUE COLLATE NOCASE,
    description TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL,
    complexity TEXT NOT NULL CHECK (complexity IN ('Easy','Medium','Hard')),
    priority TEXT NOT NULL CHECK (priority IN ('Low','Medium','High','Critical')),
    required_skills TEXT NOT NULL,
    deadline TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Pending' CHECK (status IN ('Pending','In Progress','Completed')),
    predicted_hours REAL NOT NULL CHECK (predicted_hours > 0),
    actual_hours REAL,
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL UNIQUE REFERENCES tasks(id) ON DELETE CASCADE,
    member_id INTEGER NOT NULL REFERENCES team_members(id) ON DELETE CASCADE,
    assigned_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS task_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER,
    task_title TEXT,
    event TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    predicted_hours REAL NOT NULL,
    model_version TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS app_meta (key TEXT PRIMARY KEY, value TEXT);
"""


@contextmanager
def get_conn():
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with get_conn() as c:
        c.executescript(SCHEMA)


def _now():
    return datetime.now().strftime(FMT)


def _log(c, task_id, title, event, details="", ts=None):
    c.execute("INSERT INTO task_history(task_id, task_title, event, details, created_at) VALUES (?,?,?,?,?)",
              (task_id, title, event, details, ts or _now()))


def log_event(task_id, event, details=""):
    with get_conn() as c:
        row = c.execute("SELECT title FROM tasks WHERE id=?", (task_id,)).fetchone()
        _log(c, task_id, row["title"] if row else "", event, details)


# ----------------------------------------------------------------- members
def _clean_member(name, role, skills, experience_years, weekly_hours, availability):
    name = (name or "").strip()
    role = (role or "").strip() or "Developer"
    if len(name) < 2 or len(name) > 60:
        raise ValidationError("Name must be between 2 and 60 characters.")
    skill_list = config.parse_skills(skills)
    if not skill_list:
        raise ValidationError("Select at least one skill.")
    try:
        exp = float(experience_years)
        hours = float(weekly_hours)
    except (TypeError, ValueError):
        raise ValidationError("Experience and weekly hours must be numbers.")
    if not 0 <= exp <= 50:
        raise ValidationError("Experience must be between 0 and 50 years.")
    if not 1 <= hours <= 80:
        raise ValidationError("Weekly working hours must be between 1 and 80.")
    if availability not in config.AVAILABILITY_FACTOR:
        raise ValidationError("Invalid availability value.")
    return name, role, ", ".join(skill_list), exp, hours, availability


def add_member(name, role, skills, experience_years, weekly_hours, availability):
    vals = _clean_member(name, role, skills, experience_years, weekly_hours, availability)
    try:
        with get_conn() as c:
            cur = c.execute("INSERT INTO team_members(name, role, skills, experience_years, weekly_hours, availability)"
                            " VALUES (?,?,?,?,?,?)", vals)
            return cur.lastrowid
    except sqlite3.IntegrityError:
        raise ValidationError(f"A team member named '{vals[0]}' already exists.")


def update_member(member_id, name, role, skills, experience_years, weekly_hours, availability):
    vals = _clean_member(name, role, skills, experience_years, weekly_hours, availability)
    try:
        with get_conn() as c:
            cur = c.execute("UPDATE team_members SET name=?, role=?, skills=?, experience_years=?, weekly_hours=?,"
                            " availability=? WHERE id=?", vals + (member_id,))
            if cur.rowcount == 0:
                raise ValidationError("Team member not found.")
    except sqlite3.IntegrityError:
        raise ValidationError(f"Another team member is already named '{vals[0]}'.")


def delete_member(member_id):
    """Deletes a member. Their open tasks become unassigned (and go back to Pending)."""
    with get_conn() as c:
        m = c.execute("SELECT name FROM team_members WHERE id=?", (member_id,)).fetchone()
        if m is None:
            raise ValidationError("Team member not found.")
        open_tasks = c.execute("SELECT t.id, t.title FROM assignments a JOIN tasks t ON t.id=a.task_id "
                               "WHERE a.member_id=? AND t.status != 'Completed'", (member_id,)).fetchall()
        for t in open_tasks:
            c.execute("UPDATE tasks SET status='Pending' WHERE id=?", (t["id"],))
            _log(c, t["id"], t["title"], "Unassigned", f"{m['name']} was removed from the team")
        c.execute("DELETE FROM team_members WHERE id=?", (member_id,))
        return len(open_tasks)


def get_members():
    with get_conn() as c:
        return pd.read_sql_query("SELECT * FROM team_members ORDER BY name", c)


# ------------------------------------------------------------------- tasks
def _to_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        raise ValidationError("Deadline must be a valid date.")


def add_task(title, description, category, complexity, priority, required_skills, deadline,
             predicted_hours, model_version=""):
    title = (title or "").strip()
    if len(title) < 3 or len(title) > 120:
        raise ValidationError("Task title must be between 3 and 120 characters.")
    if category not in config.CATEGORIES:
        raise ValidationError("Invalid category.")
    if complexity not in config.COMPLEXITIES:
        raise ValidationError("Invalid complexity.")
    if priority not in config.PRIORITIES:
        raise ValidationError("Invalid priority.")
    skills = config.parse_skills(required_skills)
    if not skills:
        raise ValidationError("Select at least one required skill.")
    dl = _to_date(deadline)
    if dl < date.today():
        raise ValidationError("Deadline cannot be in the past.")
    try:
        hours = float(predicted_hours)
    except (TypeError, ValueError):
        raise ValidationError("Predicted hours must be a number.")
    if hours <= 0:
        raise ValidationError("Predicted hours must be greater than zero.")
    try:
        with get_conn() as c:
            cur = c.execute("INSERT INTO tasks(title, description, category, complexity, priority, required_skills,"
                            " deadline, status, predicted_hours, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (title, (description or "").strip(), category, complexity, priority,
                             ", ".join(skills), dl.isoformat(), "Pending", hours, _now()))
            tid = cur.lastrowid
            c.execute("INSERT INTO predictions(task_id, predicted_hours, model_version, created_at) VALUES (?,?,?,?)",
                      (tid, hours, model_version, _now()))
            _log(c, tid, title, "Task created", f"{priority} priority, {complexity}, predicted {hours} h")
            return tid
    except sqlite3.IntegrityError:
        raise ValidationError(f"A task titled '{title}' already exists.")


def get_tasks():
    sql = """SELECT t.id, t.title, t.description, t.category, t.complexity, t.priority, t.required_skills,
                    t.deadline, t.status, t.predicted_hours, t.actual_hours, t.created_at, t.completed_at,
                    a.member_id AS member_id, m.name AS assignee
             FROM tasks t
             LEFT JOIN assignments a ON a.task_id = t.id
             LEFT JOIN team_members m ON m.id = a.member_id
             ORDER BY t.id"""
    with get_conn() as c:
        return pd.read_sql_query(sql, c)


def get_task(task_id):
    df = get_tasks()
    df = df[df["id"] == task_id]
    return None if df.empty else df.iloc[0].to_dict()


def assign_task(task_id, member_id):
    with get_conn() as c:
        t = c.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        m = c.execute("SELECT * FROM team_members WHERE id=?", (member_id,)).fetchone()
        if t is None:
            raise ValidationError("Task not found.")
        if m is None:
            raise ValidationError("Team member not found.")
        if t["status"] == "Completed":
            raise ValidationError("Completed tasks cannot be reassigned.")
        if m["availability"] == "Unavailable":
            raise ValidationError(f"{m['name']} is unavailable and cannot receive new tasks.")
        prev = c.execute("SELECT m.name FROM assignments a JOIN team_members m ON m.id=a.member_id "
                         "WHERE a.task_id=?", (task_id,)).fetchone()
        c.execute("INSERT INTO assignments(task_id, member_id, assigned_at) VALUES (?,?,?) "
                  "ON CONFLICT(task_id) DO UPDATE SET member_id=excluded.member_id, assigned_at=excluded.assigned_at",
                  (task_id, member_id, _now()))
        detail = f"Assigned to {m['name']}" + (f" (was {prev['name']})" if prev else "")
        _log(c, task_id, t["title"], "Task assigned", detail)


def unassign_task(task_id):
    with get_conn() as c:
        t = c.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if t is None:
            raise ValidationError("Task not found.")
        if t["status"] == "Completed":
            raise ValidationError("Completed tasks cannot be unassigned.")
        c.execute("DELETE FROM assignments WHERE task_id=?", (task_id,))
        c.execute("UPDATE tasks SET status='Pending' WHERE id=?", (task_id,))
        _log(c, task_id, t["title"], "Task unassigned", "")


def set_status(task_id, status, actual_hours=None):
    if status not in config.STATUSES:
        raise ValidationError("Invalid status.")
    with get_conn() as c:
        t = c.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if t is None:
            raise ValidationError("Task not found.")
        a = c.execute("SELECT 1 FROM assignments WHERE task_id=?", (task_id,)).fetchone()
        if status in ("In Progress", "Completed") and a is None:
            raise ValidationError("Assign the task to a team member before starting or completing it.")
        if status == "Completed":
            try:
                actual = float(actual_hours)
            except (TypeError, ValueError):
                raise ValidationError("Enter the actual hours spent to complete the task.")
            if not 0 < actual <= 1000:
                raise ValidationError("Actual hours must be greater than 0 and at most 1000.")
            c.execute("UPDATE tasks SET status=?, actual_hours=?, completed_at=? WHERE id=?",
                      (status, actual, _now(), task_id))
            _log(c, task_id, t["title"], "Status changed", f"{t['status']} -> Completed (actual {actual} h)")
        else:
            c.execute("UPDATE tasks SET status=?, actual_hours=NULL, completed_at=NULL WHERE id=?", (status, task_id))
            _log(c, task_id, t["title"], "Status changed", f"{t['status']} -> {status}")


def delete_task(task_id):
    with get_conn() as c:
        t = c.execute("SELECT title FROM tasks WHERE id=?", (task_id,)).fetchone()
        if t is None:
            raise ValidationError("Task not found.")
        c.execute("DELETE FROM tasks WHERE id=?", (task_id,))
        _log(c, task_id, t["title"], "Task deleted", "")


def get_history(limit=50):
    with get_conn() as c:
        return pd.read_sql_query("SELECT created_at AS time, task_title AS task, event, details "
                                 "FROM task_history ORDER BY id DESC LIMIT ?", c, params=(int(limit),))


def get_predictions():
    sql = """SELECT p.id, p.task_id, t.title, p.predicted_hours, t.actual_hours, t.status,
                    p.model_version, p.created_at
             FROM predictions p JOIN tasks t ON t.id = p.task_id ORDER BY p.id DESC"""
    with get_conn() as c:
        return pd.read_sql_query(sql, c)


def clear_all():
    with get_conn() as c:
        for t in ("assignments", "predictions", "task_history", "tasks", "team_members", "app_meta"):
            c.execute(f"DELETE FROM {t}")
        c.execute("DELETE FROM sqlite_sequence")


# ------------------------------------------------------------- sample data
SAMPLE_MEMBERS = [
    ("Aarav Sharma", "Senior Backend Developer", ["Python", "SQL", "Django", "API Design"], 8, 40, "Available"),
    ("Priya Nair", "Frontend Developer", ["JavaScript", "React", "HTML/CSS", "UI/UX"], 4, 40, "Available"),
    ("Rohan Mehta", "Data Scientist", ["Python", "Machine Learning", "Data Analysis", "SQL"], 5, 40, "Available"),
    ("Sneha Iyer", "QA Engineer", ["Testing", "Automation", "Python", "SQL"], 3, 32, "Partially Available"),
    ("Karan Verma", "DevOps Engineer", ["Docker", "AWS", "CI/CD", "Linux"], 6, 40, "Available"),
    ("Ananya Das", "Junior Developer", ["Python", "HTML/CSS", "JavaScript"], 1, 40, "Unavailable"),
]
# title, description, category, complexity, priority, skills, due(days from today), status,
# assignee, created(days ago), completed(days ago), actual/predicted ratio
SAMPLE_TASKS = [
    ("Design REST API for invoicing", "Endpoints for invoices, payments and customers.", "Backend", "Hard", "High",
     ["Python", "API Design", "Django"], 6, "In Progress", "Aarav Sharma", 8, None, None),
    ("Optimize slow SQL reports", "Add indexes and rewrite the monthly report queries.", "Backend", "Medium", "High",
     ["SQL", "Python"], 3, "In Progress", "Aarav Sharma", 6, None, None),
    ("Implement OAuth login", "Google and GitHub sign-in.", "Backend", "Hard", "Critical",
     ["Python", "Django", "API Design"], 2, "Pending", "Aarav Sharma", 4, None, None),
    ("Payment webhook integration", "Handle gateway callbacks safely.", "Backend", "Hard", "High",
     ["Python", "API Design"], 9, "Pending", "Aarav Sharma", 3, None, None),
    ("Database migration scripts", "Migrate legacy tables to the new schema.", "Backend", "Medium", "Medium",
     ["SQL", "Python"], -2, "Pending", "Aarav Sharma", 12, None, None),
    ("User profile API", "CRUD endpoints for user profiles.", "Backend", "Easy", "Medium",
     ["Python", "Django"], -10, "Completed", "Aarav Sharma", 20, 12, 0.9),
    ("Build dashboard UI components", "Reusable cards, tables and charts.", "Frontend", "Medium", "High",
     ["React", "JavaScript", "HTML/CSS"], 5, "In Progress", "Priya Nair", 7, None, None),
    ("Build settings page", "Profile, notification and billing settings.", "Frontend", "Hard", "High",
     ["React", "JavaScript", "UI/UX"], 6, "Pending", "Priya Nair", 2, None, None),
    ("Accessibility audit fixes", "Fix colour contrast and keyboard navigation.", "Frontend", "Medium", "Low",
     ["HTML/CSS"], 12, "Pending", "Priya Nair", 2, None, None),
    ("Redesign login page", "New layout following the style guide.", "Design", "Easy", "Medium",
     ["UI/UX", "HTML/CSS"], -12, "Completed", "Priya Nair", 22, 14, 1.0),
    ("Responsive navbar", "Collapsible navigation for mobile.", "Frontend", "Easy", "Low",
     ["HTML/CSS", "JavaScript"], -6, "Completed", "Priya Nair", 15, 3, 1.35),
    ("Train churn prediction model", "Random forest baseline for customer churn.", "Data/ML", "Medium", "High",
     ["Python", "Machine Learning"], 8, "In Progress", "Rohan Mehta", 9, None, None),
    ("Sales forecasting report", "Monthly forecast with confidence bands.", "Data/ML", "Medium", "Medium",
     ["Data Analysis", "Python"], 7, "Pending", "Rohan Mehta", 3, None, None),
    ("Clean customer dataset", "Remove duplicates and fix missing values.", "Data/ML", "Easy", "Medium",
     ["Python", "Data Analysis", "SQL"], -8, "Completed", "Rohan Mehta", 18, 9, 0.85),
    ("Write regression test suite", "Cover checkout and user flows.", "Testing/QA", "Medium", "High",
     ["Testing", "Automation", "Python"], 4, "In Progress", "Sneha Iyer", 6, None, None),
    ("Automate smoke tests", "Nightly smoke tests in CI.", "Testing/QA", "Hard", "Medium",
     ["Automation", "Python", "Testing"], 10, "Pending", None, 2, None, None),
    ("Test payment module", "Manual and automated payment tests.", "Testing/QA", "Medium", "Critical",
     ["Testing"], -5, "Completed", "Sneha Iyer", 16, 6, 1.1),
    ("Set up CI pipeline", "Build, test and lint on every push.", "DevOps", "Medium", "High",
     ["CI/CD", "Docker"], -9, "Completed", "Karan Verma", 19, 10, 0.95),
    ("Write deployment documentation", "Step-by-step production deployment guide.", "Documentation", "Easy", "Low",
     ["Linux"], 14, "Pending", "Karan Verma", 1, None, None),
    ("Fix mobile layout bugs", "Overflowing tables on small screens.", "Frontend", "Medium", "High",
     ["React", "HTML/CSS"], 3, "Pending", None, 1, None, None),
    ("Containerize services with Docker", "Dockerfiles and compose setup.", "DevOps", "Medium", "High",
     ["Docker", "Linux"], 6, "Pending", None, 1, None, None),
    ("Set up AWS monitoring alerts", "CloudWatch dashboards and alarms.", "DevOps", "Easy", "Medium",
     ["AWS", "Linux"], 11, "Pending", None, 1, None, None),
]


def seed_sample_data(predict_fn, model_version="", force=False):
    """Insert demo data once (first launch). predict_fn(dict) -> hours comes from the trained ML model."""
    with get_conn() as c:
        if c.execute("SELECT 1 FROM app_meta WHERE key='seeded'").fetchone() and not force:
            return False
        ids = {}
        for name, role, skills, exp, hrs, avail in SAMPLE_MEMBERS:
            cur = c.execute("INSERT INTO team_members(name, role, skills, experience_years, weekly_hours, availability)"
                            " VALUES (?,?,?,?,?,?)", (name, role, ", ".join(skills), exp, hrs, avail))
            ids[name] = cur.lastrowid
        now = datetime.now()
        for (title, desc, cat, cx, pr, skills, due, status, who, created_ago, done_ago, ratio) in SAMPLE_TASKS:
            hours = predict_fn({"category": cat, "complexity": cx, "priority": pr,
                                "required_skills": ", ".join(skills)})
            created = (now - timedelta(days=created_ago)).strftime(FMT)
            deadline = (date.today() + timedelta(days=due)).isoformat()
            actual = completed_at = None
            if status == "Completed":
                actual = round(hours * ratio, 1)
                completed_at = (now - timedelta(days=done_ago)).strftime(FMT)
            cur = c.execute("INSERT INTO tasks(title, description, category, complexity, priority, required_skills,"
                            " deadline, status, predicted_hours, actual_hours, created_at, completed_at)"
                            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (title, desc, cat, cx, pr, ", ".join(skills), deadline, status, hours, actual,
                             created, completed_at))
            tid = cur.lastrowid
            c.execute("INSERT INTO predictions(task_id, predicted_hours, model_version, created_at) VALUES (?,?,?,?)",
                      (tid, hours, model_version, created))
            _log(c, tid, title, "Task created", f"{pr} priority, {cx}, predicted {hours} h", created)
            if who:
                c.execute("INSERT INTO assignments(task_id, member_id, assigned_at) VALUES (?,?,?)",
                          (tid, ids[who], created))
                _log(c, tid, title, "Task assigned", f"Assigned to {who}", created)
            if status == "In Progress":
                _log(c, tid, title, "Status changed", "Pending -> In Progress", created)
            if status == "Completed":
                _log(c, tid, title, "Status changed", f"In Progress -> Completed (actual {actual} h)", completed_at)
        c.execute("INSERT OR REPLACE INTO app_meta(key, value) VALUES ('seeded', '1')")
    return True
