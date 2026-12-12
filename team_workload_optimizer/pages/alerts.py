"""Alerts page - overload, deadline, overdue and low-workload notifications."""
import streamlit as st

import ui
import workload


def render():
    ui.page_header("Alerts & Notifications", "Generated live from current workload and deadlines")
    ui.show_flash()
    alerts = workload.generate_alerts()
    if not alerts:
        ui.show_alerts(alerts)
        return
    types = sorted({a["type"] for a in alerts})
    chosen = st.multiselect("Show alert types", types, default=types)
    ui.show_alerts([a for a in alerts if a["type"] in chosen])
