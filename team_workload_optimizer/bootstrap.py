"""bootstrap.py - one-time start-up: create tables, train/load the ML model, insert sample data."""
import ai_prediction
import database


def initialize():
    database.init_db()
    bundle = ai_prediction.ensure_model()
    database.seed_sample_data(ai_prediction.predict_hours, bundle["version"])
    return bundle


def reset_demo_data():
    """Wipe everything and re-insert the sample data (useful before a demo)."""
    database.init_db()
    database.clear_all()
    bundle = ai_prediction.ensure_model()
    database.seed_sample_data(ai_prediction.predict_hours, bundle["version"], force=True)
