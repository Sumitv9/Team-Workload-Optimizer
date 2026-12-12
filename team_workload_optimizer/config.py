"""config.py - shared constants used by every module (single source of truth)."""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SKILLS = ["Python", "SQL", "JavaScript", "React", "HTML/CSS", "Django", "API Design",
          "Machine Learning", "Data Analysis", "Testing", "Automation", "Docker",
          "AWS", "CI/CD", "Linux", "UI/UX"]
CATEGORIES = ["Backend", "Frontend", "Data/ML", "Testing/QA", "DevOps", "Design", "Documentation"]
COMPLEXITIES = ["Easy", "Medium", "Hard"]
PRIORITIES = ["Low", "Medium", "High", "Critical"]
STATUSES = ["Pending", "In Progress", "Completed"]

# Share of the weekly hours a member can really give to tasks
AVAILABILITY_FACTOR = {"Available": 1.0, "Partially Available": 0.5, "Unavailable": 0.0}

COMPLEXITY_RANK = {"Easy": 1, "Medium": 2, "Hard": 3}
PRIORITY_RANK = {"Low": 1, "Medium": 2, "High": 3, "Critical": 4}
EXPERIENCE_NEEDED = {"Easy": 1, "Medium": 3, "Hard": 5}   # years that suit each complexity

# Workload thresholds (percentage of weekly capacity)
UNDER_PCT = 40      # below this  -> Underutilised (blue)
HIGH_PCT = 80       # above this  -> High (yellow)
OVER_PCT = 100      # above this  -> Overloaded (red)
DEADLINE_WARNING_DAYS = 2

STATUS_COLORS = {"Normal": "#22C55E", "High": "#F59E0B", "Overloaded": "#EF4444",
                 "Underutilised": "#3B82F6", "Unavailable": "#94A3B8"}

CATEGORY_SKILLS = {
    "Backend": ["Python", "SQL", "Django", "API Design"],
    "Frontend": ["JavaScript", "React", "HTML/CSS"],
    "Data/ML": ["Python", "Machine Learning", "Data Analysis", "SQL"],
    "Testing/QA": ["Testing", "Automation", "Python"],
    "DevOps": ["Docker", "AWS", "CI/CD", "Linux"],
    "Design": ["UI/UX", "HTML/CSS"],
    "Documentation": ["API Design", "Docker", "Linux"],
}


def parse_skills(value):
    """Turn 'Python, SQL' / 'Python|SQL' / ['Python'] into a clean list."""
    if value is None:
        return []
    if isinstance(value, float):          # NaN
        return []
    if isinstance(value, (list, tuple, set)):
        items = list(value)
    else:
        items = str(value).replace("|", ",").split(",")
    out = []
    for s in items:
        s = str(s).strip()
        if s and s not in out:
            out.append(s)
    return out
