"""task_assignment.py - scores every available member for a task and ranks them."""
import numpy as np

import config
import workload

W_SKILL, W_CAPACITY, W_EXPERIENCE, W_BALANCE = 0.45, 0.30, 0.15, 0.10


def recommend_members(task, tasks=None, members=None):
    """task: dict with complexity, required_skills, predicted_hours (and optionally member_id if already assigned).
    Returns a list of candidate dicts, best first. Unavailable members are never included."""
    table = workload.workload_table(tasks=tasks, members=members)
    if members is None:
        import database
        members = database.get_members()
    skills_of = {r.id: config.parse_skills(r.skills) for r in members.itertuples()}
    exp_of = {r.id: float(r.experience_years) for r in members.itertuples()}
    required = config.parse_skills(task["required_skills"])
    req_lower = {s.lower() for s in required}
    hours = float(task["predicted_hours"])
    current_owner = task.get("member_id")
    out = []
    for r in table.itertuples():
        if r.availability == "Unavailable" or r.capacity <= 0:
            continue
        current = r.workload_hours
        if current_owner is not None and not (isinstance(current_owner, float) and np.isnan(current_owner)) \
                and int(current_owner) == r.member_id:
            current = max(0.0, current - hours)          # do not count this task twice
        cap = r.capacity
        matched = [s for s in skills_of[r.member_id] if s.lower() in req_lower]
        missing = [s for s in required if s.lower() not in {x.lower() for x in skills_of[r.member_id]}]
        skill_match = len(matched) / len(required) if required else 0.5
        after = current + hours
        fits = after <= cap
        capacity_score = float(np.clip((cap - after) / cap, 0, 1))
        balance_score = float(np.clip(1 - current / cap, 0, 1))
        exp_score = min(exp_of[r.member_id] / config.EXPERIENCE_NEEDED[task["complexity"]], 1.0)
        score = (W_SKILL * skill_match + W_CAPACITY * capacity_score
                 + W_EXPERIENCE * exp_score + W_BALANCE * balance_score)
        if not fits:
            score *= 0.5
        if required and skill_match == 0:
            score *= 0.5
        reason = (f"Matches {len(matched)}/{len(required)} required skills"
                  f"{' (' + ', '.join(matched) + ')' if matched else ''}. "
                  f"Currently {current:.1f} h of {cap:.0f} h capacity ({current / cap * 100:.0f}%), "
                  f"so {max(0.0, cap - current):.1f} h are free; this {hours:.1f} h task would bring the load to "
                  f"{after / cap * 100:.0f}%. {exp_of[r.member_id]:g} yrs experience for a "
                  f"{task['complexity']} task.")
        if not fits:
            reason += f" Warning: exceeds capacity by {after - cap:.1f} h."
        out.append({"member_id": r.member_id, "name": r.name, "role": r.role,
                    "skill_match_pct": round(skill_match * 100), "matched_skills": matched, "missing_skills": missing,
                    "current_hours": round(current, 1), "capacity": cap,
                    "current_pct": round(current / cap * 100, 1), "available_capacity": round(max(0, cap - current), 1),
                    "projected_pct": round(after / cap * 100, 1), "fits": fits,
                    "score": round(score * 100, 1), "reason": reason})
    out.sort(key=lambda d: d["score"], reverse=True)
    for i, d in enumerate(out, 1):
        d["rank"] = i
    return out
