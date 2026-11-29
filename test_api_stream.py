"""HTTP behavior for progress, completion, validation and failed upstream requests."""
import json
import unittest
from unittest.mock import patch

from app import create_app
from agent_runtime import ModelError
from engine import bootstrap


class StreamAPITests(unittest.TestCase):
    def setUp(self):
        self.client = create_app().test_client()
        self.body = {"state": bootstrap()["state"], "mode": "model",
                     "model": {"base_url": "https://example.com/v1", "model": "test", "api_key": "stream-unit-only"}}

    def events(self, response):
        return [json.loads(line) for line in response.data.decode().splitlines() if line]

    def test_real_progress_order_and_terminal_result(self):
        def run(state, config, reviewer_config=None, event_callback=None):
            event_callback({"stage": "advisor", "label": "购物顾问", "summary": "正在生成", "attempt": 1})
            event_callback({"stage": "reviewer", "label": "独立质检", "summary": "正在审查", "attempt": 1})
            return {"advisor": {"answer": "客户回答"}, "quality": {"status": "passed"}}
        with patch("app.run_agent", side_effect=run):
            response = self.client.post("/api/analyze/stream", json=self.body)
            rows = self.events(response)
        self.assertEqual(response.status_code, 200)
        self.assertIn("application/x-ndjson", response.content_type)
        self.assertEqual([r.get("stage") for r in rows[:-1]], ["advisor", "reviewer"])
        self.assertEqual(rows[-1]["type"], "result")
        self.assertEqual(rows[-1]["report"]["quality"]["status"], "passed")
        self.assertNotIn("stream-unit-only", response.data.decode())
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_failure_has_no_success_event(self):
        with patch("app.run_agent", side_effect=ModelError("模型连接失败")):
            rows = self.events(self.client.post("/api/analyze/stream", json=self.body))
        self.assertEqual(rows, [{"type": "error", "error": "模型连接失败"}])

    def test_invalid_input_rejected_before_external_call(self):
        self.body["model"]["api_key"] = ""
        with patch("app.run_agent", side_effect=AssertionError("must not call upstream")):
            self.assertEqual(self.client.post("/api/analyze/stream", json=self.body).status_code, 400)
        self.assertEqual(self.client.post("/api/analyze/stream", json=self.body,
                                        headers={"Origin": "https://unrelated.example"}).status_code, 403)

    def test_rule_demo_is_explicit_and_does_not_call_model(self):
        with patch("app.run_agent", side_effect=AssertionError("demo must not call model")):
            rows = self.events(self.client.post("/api/analyze/stream", json={"state": self.body["state"], "mode": "demo"}))
        self.assertEqual(rows[0]["stage"], "rules")
        self.assertEqual(rows[-1]["report"]["mode"], "demo")
        self.assertNotIn("quality", rows[-1]["report"])


if __name__ == "__main__":
    unittest.main()
