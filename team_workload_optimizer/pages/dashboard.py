"""Dashboard page - KPIs, charts, alerts and recent activity."""
import plotly.express as px
import streamlit as st

import analytics
import bootstrap
import config
import database
import ui
import workload


def render():
    ui.page_header("Dashboard", "Live overview of team workload, delivery and productivity")
    ui.show_flash()
    tasks = database.get_tasks()
    table = workload.workload_table(tasks=tasks)
    s = analytics.summary(tasks, table)
    alerts = workload.generate_alerts(tasks, table)

    avg = "N/A" if s["avg_workload_pct"] != s["avg_workload_pct"] else f"{s['avg_workload_pct']:.0f}%"
    prod = "N/A" if s["productivity"] != s["productivity"] else f"{s['productivity']:.0f}/100"
    cols = st.columns(4)
    with cols[0]: ui.metric_card("Team members", s["members"], "registered", "#0B1F3A")
    with cols[1]: ui.metric_card("Total tasks", s["tasks"], "all statuses", "#2563EB")
    with cols[2]: ui.metric_card("Completed", s["completed"], "tasks finished", "#22C55E")
    with cols[3]: ui.metric_card("Pending", s["pending"], f"{s['in_progress']} more in progress", "#F59E0B")
    cols = st.columns(4)
    with cols[0]: ui.metric_card("Overdue", s["overdue"], "open past deadline", "#EF4444")
    with cols[1]: ui.metric_card("Avg team workload", avg, "of available capacity", "#3B82F6")
    with cols[2]: ui.metric_card("Overall productivity", prod, "delivery indicator (see Reports)", "#0B1F3A")
    with cols[3]: ui.metric_card("Active alerts", len(alerts), "see Alerts page", "#EF4444" if alerts else "#22C55E")

    if table.empty or tasks.empty:
        st.info("Add team members and tasks to see charts here.")
    else:
        left, right = st.columns([3, 2])
        with left:
            t = table[table["availability"] != "Unavailable"]
            fig = px.bar(t, x="name", y="workload_pct", color="status", color_discrete_map=config.STATUS_COLORS,
                         title="Workload % by member", labels={"workload_pct": "Workload %", "name": ""})
            fig.add_hline(y=100, line_dash="dash", line_color="#EF4444", annotation_text="100% capacity")
            ui.show_chart(fig)
        with right:
            fig = px.pie(tasks, names="status", hole=0.55, title="Tasks by status", color="status",
                         color_discrete_map={"Pending": "#F59E0B", "In Progress": "#3B82F6", "Completed": "#22C55E"})
            ui.show_chart(fig)
        left, right = st.columns(2)
        with left:
            g = tasks.groupby(["category", "status"]).size().reset_index(name="tasks")
            fig = px.bar(g, x="category", y="tasks", color="status", title="Tasks by category",
                         color_discrete_map={"Pending": "#F59E0B", "In Progress": "#3B82F6", "Completed": "#22C55E"})
            ui.show_chart(fig)
        with right:
            g = tasks.groupby("priority").size().reindex(config.PRIORITIES).reset_index(name="tasks")
            fig = px.bar(g, x="priority", y="tasks", title="Tasks by priority", color_discrete_sequence=["#16345F"])
            ui.show_chart(fig)

    st.subheader("Alerts")
    ui.show_alerts(alerts, limit=5)
    st.subheader("Recent task activity")
    hist = database.get_history(10)
    if hist.empty:
        st.info("No activity yet.")
    else:
        ui.show_df(hist)

    with st.expander("Demo tools"):
        st.caption("Resets the database to the original sample data (all your changes will be lost).")
        ok = st.checkbox("I understand - delete all current data", key="reset_ok")
        if st.button("Reset to sample data", disabled=not ok):
            bootstrap.reset_demo_data()
            ui.flash("Sample data restored.")
            st.rerun()
