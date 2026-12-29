import os
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.routers.tuilan_accounts import router


class MonitorApiTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(router)
        self.client = TestClient(app)
        self.key = "test-only-" * 5
        self.headers = {"Authorization": "Bearer " + self.key}
        self.path = "/api/jjc/accounts"
        env = patch.dict(os.environ, JJC_HEALTH_KEY=self.key)
        env.start()
        self.addCleanup(env.stop)

    def test_disabled(self):
        with patch.dict(os.environ, JJC_HEALTH_KEY=""):
            self.assertEqual(self.client.get(self.path + "/status").status_code, 404)

    def test_rejected(self):
        for path in ("/heartbeat", "/status"):
            call = self.client.post if path == "/heartbeat" else self.client.get
            self.assertEqual(call(self.path + path).status_code, 401)
            self.assertEqual(call(self.path + path, headers={"Authorization": "Bearer wrong"}).status_code, 401)

    @patch("pymongo.MongoClient")
    def test_no_secret_or_mutation(self, client):
        db = client.return_value.__enter__.return_value.get_default_database.return_value
        db.tuilan_rosters.find_one.return_value = None
        db.jjc_sync_state.find_one.return_value = {"paused": True, "reason": "403 hidden"}
        db.tuilan_accounts.find.return_value = []
        db.jjc_sync_workers.count_documents.return_value = 4
        db.tuilan_agent_health.find_one.return_value = None
        result = self.client.get(self.path + "/status", headers=self.headers)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertNotIn("hidden", result.text)
        db.tuilan_agent_health.update_one.assert_not_called()
        self.client.post(self.path + "/heartbeat", headers=self.headers, json={"enabled": True})
        db.tuilan_agent_health.update_one.assert_called_once()
        db.tuilan_accounts.update_one.assert_not_called()
        db.jjc_sync_state.update_one.assert_not_called()
        client.side_effect = RuntimeError("hidden")
        result = self.client.get(self.path + "/status", headers=self.headers)
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("hidden", result.text)
