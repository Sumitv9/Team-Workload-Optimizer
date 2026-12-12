"""Team Management page - add, edit, delete members and see their workload."""
import streamlit as st

import config
import database
import ui
import workload


def _member_form(prefix, defaults=None, submit_label="Save"):
    d = defaults or {}
    c1, c2 = st.columns(2)
    name = c1.text_input("Full name", value=d.get("name", ""), key=f"{prefix}_name")
    role = c2.text_input("Role / title", value=d.get("role", ""), key=f"{prefix}_role")
    skills = st.multiselect("Skills", config.SKILLS, default=d.get("skills", []), key=f"{prefix}_skills")
    c3, c4, c5 = st.columns(3)
    exp = c3.number_input("Experience (years)", 0.0, 50.0, float(d.get("exp", 1.0)), 0.5, key=f"{prefix}_exp")
    hours = c4.number_input("Weekly working hours", 1.0, 80.0, float(d.get("hours", 40.0)), 1.0, key=f"{prefix}_hrs")
    options = list(config.AVAILABILITY_FACTOR)
    avail = c5.selectbox("Availability", options, index=options.index(d.get("availability", "Available")),
                         key=f"{prefix}_avail")
    return name, role, skills, exp, hours, avail


def render():
    ui.page_header("Team Management", "Maintain your team, skills and availability")
    ui.show_flash()
    members = database.get_members()
    table = workload.workload_table(members=members)
    tab_view, tab_add, tab_edit = st.tabs(["👥 Team", "➕ Add member", "✏️ Edit / Delete"])

    with tab_view:
        if members.empty:
            st.info("No team members yet. Use the 'Add member' tab.")
        else:
            m = members.merge(table[["member_id", "workload_hours", "capacity", "workload_pct", "status"]],
                              left_on="id", right_on="member_id")
            show = m[["name", "role", "skills", "experience_years", "weekly_hours", "availability",
                      "workload_hours", "capacity", "workload_pct", "status"]].copy()
            show.columns = ["Name", "Role", "Skills", "Experience (yrs)", "Weekly hours", "Availability",
                            "Workload (h)", "Capacity (h)", "Workload %", "Status"]
            ui.show_df(show)
            st.caption("Capacity = weekly hours x availability (Available 100%, Partially Available 50%, Unavailable 0%).")

    with tab_add:
        n = st.session_state.setdefault("member_form_n", 0)
        name, role, skills, exp, hours, avail = _member_form(f"add{n}")
        if st.button("Add member", type="primary"):
            try:
                database.add_member(name, role, skills, exp, hours, avail)
                st.session_state["member_form_n"] = n + 1
                ui.flash(f"Team member '{name.strip()}' added.")
                st.rerun()
            except database.ValidationError as e:
                st.error(str(e))

    with tab_edit:
        if members.empty:
            st.info("Nothing to edit yet.")
        else:
            ids = members["id"].tolist()
            mid = st.selectbox("Select member", ids, format_func=lambda i: members.set_index("id").loc[i, "name"])
            row = members.set_index("id").loc[mid]
            defaults = {"name": row["name"], "role": row["role"], "skills": config.parse_skills(row["skills"]),
                        "exp": row["experience_years"], "hours": row["weekly_hours"], "availability": row["availability"]}
            name, role, skills, exp, hours, avail = _member_form(f"edit{mid}", defaults)
            if st.button("Save changes", type="primary"):
                try:
                    database.update_member(int(mid), name, role, skills, exp, hours, avail)
                    ui.flash("Member updated.")
                    st.rerun()
                except database.ValidationError as e:
                    st.error(str(e))
            st.divider()
            st.markdown("**Delete member**")
            st.caption("Open tasks of this member become unassigned and return to Pending.")
            ok = st.checkbox("Yes, delete this member", key=f"del_ok_{mid}")
            if st.button("Delete member", disabled=not ok):
                try:
                    freed = database.delete_member(int(mid))
                    ui.flash(f"Member deleted. {freed} open task(s) are now unassigned.")
                    st.rerun()
                except database.ValidationError as e:
                    st.error(str(e))
