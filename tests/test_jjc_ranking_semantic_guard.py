"""Deterministic ranking -> refresh races; no network, Mongo or inherited suites."""
import asyncio
from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from bson import ObjectId

from src.infra.tuilan_kungfu_client import KungfuQueryError
from src.services.jx3.jjc_kungfu_policy import KungfuPolicy, make_scope
from src.services.jx3.jjc_kungfu_refresh import JjcKungfuRefreshService
from src.services.jx3.jjc_ranking import JjcRankingService
from tests.test_jjc_kungfu_classifier import indicator, metric


NOW = 2_000_000_000.0
SCOPE = make_scope("semantic-season", int(NOW - 30 * 86400))
OBSERVED = datetime(2030, 1, 1, tzinfo=timezone.utc)
LOCATORS = ("server", "name", "zone", "game_role_id", "role_id", "global_id", "global_role_id")


def role(index):
    return {"_id": ObjectId(), "identity_key": "global_id:%s" % (90000 + index),
            "server": "server-a", "name": "role-%s" % index, "zone": "zone-a",
            "game_role_id": str(10000 + index), "role_id": str(10000 + index),
            "global_id": str(90000 + index), "global_role_id": "SK01-role-%s" % index,
            "role_info_source": "indicator",
            "global_role_id_refresh_source": "indicator_replay_verified",
            "global_role_id_refreshed_at": OBSERVED, "updated_at": OBSERVED,
            "profile_observed_at": NOW - 100, "role_info_updated_at": NOW - 100,
            "role_info_observed_match_time": int(NOW - 100)}


def publication(age=1, version=1):
    return {**SCOPE, "name": "冰心诀", "kungfu_id": 10081, "source": "indicator",
            "requested_at": NOW - age - 1, "verified_at": NOW - age,
            "publish_version": version, "win_sample_count": 0}


class MemoryIdentities:
    """Stateful storage boundary: snapshots are copies, publications are conditional."""
    def __init__(self, documents):
        self.order = [item["_id"] for item in documents]
        self.rows = {item["_id"]: deepcopy(item) for item in documents}
        self.before_read = None
        self.reads = Counter()
        self.published = []

    async def resolve_ranking_identities_batch(self, players):
        if len(players) != len(self.order):
            raise AssertionError("fixture ranking lost positions")
        return [deepcopy(self.rows[key]) for key in self.order]

    async def get_by_id(self, identity_id):
        self.reads[identity_id] += 1
        if self.before_read is not None:
            await self.before_read(identity_id)
        return deepcopy(self.rows.get(identity_id))

    async def publish_jjc_kungfu_if_newer(self, identity_id, expected, generation, result, **kwargs):
        current = self.rows.get(identity_id)
        if current is None:
            return False
        for key in LOCATORS:
            if (key in current) != (key in expected):
                return False
            if key in expected and (type(current[key]) is not type(expected[key]) or current[key] != expected[key]):
                return False
        old = current.get("jjc_kungfu")
        if old is not None and old["publish_version"] >= generation:
            return False
        current["jjc_kungfu"] = deepcopy(result)
        self.published.append((identity_id, generation))
        return True


class MemoryQueue:
    """Faithful lease/counter state, without pretending to prove Mongo atomicity."""
    def __init__(self, documents):
        self.rows = {doc["_id"]: {
            "_id": doc["_id"], "scope": deepcopy(SCOPE), "status": "pending",
            "generation": doc.get("jjc_kungfu", {}).get("publish_version", 0),
            "lease_token": None, "lease_expires_at": None, "next_run_at": NOW + 1000,
            "active_until": NOW + 1000, "consecutive_failures": 0, "last_error_code": None,
        } for doc in documents}
        self.foreground_claims = []
        self.background_claims = []
        self.background_order = []
        self.completed = []
        self.registrations = []

    async def register(self, identities, scope, now, track_seconds=172800):
        self.registrations.append(tuple(doc["_id"] for doc in identities))
        for identity in identities:
            row = self.rows[identity["_id"]]
            if row["scope"] != scope:
                raise AssertionError("old ranking migrated queue scope")
            row["active_until"] = max(row["active_until"], now + track_seconds)

    def schedule_background(self, identity_id):
        self.rows[identity_id]["next_run_at"] = NOW
        self.background_order.append(identity_id)

    def _reserve(self, identity_id, scope, now, lease_seconds):
        row = self.rows[identity_id]
        if row["scope"] != scope:
            return None
        row.update(status="running", generation=row["generation"] + 1,
                   lease_token="lease-%s" % (row["generation"] + 1),
                   lease_expires_at=now + lease_seconds)
        return deepcopy(row)

    async def claim_identity(self, identity_id, scope, now, lease_seconds=90):
        self.foreground_claims.append(identity_id)
        return self._reserve(identity_id, scope, now, lease_seconds)

    async def claim(self, scope, now, lease_seconds=90):
        while self.background_order:
            identity_id = self.background_order.pop(0)
            row = self.rows[identity_id]
            if row["status"] == "pending" and row["next_run_at"] <= now and row["active_until"] > now:
                self.background_claims.append(identity_id)
                return self._reserve(identity_id, scope, now, lease_seconds)
        return None

    async def recover_expired(self, now):
        return 0

    async def get_by_id(self, identity_id):
        return deepcopy(self.rows.get(identity_id))

    async def complete(self, task, now, next_run_at, error_code=None):
        row = self.rows[task["_id"]]
        if (row["status"] != "running" or row["generation"] != task["generation"]
                or row["scope"] != task["scope"] or row["lease_token"] != task["lease_token"]
                or row["lease_expires_at"] <= now):
            return False
        row.update(status="pending", lease_token=None, lease_expires_at=None,
                   next_run_at=next_run_at, last_error_code=error_code,
                   consecutive_failures=row["consecutive_failures"] + 1 if error_code else 0)
        self.completed.append((task["_id"], task["generation"], error_code))
        return True


class ObservedLock(asyncio.Lock):
    def __init__(self):
        super().__init__()
        self.waiting = asyncio.Event()

    async def acquire(self):
        if self.locked():
            self.waiting.set()
        return await super().acquire()


class RankingSemanticGuardTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        for patcher in [
            patch("src.services.jx3.jjc_ranking.time.time", return_value=NOW),
            patch("src.services.jx3.jjc_ranking.cfg.JJC_RANKING_KUNGFU_CACHE_ENABLED", 1),
            patch("src.services.jx3.jjc_ranking.cfg.JJC_KUNGFU_REFRESH_ENABLED", 1),
            patch("src.services.jx3.jjc_ranking.cfg.JJC_RANKING_VERIFIED_IDENTITY_ENABLED", 1),
            patch("src.services.jx3.jjc_ranking.cfg.JJC_RANKING_LOCAL_KUNGFU_FALLBACK_ENABLED", 1),
            patch("src.services.jx3.jjc_ranking.cfg.JJC_RANKING_LOCAL_WIN_EQUIPMENT_ENABLED", 0),
            patch("src.services.jx3.jjc_ranking.JjcSyncRepo", return_value=SimpleNamespace()),
            patch.object(JjcRankingService, "_should_enqueue_ranking_member_immediately", return_value=False),
            patch("src.services.jx3.jjc_ranking.logger", Mock()),
            patch("src.services.jx3.jjc_kungfu_refresh.logger", Mock()),
        ]:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.configure()

    def configure(self, count=1, cached=0):
        documents = [role(index) for index in range(count)]
        for index in range(cached):
            documents[index]["jjc_kungfu"] = publication(age=1 if index % 2 == 0 else 150)
        self.original = deepcopy(documents)
        self.roles = MemoryIdentities(documents)
        self.queue = MemoryQueue(documents)
        self.policy = KungfuPolicy(SCOPE, refresh_seconds=100, max_stale_seconds=300, track_seconds=1000)
        self.policy_current = self.policy
        self.query_hook = None
        self.query_ids = []
        self.client = SimpleNamespace(attempt_timeout=25, query=self.query)
        self.refresh = JjcKungfuRefreshService(self.roles, self.queue, self.client,
            lambda: self.policy_current, {"bingxin": "冰心诀"}, clock=lambda: NOW)
        self.refresh._execution_lock = ObservedLock()
        self.ranking = JjcRankingService(
            arena_time_tag_url="", arena_ranking_url="", match_detail_url="",
            jjc_ranking_cache_duration=3600, kungfu_cache_duration=3600,
            current_season=SCOPE["season_id"], current_season_start="1970-01-01",
            kungfu_healer_list=[], kungfu_dps_list=["冰心诀"], kungfu_tank_list=[],
            kungfu_pinyin_to_chinese={"bingxin": "冰心诀"}, tuilan_request=Mock(
                side_effect=AssertionError("ranking used legacy HTTP")),
            identity_repo=self.roles, kungfu_refresh_repo=self.queue,
            kungfu_policy=lambda: self.policy_current, kungfu_query_service=self.refresh)
        self.board = {"data": [{"personInfo": {
            "server": doc["server"], "roleName": doc["name"], "zone": doc["zone"],
            "gameRoleId": doc["game_role_id"], "globalRoleId": doc["global_role_id"],
            "globalId": doc["global_id"]}, "score": 3000 - index}
            for index, doc in enumerate(documents)], "cache_time": NOW, "defaultWeek": 49}

    async def query(self, identity, scope):
        self.query_ids.append(identity["_id"])
        if self.query_hook is not None:
            await self.query_hook(identity)
        data = indicator(metric("bingxin", 20))
        data["role_info"] = {"role_id": identity["game_role_id"], "server": identity["server"],
            "zone": identity["zone"], "name": identity["name"], "global_role_id": identity["global_role_id"]}
        return {"indicator_data": data, "matches": [], "requested_at": NOW, "verified_at": NOW}

    async def statistics(self):
        result = await self.ranking.get_ranking_kungfu_data(deepcopy(self.board))
        self.assertNotIn("error", result, result)
        return result

    @staticmethod
    def members(result, range_name="top_50"):
        stats = result["kungfu_statistics"][range_name]
        rows = list(stats["unknown_members"])
        for lane in ("healer", "dps", "tank"):
            for grouped in stats[lane]["members"].values():
                rows.extend(grouped)
        return {item["rank"]: item for item in rows}

    async def blocked_query_mutation(self, mutate):
        entered, release = asyncio.Event(), asyncio.Event()
        async def blocked(identity):
            entered.set()
            await release.wait()
        self.query_hook = blocked
        pending = asyncio.create_task(self.statistics())
        try:
            await asyncio.wait_for(entered.wait(), 2)
            mutate(self.roles.rows[self.original[0]["_id"]])
        finally:
            release.set()
        return await asyncio.wait_for(pending, 3)

    async def test_five_observation_updates_during_live_query_keep_confirmed_result(self):
        changes = {"updated_at": OBSERVED + timedelta(seconds=1),
                   "profile_observed_at": NOW - 1, "role_info_updated_at": NOW - 1,
                   "role_info_observed_match_time": int(NOW - 1),
                   "global_role_id_refreshed_at": OBSERVED + timedelta(seconds=1)}
        for field, value in changes.items():
            with self.subTest(field=field):
                self.configure()
                result = await self.blocked_query_mutation(lambda doc: doc.update({field: value}))
                member = self.members(result)[1]
                self.assertEqual(member["kungfu_id"], 10081)
                self.assertEqual(member["kungfu_freshness"], "fresh")
                self.assertEqual(member["kungfu_acquisition"], "live")
                self.assertEqual(len(self.query_ids), 1)
                self.assertEqual(len(self.queue.foreground_claims), 1)
                self.assertEqual(member["kungfu_publish_version"], 1)

    async def test_real_binding_source_and_protection_changes_during_query_stop_adoption(self):
        changes = {"name": "changed-role", "global_id": "999999", "global_role_id": "SK01-changed",
                   "identity_key": "global_id:999999", "server": "changed-server",
                   "game_role_id": "999999", "role_info_source": "match_detail",
                   "global_role_id_refresh_source": "indicator", "global_role_id_refreshed_at": None}
        for field, value in changes.items():
            with self.subTest(field=field):
                self.configure()
                result = await self.blocked_query_mutation(lambda doc: doc.update({field: value}))
                member = self.members(result)[1]
                self.assertEqual(member["kungfu_freshness"], "unknown")
                self.assertEqual(member["kungfu_unknown_reason"], "identity_changed")
                self.assertEqual(len(self.query_ids), 1)

    async def test_lock_outside_read_waits_for_real_background_publication_then_uses_cache(self):
        identity_id = self.original[0]["_id"]
        entered, release = asyncio.Event(), asyncio.Event()
        first = True
        async def block_first_read(key):
            nonlocal first
            if first:
                first = False
                entered.set()
                await release.wait()
        self.roles.before_read = block_first_read
        pending = asyncio.create_task(self.statistics())
        try:
            await asyncio.wait_for(entered.wait(), 2)
            self.queue.schedule_background(identity_id)
            self.assertTrue(await self.refresh.run_once())
        finally:
            release.set()
        result = await asyncio.wait_for(pending, 3)
        member = self.members(result)[1]
        self.assertEqual(member["kungfu_acquisition"], "cache")
        self.assertEqual(member["kungfu_verified_at"], NOW)
        self.assertEqual(self.queue.foreground_claims, [])
        self.assertEqual(self.query_ids, [identity_id])
        self.assertEqual(self.queue.background_claims, [identity_id])
        self.assertIsNone(member.get("display_packet"))

    async def test_waiting_foreground_rechecks_cache_after_background_releases_execution_lock(self):
        identity_id = self.original[0]["_id"]
        entered, release = asyncio.Event(), asyncio.Event()
        async def block_background(identity):
            entered.set()
            await release.wait()
        self.query_hook = block_background
        self.queue.schedule_background(identity_id)
        background = asyncio.create_task(self.refresh.run_once())
        await asyncio.wait_for(entered.wait(), 2)
        pending = asyncio.create_task(self.statistics())
        try:
            await asyncio.wait_for(self.refresh._execution_lock.waiting.wait(), 2)
        finally:
            release.set()
        self.assertTrue(await background)
        member = self.members(await asyncio.wait_for(pending, 3))[1]
        self.assertEqual(member["kungfu_acquisition"], "cache")
        self.assertEqual(member["kungfu_publish_version"], 1)
        self.assertEqual(self.queue.foreground_claims, [])
        self.assertEqual(self.query_ids, [identity_id])
        self.assertEqual(len(self.queue.completed), 1)

    async def test_cache_disabled_and_compatibility_query_now_always_query_again(self):
        self.configure(cached=1)
        identity_id = self.original[0]["_id"]
        with patch("src.services.jx3.jjc_ranking.cfg.JJC_RANKING_KUNGFU_CACHE_ENABLED", 0):
            member = self.members(await self.statistics())[1]
        self.assertEqual(member["kungfu_acquisition"], "live")
        self.assertEqual(member["kungfu_publish_version"], 2)
        first = await self.refresh.query_now(await self.roles.get_by_id(identity_id))
        second = await self.refresh.query_now(await self.roles.get_by_id(identity_id))
        self.assertEqual((first["publish_version"], second["publish_version"]), (3, 4))
        self.assertEqual(self.query_ids, [identity_id] * 3)
        self.assertEqual(self.queue.foreground_claims, [identity_id] * 3)

    async def test_scope_change_while_waiting_stops_before_foreground_reservation(self):
        lock = self.refresh._execution_lock
        await lock.acquire()
        pending = asyncio.create_task(self.statistics())
        try:
            await asyncio.wait_for(lock.waiting.wait(), 2)
            self.policy_current = KungfuPolicy(make_scope("changed-season", SCOPE["season_start"]))
        finally:
            lock.release()
        member = self.members(await asyncio.wait_for(pending, 3))[1]
        self.assertEqual(member["kungfu_unknown_reason"], "scope_changed")
        self.assertEqual(self.queue.foreground_claims, [])
        self.assertEqual(self.query_ids, [])

    async def test_scope_change_during_outer_read_rejects_new_cache_before_query(self):
        entered, release = asyncio.Event(), asyncio.Event()
        async def block_read(key):
            entered.set()
            await release.wait()
        self.roles.before_read = block_read
        pending = asyncio.create_task(self.statistics())
        await asyncio.wait_for(entered.wait(), 2)
        self.roles.rows[self.original[0]["_id"]]["jjc_kungfu"] = publication()
        self.policy_current = KungfuPolicy(make_scope("changed-season", SCOPE["season_start"]))
        release.set()
        member = self.members(await asyncio.wait_for(pending, 3))[1]
        self.assertEqual(member["kungfu_unknown_reason"], "scope_changed")
        self.assertFalse(member["found"])
        self.assertEqual(self.queue.foreground_claims, [])
        self.assertEqual(self.query_ids, [])

    async def test_cancelling_outer_identity_read_has_no_query_or_reservation(self):
        entered = asyncio.Event()
        async def blocked(key):
            entered.set()
            await asyncio.Event().wait()
        self.roles.before_read = blocked
        pending = asyncio.create_task(self.statistics())
        await asyncio.wait_for(entered.wait(), 2)
        pending.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await pending
        self.assertEqual(self.queue.foreground_claims, [])
        self.assertEqual(self.query_ids, [])

    async def test_locked_cache_selection_is_not_replaced_by_newer_post_read_version(self):
        identity_id = self.original[0]["_id"]
        actual = self.refresh.query_now_outcome
        async def interleave(*args, **kwargs):
            self.roles.rows[identity_id]["jjc_kungfu"] = publication(version=7)
            selected = await actual(*args, **kwargs)
            self.assertEqual(selected["acquisition"], "cache")
            self.roles.rows[identity_id]["jjc_kungfu"] = publication(version=8)
            return selected
        with patch.object(self.refresh, "query_now_outcome", side_effect=interleave):
            member = self.members(await self.statistics())[1]
        self.assertEqual(member["kungfu_publish_version"], 7)
        self.assertEqual(member["kungfu_acquisition"], "cache")
        self.assertIsNone(member.get("display_packet"))
        self.assertEqual(self.queue.foreground_claims, [])
        self.assertEqual(self.query_ids, [])

    async def test_thousand_role_replay_preserves_rank_outcomes_counts_and_real_refresh_protocol(self):
        self.configure(count=1000, cached=422)
        background_ids = {doc["_id"] for doc in self.original[422:522]}
        conflict_ids = {doc["_id"] for doc in self.original[522:622]}
        live_ids = {doc["_id"] for doc in self.original[622:822]}
        failure_ids = {doc["_id"] for doc in self.original[822:]}
        staged = set()
        requested = asyncio.Queue()
        observations = asyncio.Queue()
        observation_count = 0
        async def before_read(identity_id):
            if identity_id in staged:
                return
            staged.add(identity_id)
            if identity_id in background_ids:
                release = asyncio.Event()
                await requested.put((identity_id, release))
                await release.wait()
            elif identity_id in conflict_ids:
                self.roles.rows[identity_id]["global_id"] = "1999999"
        self.roles.before_read = before_read
        async def update_observations():
            nonlocal observation_count
            while True:
                item = await observations.get()
                if item is None:
                    return
                identity_id, observed = item
                row = self.roles.rows[identity_id]
                row.update(updated_at=OBSERVED + timedelta(seconds=2), profile_observed_at=NOW,
                           role_info_updated_at=NOW, role_info_observed_match_time=int(NOW),
                           global_role_id_refreshed_at=OBSERVED + timedelta(seconds=2))
                observation_count += 1
                observed.set()
        async def replay_query(identity):
            identity_id = identity["_id"]
            if identity_id in failure_ids:
                raise KungfuQueryError("request_timeout")
            if identity_id in live_ids:
                observed = asyncio.Event()
                await observations.put((identity_id, observed))
                # An independent owner changes storage while this real query is in flight.
                await observed.wait()
        self.query_hook = replay_query
        observer = asyncio.create_task(update_observations())
        pending = asyncio.create_task(self.statistics())
        try:
            for _ in range(100):
                identity_id, release = await asyncio.wait_for(requested.get(), 5)
                try:
                    self.queue.schedule_background(identity_id)
                    self.assertTrue(await self.refresh.run_once())
                finally:
                    release.set()
            result = await asyncio.wait_for(pending, 20)
        finally:
            if not pending.done():
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)
            await observations.put(None)
            await observer
        members = self.members(result, "top_1000")
        self.assertEqual(sorted(members), list(range(1, 1001)))
        for index, original in enumerate(self.original):
            member = members[index + 1]
            with self.subTest(rank=index + 1):
                self.assertEqual(member["name"], original["name"])
                self.assertEqual(member["score"], 3000 - index)
                if index < 422:
                    self.assertEqual(member["kungfu_acquisition"], "cache")
                    self.assertEqual(member["kungfu_freshness"], "fresh" if index % 2 == 0 else "stale")
                elif index < 522:
                    self.assertEqual(member["kungfu_acquisition"], "cache")
                    self.assertEqual(member["kungfu_publish_version"], 1)
                elif index < 622:
                    self.assertEqual(member["kungfu_freshness"], "unknown")
                    self.assertEqual(member["kungfu_unknown_reason"], "identity_changed")
                elif index < 822:
                    self.assertEqual(member["kungfu_acquisition"], "live")
                    self.assertEqual(member["kungfu_freshness"], "fresh")
                    self.assertEqual(member["kungfu_publish_version"], 1)
                else:
                    self.assertEqual(member["kungfu_freshness"], "unknown")
                    self.assertEqual(member["kungfu_unknown_reason"], "request_timeout")
        counts = Counter(member["kungfu_freshness"] for member in members.values())
        self.assertEqual(counts, Counter(fresh=511, stale=211, unknown=278))
        self.assertEqual(sum(counts[key] for key in
            ("fresh", "stale", "local_history", "personal_history", "unknown")), 1000)
        cache = result["kungfu_statistics"]["top_1000"]["kungfu_cache"]
        self.assertEqual((cache["total"], cache["fresh"], cache["stale"], cache["unknown"]),
                         (1000, 511, 211, 278))
        self.assertAlmostEqual(cache["coverage"], 0.722)
        self.assertEqual(Counter(self.queue.background_claims), Counter({key: 1 for key in background_ids}))
        self.assertEqual(Counter(self.queue.foreground_claims),
                         Counter({key: 1 for key in live_ids | failure_ids}))
        self.assertEqual(Counter(self.query_ids),
                         Counter({key: 1 for key in background_ids | live_ids | failure_ids}))
        self.assertEqual(len(self.queue.completed), 478)
        self.assertEqual(len(self.roles.published), 300)
        self.assertEqual(observation_count, 200)
        self.assertEqual(len(result["ranking_kungfu_lines"]), 722)
        self.assertEqual(len(result["missing_kungfu_lines"]), 278)
        self.assertEqual(self.board["data"][522]["personInfo"]["globalId"], self.original[522]["global_id"])

