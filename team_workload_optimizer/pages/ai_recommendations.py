"""AI Recommendations page - task effort prediction model + member recommendation with manager approval."""
import pandas as pd
import plotly.express as px
import streamlit as st

import ai_prediction
import config
import database
import task_assignment
import ui


def _recommendation_tab():
    tasks = database.get_tasks()
    open_tasks = tasks[tasks["status"] != "Completed"]
    if open_tasks.empty:
        st.info("There are no open tasks to assign.")
        return
    lookup = open_tasks.set_index("id")
    ids = lookup.index.tolist()
    default = st.session_state.get("rec_task_id")
    if default in ids:
        index = ids.index(default)
    else:                                   # otherwise start with the first task that has no owner
        unassigned = open_tasks[open_tasks["assignee"].isna()]["id"].tolist()
        index = ids.index(unassigned[0]) if unassigned else 0
    tid = st.selectbox("Task to assign", ids, index=index, key="rec_select",
                       format_func=lambda i: f"#{i} - {lookup.loc[i, 'title']} "
                                             f"({lookup.loc[i, 'assignee'] if isinstance(lookup.loc[i, 'assignee'], str) else 'unassigned'})")
    t = tasks[tasks["id"] == tid].iloc[0].to_dict()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Predicted effort (ML)", f"{t['predicted_hours']} h")
    c2.metric("Complexity", t["complexity"])
    c3.metric("Priority", t["priority"])
    c4.metric("Deadline", t["deadline"])
    st.caption(f"Required skills: {t['required_skills']}")

    cands = task_assignment.recommend_members(t, tasks=tasks)
    if not cands:
        st.warning("No available team members can take this task right now.")
        return
    idx_key = f"rec_idx_{tid}"
    idx = st.session_state.get(idx_key, 0)
    if idx >= len(cands):
        st.warning("You have rejected every recommendation for this task.")
        if st.button("Start over"):
            st.session_state[idx_key] = 0
            st.rerun()
    else:
        r = cands[idx]
        with st.container(border=True):
            st.markdown(f"### 🏅 Recommendation #{idx + 1}: {r['name']}  \n*{r['role']}*")
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Skill match", f"{r['skill_match_pct']}%")
            m2.metric("Current workload", f"{r['current_pct']:.0f}%", f"{r['current_hours']} h")
            m3.metric("Available capacity", f"{r['available_capacity']} h")
            m4.metric("After assignment", f"{r['projected_pct']:.0f}%")
            st.markdown(f"**Why:** {r['reason']}")
            if r["missing_skills"]:
                st.caption("Missing skills: " + ", ".join(r["missing_skills"]))
            b1, b2, _ = st.columns([1, 1, 3])
            if b1.button("✅ Approve & assign", type="primary", key=f"appr_{tid}_{idx}"):
                try:
                    database.assign_task(int(tid), int(r["member_id"]))
                    database.log_event(int(tid), "Recommendation approved", f"Manager approved {r['name']} "
                                                                           f"(score {r['score']})")
                    st.session_state[idx_key] = 0
                    ui.flash(f"Approved: '{t['title']}' assigned to {r['name']}.")
                    st.rerun()
                except database.ValidationError as e:
                    st.error(str(e))
            if b2.button("❌ Reject", key=f"rej_{tid}_{idx}"):
                database.log_event(int(tid), "Recommendation rejected", f"Manager rejected {r['name']}")
                st.session_state[idx_key] = idx + 1
                st.rerun()
    st.markdown("##### All candidates (ranked)")
    table = pd.DataFrame([{"Rank": c["rank"], "Member": c["name"], "Score": c["score"],
                           "Skill match %": c["skill_match_pct"], "Current load %": c["current_pct"],
                           "Free capacity (h)": c["available_capacity"], "Load after %": c["projected_pct"],
                           "Fits capacity": "Yes" if c["fits"] else "No"} for c in cands])
    ui.show_df(table)
    st.caption("Score = 45% skill match + 30% remaining capacity + 15% experience fit + 10% current balance; "
               "halved if the task would exceed capacity or no skill matches. Nothing is assigned until you approve.")


def _model_tab():
    bundle = ai_prediction.ensure_model()
    m = bundle["metrics"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Algorithm", "Random Forest")
    c2.metric("Test MAE", f"{m['mae']:.2f} h")
    c3.metric("Test R²", f"{m['r2']:.2f}")
    c4.metric("Training rows", bundle["n_samples"], f"{bundle['n_real_samples']} from completed tasks")
    st.caption(f"Model {bundle['version']} trained {bundle['trained_at']}. MAE = average prediction error in hours "
               "on 20% of the data the model never saw.")
    if st.button("🔁 Retrain with completed-task data"):
        with st.spinner("Training..."):
            ai_prediction.train_model(include_db=True)
        ui.flash("Model retrained using the sample dataset plus completed tasks from the database.")
        st.rerun()

    st.markdown("##### Try the model")
    a, b, c = st.columns(3)
    cat = a.selectbox("Category", config.CATEGORIES, key="try_cat")
    cx = b.selectbox("Complexity", config.COMPLEXITIES, index=1, key="try_cx")
    pr = c.selectbox("Priority", config.PRIORITIES, index=1, key="try_pr")
    sk = st.multiselect("Required skills", config.SKILLS, default=config.CATEGORY_SKILLS[cat][:2], key=f"try_sk_{cat}")
    if sk:
        st.success(f"Predicted effort: **{ai_prediction.predict_hours({'category': cat, 'complexity': cx, 'priority': pr, 'required_skills': sk})} h**")

    imp = ai_prediction.feature_importance().head(10).reset_index()
    imp.columns = ["feature", "importance"]
    fig = px.bar(imp.iloc[::-1], x="importance", y="feature", orientation="h", title="Top 10 features the model uses",
                 color_discrete_sequence=["#16345F"])
    ui.show_chart(fig)

    st.markdown("##### Predicted effort vs actual completion time")
    preds = database.get_predictions()
    if preds.empty:
        st.info("No predictions recorded yet.")
        return
    show = preds[["task_id", "title", "predicted_hours", "actual_hours", "status", "model_version", "created_at"]].copy()
    show.columns = ["Task ID", "Task", "Predicted effort (h)", "Actual time (h)", "Status", "Model", "Predicted at"]
    ui.show_df(show)
    done = preds[preds["actual_hours"].notna()]
    if not done.empty:
        fig = px.scatter(done, x="predicted_hours", y="actual_hours", hover_name="title",
                         title="Completed tasks: predicted vs actual", color_discrete_sequence=["#2563EB"])
        top = float(max(done["predicted_hours"].max(), done["actual_hours"].max()))
        fig.add_shape(type="line", x0=0, y0=0, x1=top, y1=top, line=dict(dash="dash", color="#94A3B8"))
        ui.show_chart(fig)
        st.caption("Points on the dashed line were predicted perfectly. Predicted effort is an estimate made "
                   "before work starts; actual time is entered by the manager on completion.")


def render():
    ui.page_header("AI Recommendations", "ML effort prediction and smart, approval-based task assignment")
    ui.show_flash()
    tab_rec, tab_model = st.tabs(["🎯 Recommend a team member", "🤖 Prediction model"])
    with tab_rec:
        _recommendation_tab()
    with tab_model:
        _model_tab()
