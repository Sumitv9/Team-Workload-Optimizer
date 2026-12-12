"""Reports page - productivity analytics with interactive Plotly charts."""
import plotly.express as px
import streamlit as st

import analytics
import config
import database
import ui
import workload


def _pct(v):
    return "N/A" if v != v else f"{v:.0f}%"


def render():
    ui.page_header("Productivity Reports", "Delivery, delays and workload distribution")
    ui.show_flash()
    tasks = database.get_tasks()
    members = database.get_members()
    if tasks.empty or members.empty:
        st.info("Add team members and tasks to generate reports.")
        return
    team = analytics.team_productivity(tasks)
    stats = analytics.completion_stats(tasks)
    table = workload.workload_table(tasks=tasks, members=members)

    c = st.columns(5)
    with c[0]: ui.metric_card("Team productivity", "N/A" if team["score"] != team["score"] else f"{team['score']:.0f}/100", "delivery indicator", "#0B1F3A")
    with c[1]: ui.metric_card("Completion rate", _pct(team["completion_rate"]), f"{team['completed']} of {team['assigned']} tasks", "#22C55E")
    with c[2]: ui.metric_card("On-time rate", _pct(team["on_time_rate"]), "of completed tasks", "#3B82F6")
    with c[3]: ui.metric_card("Avg completion time", "N/A" if stats["avg_actual_hours"] != stats["avg_actual_hours"] else f"{stats['avg_actual_hours']} h", "actual hours per task", "#F59E0B")
    with c[4]: ui.metric_card("Avg days to finish", "N/A" if stats["avg_days_to_complete"] != stats["avg_days_to_complete"] else f"{stats['avg_days_to_complete']}", "created to completed", "#16345F")
    with st.expander("How is productivity calculated? (read this first)"):
        st.markdown(analytics.PRODUCTIVITY_EXPLANATION)

    ind = analytics.individual_productivity(tasks, members)
    left, right = st.columns(2)
    with left:
        fig = px.bar(ind.dropna(subset=["score"]), x="member", y="score", title="Individual productivity score",
                     color_discrete_sequence=["#16345F"], labels={"score": "Score (0-100)", "member": ""})
        fig.update_yaxes(range=[0, 100])
        ui.show_chart(fig)
    with right:
        fig = px.bar(ind.dropna(subset=["completion_rate"]), x="member", y="completion_rate",
                     title="Task completion rate by member", color_discrete_sequence=["#22C55E"],
                     labels={"completion_rate": "Completion %", "member": ""})
        fig.update_yaxes(range=[0, 100])
        ui.show_chart(fig)
    out = ind.copy()
    out.columns = ["Member", "Assigned", "Completed", "Completion %", "On-time %", "Efficiency %", "Score"]
    ui.show_df(out)
    st.download_button("⬇ Download productivity CSV", out.to_csv(index=False), "productivity.csv", "text/csv")

    left, right = st.columns(2)
    with left:
        g = tasks.groupby(["category", "status"]).size().reset_index(name="tasks")
        fig = px.bar(g, x="category", y="tasks", color="status", title="Completion by category",
                     color_discrete_map={"Pending": "#F59E0B", "In Progress": "#3B82F6", "Completed": "#22C55E"})
        ui.show_chart(fig)
    with right:
        t = table[table["workload_hours"] > 0]
        if t.empty:
            st.info("No open workload to chart.")
        else:
            fig = px.pie(t, names="name", values="workload_hours", hole=0.5, title="Workload distribution (open hours)")
            ui.show_chart(fig)

    st.subheader("Delayed tasks")
    delayed = analytics.delayed_tasks(tasks)
    if delayed.empty:
        st.success("No delayed tasks.")
    else:
        delayed.columns = ["Task", "Assignee", "Priority", "Deadline", "Status", "State", "Days late"]
        ui.show_df(delayed)

    st.subheader("Average task time: predicted vs actual")
    done = tasks[tasks["status"] == "Completed"]
    if done.empty:
        st.info("Complete some tasks to compare predicted effort with actual time.")
    else:
        long = done.melt(id_vars="title", value_vars=["predicted_hours", "actual_hours"], var_name="type",
                         value_name="hours")
        long["type"] = long["type"].map({"predicted_hours": "Predicted effort (ML)", "actual_hours": "Actual time"})
        fig = px.bar(long, x="title", y="hours", color="type", barmode="group",
                     color_discrete_map={"Predicted effort (ML)": "#93C5FD", "Actual time": "#0B1F3A"},
                     labels={"title": "", "hours": "Hours"})
        ui.show_chart(fig, 380)
        st.caption(f"Average absolute prediction error: {stats['mean_abs_error']} h.")
