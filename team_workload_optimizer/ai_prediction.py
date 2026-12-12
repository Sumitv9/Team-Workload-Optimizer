"""ai_prediction.py - Random Forest model that predicts task effort (hours)."""
import os
from datetime import datetime

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import train_test_split

import config

MODEL_PATH = os.path.join(config.BASE_DIR, "models", "task_time_model.joblib")
DATA_PATH = os.path.join(config.BASE_DIR, "data", "training_data.csv")
_BUNDLE = None


def generate_training_data(n=600, seed=42, path=DATA_PATH):
    """Create the sample training dataset (past tasks and the hours they really took)."""
    rng = np.random.default_rng(seed)
    base = {"Easy": 3.0, "Medium": 8.0, "Hard": 18.0}
    cat_mult = {"Backend": 1.15, "Frontend": 1.0, "Data/ML": 1.3, "Testing/QA": 0.9,
                "DevOps": 1.05, "Design": 0.85, "Documentation": 0.6}
    pr_mult = {"Low": 0.95, "Medium": 1.0, "High": 1.05, "Critical": 1.12}
    rows = []
    for _ in range(n):
        cat = str(rng.choice(config.CATEGORIES))
        cx = str(rng.choice(config.COMPLEXITIES, p=[0.35, 0.4, 0.25]))
        pr = str(rng.choice(config.PRIORITIES))
        pool = config.CATEGORY_SKILLS[cat]
        k = int(rng.integers(1, min(4, len(pool)) + 1))
        skills = list(rng.choice(pool, size=k, replace=False))
        if rng.random() < 0.2:                       # sometimes an extra skill from elsewhere
            extra = str(rng.choice(config.SKILLS))
            if extra not in skills:
                skills.append(extra)
        hours = base[cx] * cat_mult[cat] * (1 + 0.07 * (len(skills) - 1)) * pr_mult[pr] * rng.lognormal(0, 0.15)
        rows.append({"complexity": cx, "category": cat, "priority": pr,
                     "required_skills": "|".join(skills), "actual_hours": round(max(hours, 0.5), 1)})
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pd.DataFrame(rows).to_csv(path, index=False)


def build_features(df):
    """Convert task columns to numbers: ordinal complexity/priority, skill count, one-hot category and skills."""
    X = pd.DataFrame(index=df.index)
    X["complexity"] = df["complexity"].map(config.COMPLEXITY_RANK)
    X["priority"] = df["priority"].map(config.PRIORITY_RANK)
    skill_lists = df["required_skills"].apply(config.parse_skills)
    X["n_skills"] = skill_lists.apply(len)
    for cat in config.CATEGORIES:
        X[f"cat_{cat}"] = (df["category"] == cat).astype(int)
    for s in config.SKILLS:
        X[f"skill_{s}"] = skill_lists.apply(lambda lst, s=s: int(s in lst))
    if X[["complexity", "priority"]].isna().any().any():
        raise ValueError("Unknown complexity or priority value.")
    return X


def _training_frame(include_db=True):
    if not os.path.exists(DATA_PATH):
        generate_training_data()
    data = pd.read_csv(DATA_PATH)
    n_real = 0
    if include_db:
        try:
            import database
            t = database.get_tasks()
            done = t[(t["status"] == "Completed") & t["actual_hours"].notna()]
            real = done[["complexity", "category", "priority", "required_skills", "actual_hours"]]
            n_real = len(real)
            data = pd.concat([data, real], ignore_index=True)
        except Exception:
            pass
    return data, n_real


def train_model(include_db=True):
    """Train the Random Forest, evaluate on a held-out 20%, save with joblib."""
    global _BUNDLE
    data, n_real = _training_frame(include_db)
    X, y = build_features(data), data["actual_hours"].astype(float)
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, random_state=42)
    model = RandomForestRegressor(n_estimators=200, min_samples_leaf=2, random_state=42, n_jobs=-1)
    model.fit(X_tr, y_tr)
    pred = model.predict(X_te)
    metrics = {"mae": float(mean_absolute_error(y_te, pred)), "r2": float(r2_score(y_te, pred)),
               "train_rows": int(len(X_tr)), "test_rows": int(len(X_te))}
    model.fit(X, y)                                   # final model learns from all rows
    trained_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    bundle = {"model": model, "columns": list(X.columns), "metrics": metrics, "trained_at": trained_at,
              "n_samples": int(len(data)), "n_real_samples": int(n_real),
              "version": "RF-" + datetime.now().strftime("%Y%m%d-%H%M%S")}
    os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)
    joblib.dump(bundle, MODEL_PATH)
    _BUNDLE = bundle
    return bundle


def ensure_model():
    """Load the saved model, or train a new one if missing/unreadable."""
    global _BUNDLE
    if _BUNDLE is not None:
        return _BUNDLE
    if os.path.exists(MODEL_PATH):
        try:
            _BUNDLE = joblib.load(MODEL_PATH)
            return _BUNDLE
        except Exception:
            pass
    return train_model()


def predict_hours(task):
    """task: dict with category, complexity, priority, required_skills -> predicted effort in hours."""
    if task.get("category") not in config.CATEGORIES:
        raise ValueError("Unknown category.")
    bundle = ensure_model()
    df = pd.DataFrame([{k: task.get(k) for k in ("complexity", "category", "priority", "required_skills")}])
    X = build_features(df)[bundle["columns"]]
    return float(round(max(0.5, bundle["model"].predict(X)[0]), 1))


def feature_importance():
    bundle = ensure_model()
    s = pd.Series(bundle["model"].feature_importances_, index=bundle["columns"])
    return s.sort_values(ascending=False)
