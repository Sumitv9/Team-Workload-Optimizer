"""workload.py - workload calculation per member and alert generation."""
from datetime import date

import numpy as np
import pandas as pd

import config
import database


def classify(pct, availability):
    if availability == "Unavailable":
        return "Unavailable"
    if pct > config.OVER_PCT:
        return "Overloaded"
    if pct > config.HIGH_PCT:
        return "High"
    if pct < config.UNDER_PCT:
        return "Underutilised"
    return "Normal"


def workload_table(tasks=None, members=None):
    """One row per member: task counts, workload hours, capacity, workload % and status."""
    members = database.get_members() if members is None else members
    tasks = database.get_tasks() if tasks is None else tasks
    rows = []
    for m in members.itertuples():
        mine = tasks[tasks["member_id"] == m.id]
        open_ = mine[mine["status"] != "Completed"]
        hours = float(open_["predicted_hours"].sum())
        cap = float(m.weekly_hours) * config.AVAILABILITY_FACTOR[m.availability]
        if cap > 0:
            pct = hours / cap * 100
        else:
            pct = np.nan
        rows.append({
            "member_id": m.id, "name": m.name, "role": m.role, "availability": m.availability,
            "weekly_hours": float(m.weekly_hours), "capacity": cap,
            "assigned": len(mine), "completed": int((mine["status"] == "Completed").sum()),
            "pending": int((mine["status"] == "Pending").sum()),
            "in_progress": int((mine["status"] == "In Progress").sum()),
            "open_tasks": len(open_), "workload_hours": round(hours, 1),
            "available_capacity": round(max(0.0, cap - hours), 1),
            "workload_pct": None if np.isnan(pct) else round(pct, 1),
            "status": classify(0 if np.isnan(pct) else pct, m.availability),
        })
    cols = ["member_id", "name", "role", "availability", "weekly_hours", "capacity", "assigned", "completed",
            "pending", "in_progress", "open_tasks", "workload_hours", "available_capacity", "workload_pct", "status"]
    df = pd.DataFrame(rows, columns=cols)
    df["workload_pct"] = pd.to_numeric(df["workload_pct"], errors="coerce")
    return df


def generate_alerts(tasks=None, table=None):
    """Returns a list of dicts: level (critical/warning/info), type, message."""
    tasks = database.get_tasks() if tasks is None else tasks
    table = workload_table(tasks=tasks) if table is None else table
    alerts = []
    for r in table.itertuples():
        if r.status == "Overloaded":
            alerts.append({"level": "critical", "type": "Overloaded",
                           "message": f"{r.name} is overloaded: {r.workload_hours} h of work vs "
                                      f"{r.capacity:.0f} h capacity ({r.workload_pct:.0f}%)."})
        elif r.status == "Underutilised":
            alerts.append({"level": "info", "type": "Underutilised",
                           "message": f"{r.name} has too little work ({r.workload_pct:.0f}% of capacity) "
                                      f"and can take about {r.available_capacity} h more."})
        elif r.status == "Unavailable" and r.open_tasks > 0:
            alerts.append({"level": "warning", "type": "Unavailable member",
                           "message": f"{r.name} is unavailable but still has {r.open_tasks} open task(s)."})
    today = date.today()
    open_tasks = tasks[tasks["status"] != "Completed"]
    for t in open_tasks.itertuples():
        days = (date.fromisoformat(str(t.deadline)[:10]) - today).days
        who = t.assignee if isinstance(t.assignee, str) else "unassigned"
        if days < 0:
            alerts.append({"level": "critical", "type": "Overdue",
                           "message": f"'{t.title}' ({who}) is overdue by {-days} day(s)."})
        elif days <= config.DEADLINE_WARNING_DAYS:
            when = "today" if days == 0 else f"in {days} day(s)"
            alerts.append({"level": "warning", "type": "Deadline approaching",
                           "message": f"'{t.title}' ({who}) is due {when}."})
        if not isinstance(t.assignee, str) and t.priority in ("High", "Critical"):
            alerts.append({"level": "info", "type": "Unassigned task",
                           "message": f"{t.priority} priority task '{t.title}' has no owner yet."})
    order = {"critical": 0, "warning": 1, "info": 2}
    return sorted(alerts, key=lambda a: order[a["level"]])
