"""Optional real Mongo test, started on a private temporary Unix socket."""
import os
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote_plus

from pymongo import MongoClient

from src.services.jx3.tuilan_account_service import apply_roster, read_health, report


@unittest.skipUnless(os.getenv("JJC_TEST_MONGOD"), "set JJC_TEST_MONGOD to local mongod")
class MongoTests(unittest.TestCase):
    def test_revisions(self):
        import socket
        with tempfile.TemporaryDirectory() as path:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = str(sock.getsockname()[1])
            process = subprocess.Popen([os.environ["JJC_TEST_MONGOD"], "--dbpath", path,
                                        "--bind_ip", "127.0.0.1", "--port", port,
                                        "--unixSocketPrefix", path, "--logpath", path + "/log"])
            try:
                socket_path = path + "/mongodb-" + port + ".sock"
                with MongoClient("mongodb://" + quote_plus(socket_path),
                                 serverSelectionTimeoutMS=12000) as client:
                    self.exercise(client.test_roster)
            finally:
                process.terminate()
                process.wait(timeout=30)

    def exercise(self, db):
        def save(rev, ids, disabled=()):
            return apply_roster(db, {"revision": rev, "accounts": [
                {"id": key, "enabled": key not in disabled} for key in ids]})

        def race(_):
            try:
                return save(1, ["01", "02"], ["02"])
            except ValueError:
                return 0

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(race, range(4))), 1)
        save(2, ["01", "02", "03"], ["03"])
        save(3, ["01", "02", "03", "04"], ["04"])
        col = db.tuilan_rosters
        col.update_one({"_id": "main"}, {"$set": {"health.02": {
            "enabled": True, "status": "idle", "version": 1}}})
        old = col.find_one()
        self.assertTrue(report(col, "02", 1, "expired", 1, old))
        self.assertFalse(report(col, "02", 1, "online", 2, old))
        self.assertEqual(read_health(db)["accounts"][1]["status"], "expired")
        save(4, ["04", "02", "01", "03"], ["02"])
        self.assertFalse(report(col, "02", 1, "expired", 3, old))
        self.assertNotIn("02", col.find_one()["health"])
        view = read_health(db, heartbeat=True, allowed={"02", "01"})
        self.assertTrue(view["agent_online"])
        self.assertEqual([r["account"] for r in view["accounts"]], ["02", "01"])
        self.assertEqual(view["accounts"][0]["status"], "disabled")
        save(5, [])
        self.assertEqual(read_health(db)["accounts"], [])
