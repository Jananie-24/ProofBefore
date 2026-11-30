import sqlite3
import tempfile
import unittest
from pathlib import Path

from analysis_engine import analyse, board
from app import create_app


BAKERY = (
    "Founder: Don't you think a wholesale flour app would save you time?\n"
    "Customer: Sounds good. I might pay $30 if it were easy."
)
BAKERY_BEHAVIOUR = (
    "Founder: What happened last week when your flour order was late?\n"
    "Customer: Last Tuesday it happened twice. I called my supplier. I paid $42 for another delivery.\n"
    "Founder: Who approved the purchase?\n"
    "Customer: The bakery manager approved the purchase."
)
CLINIC = (
    "Founder: What happened the last time a reminder failed?\n"
    "Customer: It happened last Thursday. I called the clinic. I waited 30 minutes and missed work.\n"
    "Founder: What impact did it have another time?\n"
    "Customer: It had no impact on Friday. I never paid to solve it."
)


class AppTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.database = str(Path(temporary.name) / "tests.sqlite3")
        self.app = create_app({"TESTING": True, "DATABASE": self.database})
        self.client = self.app.test_client()
        self.project = {
            "name": "Flour Stock", "idea": "Wholesale alerts", "customer": "Bakery owners",
            "problem": "Late flour delivery", "solution": "Order reminders",
        }

    def new_project(self):
        response = self.client.post("/api/projects", json=self.project)
        self.assertEqual(response.status_code, 201)
        return f'/api/projects/{response.json["id"]}'

    def save(self, path, title, transcript):
        response = self.client.post(path + "/interviews", json=dict(title=title, transcript=transcript, duration=65))
        self.assertEqual(response.status_code, 201)
        return response.json["id"]

    def test_health_and_shell(self):
        self.assertEqual(self.client.get("/health").json, {"status": "ok"})
        response = self.client.get("/")
        self.assertIn(b"Interview Studio", response.data)
        self.assertIn("default-src 'self'", response.headers["Content-Security-Policy"])

    def test_create_project_and_assumptions(self):
        path = self.new_project()
        response = self.client.get(path)
        assumptions = response.json["assumptions"]
        self.assertEqual(len(assumptions), 7)
        self.assertIn("Bakery owners", assumptions[0]["statement"])
        self.assertEqual(response.json["board"]["statuses"], {"Untested": 7})

        target = path + "/assumptions"
        added = self.client.post(target, json={"category": "problem", "statement": "Independent bakeries face delays."})
        self.assertEqual(added.status_code, 201)
        item = f'{target}/{added.json["id"]}'
        edit = self.client.patch(item, json={"category": "severity", "statement": "Orders are cancelled."})
        self.assertEqual(edit.status_code, 200)
        self.assertEqual(self.client.get(path).json["assumptions"][-1]["statement"], "Orders are cancelled.")
        self.assertEqual(self.client.delete(item, json={}).status_code, 200)
        self.assertEqual(len(self.client.get(path).json["assumptions"]), 7)

    def test_interview_capture_and_source(self):
        path = self.new_project()
        iid = self.save(path, "<script>alert(1)</script>", BAKERY)
        result = self.client.get(f"{path}/interviews/{iid}").json
        self.assertEqual(result["interview"]["transcript"], BAKERY)
        self.assertEqual(result["interview"]["duration"], 65)
        self.assertTrue(result["findings"])
        for item in result["findings"]:
            if item["excerpt"]:
                self.assertIn(item["excerpt"], BAKERY)
            self.assertTrue(item["followup"])

    def test_demo_uses_engine_and_second_load_is_idempotent(self):
        sample = next(project for project in self.client.get("/api/projects").json if project["demo"])
        path = f'/api/projects/{sample["id"]}'
        initial = self.client.get(path).json
        self.assertEqual(len(initial["interviews"]), 1)
        first = self.client.post(path + "/demo", json={})
        second = self.client.post(path + "/demo", json={})
        self.assertEqual(first.status_code, 201)
        self.assertEqual(first.json, second.json)
        after = self.client.get(path).json
        self.assertEqual(len(after["interviews"]), 2)
        self.assertEqual(after["board"], board(after["assumptions"], after["interviews"]))
        self.assertGreater(after["board"]["coverage"], initial["board"]["coverage"])

    def test_coach_grounds_answers_and_handles_unknown_intents(self):
        path = self.new_project()
        first = self.save(path, "Flour feedback", BAKERY)
        second = self.save(path, "Flour purchase", BAKERY_BEHAVIOUR)

        def ask(question, interview_id):
            return self.client.post(path + "/coach", json=dict(question=question, interview_id=interview_id)).json["answer"]

        self.assertIn("Don't you think", ask("Did I ask any leading questions?", first))
        self.assertIn("I paid $42 for another delivery.", ask("Will customers pay?", second))
        self.assertIn("insufficient evidence", ask("Will customers pay?", first))
        self.assertIn("Flour feedback", ask("What changed between the first and second interviews?", second))
        self.assertIn("I can review", ask("What is the capital of Japan?", second))

    def test_coach_acknowledges_concrete_wait_and_asks_about_frequency(self):
        sample = next(p for p in self.client.get("/api/projects").json if p["demo"])
        path = f'/api/projects/{sample["id"]}'
        experience = "Yesterday I had to wait forty-five minutes, but I didn’t call anyone."
        consequence = "I missed two classes."
        iid = self.save(path, "Campus interview", (
            f"Founder: What happened yesterday?\nCustomer: {experience}\n"
            f"Customer: {consequence}\nCustomer: {consequence}"
        ))
        answer = self.client.post(path + "/coach", json={
            "question": "What did I miss in this interview?", "interview_id": iid,
        }).json["answer"]
        self.assertIn("specific wait time and missing class", answer)
        self.assertIn("How many times did this happen last week?", answer)
        self.assertEqual(answer.count("?"), 1)
        self.assertNotIn(consequence, answer)
        analysis = self.client.get(f"{path}/interviews/{iid}").json
        evidence = [item["excerpt"] for items in analysis["evidence"].values() for item in items]
        self.assertIn("Yesterday I had to wait forty-five minutes", evidence)
        self.assertIn(consequence, evidence)

    def test_coach_keeps_payment_example_short_and_unique(self):
        path = self.new_project()
        paid = "I paid $42 for another delivery."
        iid = self.save(path, "Payment interview", f"Customer: {paid}\nCustomer: {paid}")
        self.client.post(path + "/assumptions", json={
            "category": "payment", "statement": "Customers have already paid for delivery.",
        })
        response = self.client.post(path + "/coach", json={
            "question": "What evidence do I have that customers will pay?", "interview_id": iid,
        })
        self.assertEqual(response.json["answer"].count(paid), 1)
        self.assertIn("What made it worth paying?", response.json["answer"])

    def test_empty_invalid_and_cross_project_inputs(self):
        self.assertEqual(self.client.post("/api/projects", json={}).status_code, 400)
        self.assertEqual(self.client.post("/api/projects", json=[]).status_code, 400)
        self.assertEqual(self.client.post("/api/projects", data="garbage").status_code, 415)
        self.assertEqual(self.client.post("/api/projects", json=self.project,
                                          headers={"Origin": "https://example.com"}).status_code, 403)
        self.assertEqual(self.client.get("/api/projects", headers={"Host": "example.com"}).status_code, 400)
        path = self.new_project()
        interviews = path + "/interviews"
        self.assertEqual(self.client.post(interviews, json={"title": "Empty", "transcript": "  "}).status_code, 400)
        self.assertEqual(self.client.post(interviews, json={"title": "Lone line", "transcript": "No labels"}).status_code, 400)
        self.assertEqual(self.client.post(interviews, json=dict(title="Bad duration", transcript=BAKERY, duration=True)).status_code, 400)
        self.assertEqual(self.client.post(path + "/assumptions", json=dict(category="bad", statement="x")).status_code, 400)
        interview = self.save(path, "Existing interview", BAKERY)
        other = self.new_project()
        self.assertEqual(self.client.get(f"{other}/interviews/{interview}").status_code, 404)
        self.assertEqual(self.client.post(other + "/coach", json=dict(question="What next?", interview_id=interview)).status_code, 400)

    def test_delete_interview_and_cascade_project(self):
        path = self.new_project()
        iid = self.save(path, "Delete this one", BAKERY)
        self.assertEqual(self.client.delete(f"{path}/interviews/{iid}", json={}).status_code, 200)
        self.assertEqual(self.client.get(f"{path}/interviews/{iid}").status_code, 404)
        self.assertEqual(self.client.get(path).json["interviews"], [])
        self.save(path, "Cascade this one", BAKERY_BEHAVIOUR)
        self.assertEqual(self.client.delete(path, json={}).status_code, 200)
        self.assertEqual(self.client.get(path).status_code, 404)
        with sqlite3.connect(self.database) as db:
            pid = int(path.rsplit("/", 1)[-1])
            for table in ("assumptions", "interviews"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table} WHERE project_id = ?", (pid,)).fetchone()[0], 0)


class AnalysisTests(unittest.TestCase):
    assumptions = [
        {"id": 1, "category": "severity", "statement": "Delays have consequences."},
        {"id": 2, "category": "payment", "statement": "Customers already pay for a workaround."},
        {"id": 3, "category": "authority", "statement": "Customers can approve purchases."},
    ]

    def test_leading_hypothetical_and_observed(self):
        weak = analyse(BAKERY, self.assumptions)
        strong = analyse(BAKERY_BEHAVIOUR, self.assumptions)
        categories = {item["category"] for item in weak["findings"]}
        self.assertIn("Leading question", categories)
        self.assertIn("Hypothetical question", categories)
        self.assertIn("Missed follow-up opportunity", categories)
        self.assertEqual(weak["evidence"][2], [])
        self.assertEqual(strong["evidence"][2], [{"direction": "support", "excerpt": "I paid $42 for another delivery."}])
        self.assertTrue(strong["evidence"][3])

    def test_contradiction_and_negative_feedback(self):
        result = analyse(CLINIC, self.assumptions)
        self.assertEqual({item["direction"] for item in result["evidence"][1]}, {"support", "contradict"})
        categories = {item["category"] for item in result["findings"]}
        self.assertIn("Potential contradiction", categories)
        self.assertIn("Potential confirmation bias", categories)
        self.assertEqual(result["evidence"][2][0]["direction"], "contradict")

    def test_short_hypothetical_answer_is_not_frequency_evidence(self):
        assumption = {"id": 1, "category": "frequency", "statement": "The issue recurs."}
        hypothetical = analyse("Founder: Would you use it daily?\nCustomer: Every day.", [assumption])
        self.assertEqual(hypothetical["evidence"][1], [])
        past = analyse("Founder: Would you describe what happened last week?\nCustomer: It happened twice.", [assumption])
        self.assertTrue(past["evidence"][1])
        self.assertNotIn("Hypothetical question", {item["category"] for item in past["findings"]})

    def test_waiting_evidence_requires_an_actual_wait(self):
        assumption = self.assumptions[0]
        for value in ("I would wait 30 minutes.", "I spent 30 minutes reading.", "I didn’t wait 30 minutes."):
            with self.subTest(value=value):
                self.assertEqual(analyse(f"Customer: {value}", [assumption])["evidence"][1], [])
        actual = "I spent an hour waiting for the bus."
        self.assertEqual(analyse(f"Customer: {actual}", [assumption])["evidence"][1],
                         [{"direction": "support", "excerpt": actual}])

    def test_aggregation_and_counts(self):
        interviews = [
            dict(id=1, title="Bakery", transcript=BAKERY_BEHAVIOUR + "\nCustomer: I paid $42 for another delivery."),
            dict(id=2, title="Clinic", transcript=CLINIC),
        ]
        first = board(self.assumptions, interviews[:1])
        self.assertEqual(first["coverage"], 67)
        self.assertEqual(first["cards"][1]["interview_count"], 1)
        self.assertEqual(len(first["cards"][1]["excerpts"]), 1)
        combined = board(self.assumptions, interviews)
        self.assertEqual(combined["coverage"], 100)
        self.assertEqual(combined["cards"][1]["interview_count"], 2)
        self.assertEqual(combined["cards"][1]["status"], "Mixed evidence")
        self.assertEqual(board([], interviews)["coverage"], 0)
        self.assertEqual(board(self.assumptions, [])["statuses"], {"Untested": 3})


if __name__ == "__main__":
    unittest.main()
