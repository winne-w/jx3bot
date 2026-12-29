import unittest
from unittest.mock import MagicMock

from src.services.jx3.tuilan_account_service import apply_roster, read_health, report


class RosterTests(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock()
        self.col = self.db.tuilan_rosters
        self.col.update_one.return_value.matched_count = 1
        self.col.find_one.return_value = None
        self.db.jjc_sync_state.find_one.return_value = None
        self.db.tuilan_accounts.find.return_value = []
        self.db.tuilan_agent_health.find_one.return_value = None

    def save(self, ids, revision=1):
        data = {"revision": revision, "accounts": [{"id": key} for key in ids]}
        apply_roster(self.db, data)
        self.col.find_one.return_value = self.col.update_one.call_args.args[1]["$set"]

    def test_sizes_and_order(self):
        for size in range(6):
            self.setUp()
            keys = ["%02d" % n for n in range(size, 0, -1)]
            self.save(keys)
            rows = read_health(self.db)["accounts"]
            self.assertEqual([row["account"] for row in rows], keys)
            self.assertTrue(all(row["status"] == "disabled" for row in rows))

    def test_expansion(self):
        for revision in range(1, 4):
            self.save(["01", "02", "03", "04"][:revision+1], revision)
        self.save(["04", "01", "03"], 4)
        with self.assertRaises(ValueError):
            self.save(["02"], 5)
        self.assertEqual(read_health(self.db, allowed={"04"})["accounts"],
                         [{"account": "04", "status": "disabled"}])

    def test_invalid(self):
        for ids in (["01", "01"], [".."], ["1"], ["01\n"], [2], ["０１"]):
            with self.assertRaises(ValueError):
                self.save(ids)
        for data in ({"revision": 2, "accounts": []},
                     {"revision": True, "accounts": []},
                     {"revision": 1, "accounts": [{"id": "01", "enabled": "false"}]},
                     {"revision": 1, "accounts": [{"id": "02", "token": "fake"}]}):
            with self.assertRaises(ValueError):
                apply_roster(self.db, data)
        self.col.update_one.assert_not_called()

    def test_write_race(self):
        self.save(["01"])
        self.col.update_one.return_value.matched_count = 0
        with self.assertRaises(ValueError):
            self.save(["01", "02"], 2)
        self.assertEqual(self.col.update_one.call_args.args[0], {"_id": "main", "revision": 1})

    def test_disabled(self):
        self.save(["04"])
        with self.assertRaises(ValueError):
            report(self.db.tuilan_accounts, "04", 2, "online", 4,
                   roster=self.col.find_one.return_value)
        self.db.tuilan_accounts.update_one.assert_not_called()
