"""app.py - entry point. Run with:  streamlit run app.py"""
import streamlit as st

st.set_page_config(page_title="TeamFlow AI - Workload Optimizer", page_icon="📊", layout="wide")

import bootstrap
import ui
import workload
from pages import ai_recommendations, alerts, dashboard, reports, task_management, team_management, workload_monitoring


@st.cache_resource(show_spinner="Preparing database and AI model (first run only)...")
def _boot():
    bootstrap.initialize()
    return True


_boot()
ui.apply_css()

navigation = st.navigation([
    st.Page(dashboard.render, title="Dashboard", icon="📊", url_path="dashboard", default=True),
    st.Page(team_management.render, title="Team Management", icon="👥", url_path="team"),
    st.Page(task_management.render, title="Task Management", icon="✅", url_path="tasks"),
    st.Page(workload_monitoring.render, title="Workload Monitoring", icon="⚖️", url_path="workload"),
    st.Page(ai_recommendations.render, title="AI Recommendations", icon="🤖", url_path="ai"),
    st.Page(reports.render, title="Reports", icon="📈", url_path="reports"),
    st.Page(alerts.render, title="Alerts", icon="🔔", url_path="alerts"),
])

with st.sidebar:
    n = workload.generate_alerts()
    crit = sum(a["level"] == "critical" for a in n)
    st.markdown(f"🔔 **{len(n)} alerts** ({crit} critical)")
    st.caption("Data is stored in data/workload.db")

navigation.run()
