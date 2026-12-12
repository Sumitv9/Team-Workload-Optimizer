"""analytics.py - productivity and report calculations (all computed from the database)."""
from datetime import date

import numpy as np
import pandas as pd

import database
import workload

PRODUCTIVITY_EXPLANATION = """
**Productivity score (0-100)** = 50% x completion rate + 30% x on-time rate + 20% x effort efficiency

- **Completion rate** = completed tasks / assigned tasks
- **On-time rate** = completed tasks finished on or before their deadline / completed tasks
- **Effort efficiency** = average of min(predicted hours / actual hours, 1) over completed tasks
  (finishing faster than predicted earns full marks, taking longer lowers the score)

**Limits:** this is a simple, transparent *task-delivery indicator*, not a measurement of human productivity.
It ignores quality, collaboration, mentoring, task difficulty differences and unplanned work, and it is only
a snapshot of the data currently stored (tasks still in progress lower the completion rate). Use it to start
conversations, never to judge people on its own.
"""


def _prep(tasks):
    df = tasks.copy()
    df["deadline_dt"] = pd.to_datetime(df["deadline"])
    df["completed_dt"] = pd.to_datetime(df["completed_at"])
    df["created_dt"] = pd.to_datetime(df["created_at"])
    today = pd.Timestamp(date.today())
    open_ = df["status"] != "Completed"
    df["overdue"] = open_ & (df["deadline_dt"] < today)
    df["late"] = (~open_) & (df["completed_dt"].dt.normalize() > df["deadline_dt"])
    return df


def _score(df):
    n = len(df)
    if n == 0:
        return {"assigned": 0, "completed": 0, "completion_rate": np.nan, "on_time_rate": np.nan,
                "efficiency": np.nan, "score": np.nan}
    done = df[df["status"] == "Completed"]
    cr = len(done) / n
    if len(done):
        on_time = float((~done["late"]).mean())
        eff = float(np.minimum(done["predicted_hours"] / done["actual_hours"], 1).mean())
    else:
        on_time = eff = 0.0
    score = 100 * (0.5 * cr + 0.3 * on_time + 0.2 * eff)
    return {"assigned": n, "completed": len(done), "completion_rate": round(cr * 100, 1),
            "on_time_rate": round(on_time * 100, 1) if len(done) else np.nan,
            "efficiency": round(eff * 100, 1) if len(done) else np.nan, "score": round(score, 1)}


def individual_productivity(tasks=None, members=None):
    tasks = database.get_tasks() if tasks is None else tasks
    members = database.get_members() if members is None else members
    df = _prep(tasks)
    rows = []
    for m in members.itertuples():
        s = _score(df[df["member_id"] == m.id])
        rows.append({"member": m.name, **s})
    return pd.DataFrame(rows, columns=["member", "assigned", "completed", "completion_rate",
                                       "on_time_rate", "efficiency", "score"])


def team_productivity(tasks=None):
    tasks = database.get_tasks() if tasks is None else tasks
    return _score(_prep(tasks))


def delayed_tasks(tasks=None):
    tasks = database.get_tasks() if tasks is None else tasks
    df = _prep(tasks)
    today = pd.Timestamp(date.today())
    d = df[df["overdue"] | df["late"]].copy()
    d["days_late"] = np.where(d["overdue"], (today - d["deadline_dt"]).dt.days,
                              (d["completed_dt"].dt.normalize() - d["deadline_dt"]).dt.days)
    d["state"] = np.where(d["overdue"], "Overdue (still open)", "Completed late")
    d["assignee"] = d["assignee"].fillna("Unassigned")
    return d[["title", "assignee", "priority", "deadline", "status", "state", "days_late"]].reset_index(drop=True)


def completion_stats(tasks=None):
    tasks = database.get_tasks() if tasks is None else tasks
    df = _prep(tasks)
    done = df[df["status"] == "Completed"]
    if done.empty:
        return {"completed": 0, "avg_actual_hours": np.nan, "avg_predicted_hours": np.nan,
                "avg_days_to_complete": np.nan, "mean_abs_error": np.nan}
    days = (done["completed_dt"] - done["created_dt"]).dt.total_seconds() / 86400
    return {"completed": len(done), "avg_actual_hours": round(done["actual_hours"].mean(), 1),
            "avg_predicted_hours": round(done["predicted_hours"].mean(), 1),
            "avg_days_to_complete": round(days.mean(), 1),
            "mean_abs_error": round((done["predicted_hours"] - done["actual_hours"]).abs().mean(), 1)}


def summary(tasks=None, table=None):
    tasks = database.get_tasks() if tasks is None else tasks
    table = workload.workload_table(tasks=tasks) if table is None else table
    df = _prep(tasks)
    active = table[table["availability"] != "Unavailable"]
    avg = float(active["workload_pct"].mean()) if len(active) else np.nan
    return {"members": len(table), "tasks": len(tasks),
            "completed": int((tasks["status"] == "Completed").sum()),
            "pending": int((tasks["status"] == "Pending").sum()),
            "in_progress": int((tasks["status"] == "In Progress").sum()),
            "overdue": int(df["overdue"].sum()),
            "avg_workload_pct": avg, "productivity": team_productivity(tasks)["score"]}
