import unittest
from deploy.jjc.reconcile import allocate, service
from src.services.jx3.jjc_account_runtime import slots


class Pools(unittest.TestCase):
    def test_growth(self):
        nodes = list("abcdef")
        pairs = {}
        for count in (2, 3, 1, 0):
            keys = ["%02d" % (i+1) for i in range(count)]
            pairs = allocate(keys, nodes, pairs)
            self.assertEqual(len(pairs), count)
            self.assertEqual(len({n for p in pairs.values() for n in p}), 2*count)
            self.assertEqual(len({w for k in keys for w in slots(k)}), 4*count)
            if count:
                self.assertEqual(pairs["01"], ["a","b"])

    def test_exhaustion(self):
        self.assertEqual(allocate(["01","02"],list("abcde"),{"01":["a","b"]},{"d","e"}),
                         {"01":["a","b"],"02":["d","e"]})
        self.assertEqual(allocate(["01","02"], list("abc"), {"02":["a","b"]}), {"02":["a","b"]})
        with self.assertRaises(ValueError):
            service("../bad")

    def test_local_only(self):
        svc = service("01")
        self.assertIn("127.0.0.1", svc["environment"]["https_proxy"])
        self.assertNotIn("ports", svc)
        self.assertNotIn("privileged", svc)
