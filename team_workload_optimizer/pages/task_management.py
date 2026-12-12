"""Task Management page - create, list, assign, update status and delete tasks."""
from datetime import date, timedelta

import streamlit as st

import ai_prediction
import config
import database
import ui
import workload


def render():
    ui.page_header("Task Management", "Create, assign and track work")
    ui.show_flash()
    tasks = database.get_tasks()
    tab_list, tab_new, tab_manage = st.tabs(["📋 All tasks", "➕ Create task", "🛠 Assign / Update / Delete"])

    with tab_list:
        if tasks.empty:
            st.info("No tasks yet. Create one in the next tab.")
        else:
            c1, c2, c3 = st.columns(3)
            f_status = c1.multiselect("Status", config.STATUSES, default=config.STATUSES)
            f_prio = c2.multiselect("Priority", config.PRIORITIES, default=config.PRIORITIES)
            names = ["All", "Unassigned"] + sorted(database.get_members()["name"].tolist())
            f_who = c3.selectbox("Assignee", names)
            d = tasks[tasks["status"].isin(f_status) & tasks["priority"].isin(f_prio)]
            if f_who == "Unassigned":
                d = d[d["assignee"].isna()]
            elif f_who != "All":
                d = d[d["assignee"] == f_who]
            show = d[["id", "title", "category", "complexity", "priority", "deadline", "status", "assignee",
                      "predicted_hours", "actual_hours"]].copy()
            show["assignee"] = show["assignee"].fillna("Unassigned")
            show.columns = ["ID", "Title", "Category", "Complexity", "Priority", "Deadline", "Status", "Assignee",
                            "Predicted effort (h) - ML estimate", "Actual time (h) - after completion"]
            ui.show_df(show)

    with tab_new:
        n = st.session_state.setdefault("task_form_n", 0)
        c1, c2 = st.columns(2)
        title = c1.text_input("Task title", key=f"nt_title_{n}")
        category = c2.selectbox("Category", config.CATEGORIES, key=f"nt_cat_{n}")
        desc = st.text_area("Description", key=f"nt_desc_{n}", height=90)
        c3, c4, c5 = st.columns(3)
        complexity = c3.selectbox("Complexity", config.COMPLEXITIES, index=1, key=f"nt_cx_{n}")
        priority = c4.selectbox("Priority", config.PRIORITIES, index=1, key=f"nt_pr_{n}")
        deadline = c5.date_input("Deadline", value=date.today() + timedelta(days=7), min_value=date.today(),
                                 key=f"nt_dl_{n}")
        skills = st.multiselect("Required skills", config.SKILLS, key=f"nt_sk_{n}")
        predicted = None
        if skills:
            predicted = ai_prediction.predict_hours({"category": category, "complexity": complexity,
                                                     "priority": priority, "required_skills": skills})
            st.info(f"🤖 **Predicted effort: {predicted} h** - an ML estimate from the Random Forest model. "
                    "Actual time is entered only when the task is completed.")
        else:
            st.caption("Select at least one required skill to see the predicted effort.")
        if st.button("Create task", type="primary"):
            try:
                if predicted is None:
                    raise database.ValidationError("Select at least one required skill.")
                version = ai_prediction.ensure_model()["version"]
                tid = database.add_task(title, desc, category, complexity, priority, skills, deadline,
                                        predicted, version)
                st.session_state["task_form_n"] = n + 1
                st.session_state["rec_task_id"] = tid
                ui.flash(f"Task created with predicted effort {predicted} h. Open 'AI Recommendations' to find "
                         "the best team member.")
                st.rerun()
            except database.ValidationError as e:
                st.error(str(e))

    with tab_manage:
        if tasks.empty:
            st.info("No tasks to manage yet.")
            return
        lookup = tasks.set_index("id")
        tid = st.selectbox("Select task", lookup.index.tolist(),
                           format_func=lambda i: f"#{i} - {lookup.loc[i, 'title']} [{lookup.loc[i, 'status']}]")
        t = lookup.loc[tid]
        who = t["assignee"] if isinstance(t["assignee"], str) else "Unassigned"
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Status", t["status"])
        c2.metric("Assignee", who)
        c3.metric("Predicted effort (ML)", f"{t['predicted_hours']} h")
        c4.metric("Actual time", "-" if t["actual_hours"] != t["actual_hours"] else f"{t['actual_hours']} h")
        st.caption(f"{t['priority']} priority · {t['complexity']} · {t['category']} · due {t['deadline']} · "
                   f"skills: {t['required_skills']}")

        st.markdown("##### Assign")
        if t["status"] == "Completed":
            st.info("Completed tasks cannot be reassigned.")
        else:
            table = workload.workload_table(tasks=tasks)
            avail = table[table["availability"] != "Unavailable"]
            if avail.empty:
                st.warning("No available team members.")
            else:
                pick = st.selectbox("Assign to", avail["member_id"].tolist(), key=f"asg_{tid}",
                                    format_func=lambda i: f"{avail.set_index('member_id').loc[i, 'name']} "
                                                          f"({avail.set_index('member_id').loc[i, 'workload_pct']:.0f}% loaded)")
                row = avail.set_index("member_id").loc[pick]
                own = float(t["predicted_hours"]) if t["member_id"] == pick else 0.0
                after = (row["workload_hours"] - own + float(t["predicted_hours"])) / row["capacity"] * 100
                (st.warning if after > config.OVER_PCT else st.caption)(
                    f"After assignment {row['name']} would be at {after:.0f}% of capacity.")
                a1, a2 = st.columns(2)
                if a1.button("Assign task", type="primary", key=f"asgbtn_{tid}"):
                    try:
                        database.assign_task(int(tid), int(pick))
                        ui.flash(f"Task assigned to {row['name']}.")
                        st.rerun()
                    except database.ValidationError as e:
                        st.error(str(e))
                if who != "Unassigned" and a2.button("Unassign", key=f"unasg_{tid}"):
                    try:
                        database.unassign_task(int(tid))
                        ui.flash("Task unassigned.")
                        st.rerun()
                    except database.ValidationError as e:
                        st.error(str(e))

        st.markdown("##### Update status")
        new_status = st.selectbox("Status", config.STATUSES, index=config.STATUSES.index(t["status"]),
                                  key=f"stat_{tid}")
        actual = None
        if new_status == "Completed":
            default = float(t["actual_hours"]) if t["actual_hours"] == t["actual_hours"] else float(t["predicted_hours"])
            actual = st.number_input("Actual hours spent", 0.5, 1000.0, default, 0.5, key=f"act_{tid}")
        if st.button("Update status", key=f"updbtn_{tid}"):
            try:
                database.set_status(int(tid), new_status, actual)
                ui.flash(f"Status updated to {new_status}.")
                st.rerun()
            except database.ValidationError as e:
                st.error(str(e))

        st.markdown("##### Delete")
        ok = st.checkbox("Yes, delete this task", key=f"deltask_ok_{tid}")
        if st.button("Delete task", disabled=not ok, key=f"delbtn_{tid}"):
            try:
                database.delete_task(int(tid))
                ui.flash("Task deleted.")
                st.rerun()
            except database.ValidationError as e:
                st.error(str(e))
