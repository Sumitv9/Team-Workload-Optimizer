"""Automated tests. Run from the project folder:  python -m unittest discover -s tests -v"""
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ai_prediction
import analytics
import database
import task_assignment
import workload


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = ai_prediction.ensure_model()

    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        database.DB_PATH = self.path
        database.init_db()

    def tearDown(self):
        try:
            os.remove(self.path)
        except OSError:
            pass

    def member(self, name="Test User", skills=("Python", "SQL"), hours=40, avail="Available", exp=5):
        return database.add_member(name, "Dev", list(skills), exp, hours, avail)

    def task(self, title="Task A", cx="Medium", skills=("Python",), cat="Backend", hours=8.0, days=5):
        return database.add_task(title, "", cat, cx, "High", list(skills), date.today() + timedelta(days=days), hours)


class TestMembers(Base):
    def test_add_and_delete(self):
        mid = self.member()
        self.assertEqual(len(database.get_members()), 1)
        database.delete_member(mid)
        self.assertTrue(database.get_members().empty)

    def test_duplicate_and_invalid(self):
        self.member("Sam")
        with self.assertRaises(database.ValidationError):
            self.member("sam")
        with self.assertRaises(database.ValidationError):
            self.member("Bad Hours", hours=120)
        with self.assertRaises(database.ValidationError):
            database.add_member("No Skills", "Dev", [], 2, 40, "Available")

    def test_update_member(self):
        mid = self.member()
        database.update_member(mid, "Renamed", "Lead", ["Python"], 6, 30, "Partially Available")
        row = database.get_members().iloc[0]
        self.assertEqual((row["name"], row["weekly_hours"], row["availability"]), ("Renamed", 30, "Partially Available"))

    def test_data_persists(self):
        self.member("Persist")
        self.assertEqual(database.get_members().iloc[0]["name"], "Persist")   # new connection each call


class TestTasks(Base):
    def test_create_update_delete(self):
        mid = self.member()
        tid = self.task()
        database.assign_task(tid, mid)
        database.set_status(tid, "In Progress")
        self.assertEqual(database.get_task(tid)["status"], "In Progress")
        database.set_status(tid, "Completed", 7.5)
        t = database.get_task(tid)
        self.assertEqual((t["status"], t["actual_hours"]), ("Completed", 7.5))
        database.delete_task(tid)
        self.assertTrue(database.get_tasks().empty)

    def test_validation(self):
        mid = self.member()
        self.task("Dup")
        with self.assertRaises(database.ValidationError):
            self.task("dup")
        with self.assertRaises(database.ValidationError):
            self.task("Old", days=-1)
        tid = self.task("Unassigned")
        with self.assertRaises(database.ValidationError):
            database.set_status(tid, "In Progress")           # needs an owner
        database.assign_task(tid, mid)
        with self.assertRaises(database.ValidationError):
            database.set_status(tid, "Completed")             # needs actual hours

    def test_cannot_assign_unavailable(self):
        away = self.member("Away", avail="Unavailable")
        tid = self.task()
        with self.assertRaises(database.ValidationError):
            database.assign_task(tid, away)

    def test_prediction_recorded(self):
        self.task()
        self.assertEqual(len(database.get_predictions()), 1)


class TestAI(Base):
    def test_prediction_is_positive_and_sensible(self):
        easy = ai_prediction.predict_hours({"category": "Backend", "complexity": "Easy", "priority": "Low",
                                            "required_skills": "Python"})
        hard = ai_prediction.predict_hours({"category": "Backend", "complexity": "Hard", "priority": "High",
                                            "required_skills": "Python, SQL, Django"})
        self.assertGreater(easy, 0)
        self.assertGreater(hard, easy * 2)

    def test_model_quality_and_file(self):
        self.assertGreater(self.bundle["metrics"]["r2"], 0.7)
        self.assertTrue(os.path.exists(ai_prediction.MODEL_PATH))


class TestWorkloadAndRecommendation(Base):
    def test_workload_updates_after_assignment(self):
        mid = self.member(hours=40)
        tid = self.task(hours=10)
        self.assertEqual(workload.workload_table().iloc[0]["workload_hours"], 0)
        database.assign_task(tid, mid)
        row = workload.workload_table().iloc[0]
        self.assertEqual(row["workload_hours"], 10)
        self.assertEqual(row["workload_pct"], 25.0)
        self.assertEqual(row["status"], "Underutilised")

    def test_status_colours(self):
        self.assertEqual(workload.classify(120, "Available"), "Overloaded")
        self.assertEqual(workload.classify(90, "Available"), "High")
        self.assertEqual(workload.classify(60, "Available"), "Normal")
        self.assertEqual(workload.classify(10, "Available"), "Underutilised")

    def test_recommendation_prefers_skill_and_capacity(self):
        good = self.member("Skilled", ["Python", "SQL"], 40)
        self.member("Wrong Skills", ["Docker", "AWS"], 40)
        self.member("Away", ["Python", "SQL"], 40, "Unavailable")
        tid = self.task("Needs python", skills=("Python", "SQL"), hours=6)
        recs = task_assignment.recommend_members(database.get_task(tid))
        self.assertEqual(recs[0]["member_id"], good)
        self.assertNotIn("Away", [r["name"] for r in recs])

    def test_recommendation_avoids_overloaded_member(self):
        busy = self.member("Busy", ["Python"], 40)
        free = self.member("Free", ["Python"], 40)
        database.assign_task(self.task("Big", hours=38), busy)
        new = self.task("New", hours=8)
        recs = task_assignment.recommend_members(database.get_task(new))
        self.assertEqual(recs[0]["member_id"], free)

    def test_alerts(self):
        mid = self.member(hours=10)
        database.assign_task(self.task("Heavy", hours=30, days=1), mid)
        types = {a["type"] for a in workload.generate_alerts()}
        self.assertIn("Overloaded", types)
        self.assertIn("Deadline approaching", types)


class TestProductivity(Base):
    def test_productivity_after_completion(self):
        mid = self.member("Worker")
        tid = self.task(hours=8)
        database.assign_task(tid, mid)
        before = analytics.individual_productivity().iloc[0]["score"]
        database.set_status(tid, "Completed", 8)
        after = analytics.individual_productivity().iloc[0]["score"]
        self.assertEqual(before, 0)
        self.assertEqual(after, 100)
        self.assertEqual(analytics.team_productivity()["completed"], 1)


class TestSampleData(Base):
    def test_seed(self):
        self.assertTrue(database.seed_sample_data(ai_prediction.predict_hours, "test"))
        self.assertFalse(database.seed_sample_data(ai_prediction.predict_hours, "test"))   # only once
        self.assertGreaterEqual(len(database.get_members()), 5)
        tasks = database.get_tasks()
        self.assertGreaterEqual(len(tasks), 15)
        self.assertEqual(set(tasks["status"]), {"Pending", "In Progress", "Completed"})
        statuses = set(workload.workload_table()["status"])
        self.assertTrue({"Overloaded", "Underutilised"} <= statuses)
        self.assertGreater(analytics.summary()["tasks"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
