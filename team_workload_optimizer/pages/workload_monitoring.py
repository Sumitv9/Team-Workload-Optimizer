"""Workload Monitoring page - colour-coded workload per member, optional auto-refresh."""
import plotly.express as px
import streamlit as st

import config
import database
import ui
import workload


def _body():
    tasks = database.get_tasks()
    table = workload.workload_table(tasks=tasks)
    if table.empty:
        st.info("Add team members to monitor workload.")
        return
    legend = " ".join(ui.badge(f"{k}", k) for k in ["Underutilised", "Normal", "High", "Overloaded", "Unavailable"])
    st.markdown(f"**Legend:** {legend}", unsafe_allow_html=True)
    st.caption(f"Underutilised < {config.UNDER_PCT}% · Normal up to {config.HIGH_PCT}% · High up to "
               f"{config.OVER_PCT}% · Overloaded above {config.OVER_PCT}% of capacity.")
    cols = st.columns(3)
    for i, r in enumerate(table.itertuples()):
        with cols[i % 3]:
            ui.member_card(r)

    left, right = st.columns(2)
    with left:
        t = table[table["availability"] != "Unavailable"]
        fig = px.bar(t, x="name", y="workload_pct", color="status", color_discrete_map=config.STATUS_COLORS,
                     title="Workload % of capacity", labels={"workload_pct": "Workload %", "name": ""})
        fig.add_hline(y=100, line_dash="dash", line_color="#EF4444")
        ui.show_chart(fig)
    with right:
        long = table.melt(id_vars="name", value_vars=["pending", "in_progress", "completed"],
                          var_name="status", value_name="tasks")
        long["status"] = long["status"].map({"pending": "Pending", "in_progress": "In Progress",
                                             "completed": "Completed"})
        fig = px.bar(long, x="name", y="tasks", color="status", title="Tasks per member",
                     color_discrete_map={"Pending": "#F59E0B", "In Progress": "#3B82F6", "Completed": "#22C55E"})
        ui.show_chart(fig)

    show = table[["name", "assigned", "completed", "pending", "in_progress", "workload_hours", "capacity",
                  "available_capacity", "workload_pct", "status"]].copy()
    show.columns = ["Member", "Assigned", "Completed", "Pending", "In progress", "Estimated workload (h)",
                    "Capacity (h)", "Available capacity (h)", "Workload %", "Status"]
    ui.show_df(show)
    st.subheader("Alerts")
    ui.show_alerts(workload.generate_alerts(tasks, table), limit=6)


def render():
    ui.page_header("Workload Monitoring", "Who is overloaded, who has spare capacity")
    ui.show_flash()
    auto = st.toggle("Auto-refresh every 10 seconds", value=False,
                     help="Re-reads the database so changes made elsewhere appear automatically.")
    fragment = st.fragment(run_every=10 if auto else None)(_body)
    fragment()
