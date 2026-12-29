import copy
import unittest
from unittest.mock import AsyncMock, Mock

from tests.test_jjc_ranking_identity_recovery import identity_fixture, indicator_fixture
from src.services.jx3.role_identity_recovery import recover_query_ids

OLD = "SK01-ABCDEF-" + "A" * 26
NEW = "SK01-BCDEFG-" + "B" * 26


def packets():
    role = dict(identity_fixture(), global_role_id=OLD, identity_level="global_id")
    indicator = indicator_fixture(global_role_id=NEW)
    history = {"code": 0, "data": [
        dict(match_id=i, start_time=100+i, pvp_type=3, total_mmr=2000+i)
        for i in (3, 2, 1)]}
    player = dict(global_role_id="123456", role_id=200, role_name="target·server-a")
    replay = {"code": 0, "data": {"match_id": 3, "players": [player] + [
        dict(global_role_id=str(i), role_id=i) for i in range(1, 6)]}}
    return role, indicator, history, replay


class Rotation(unittest.IsolatedAsyncioTestCase):
    async def probe(self, mutate=None, **kw):
        role, indicator, history, replay = packets()
        second, final = copy.deepcopy(history), copy.deepcopy(indicator)
        if mutate:
            mutate(second["data"], replay["data"], final["data"]["role_info"])
        repo = Mock(load_sk01_replay=AsyncMock(return_value=None))
        repo.replace_sk01_if_unchanged = AsyncMock(return_value=dict(role, global_role_id=NEW))
        indicators, histories = iter((indicator, final)), iter((history, second))

        async def fetch_indicator(**kwargs):
            return next(indicators)

        async def fetch_history(**kwargs):
            return next(histories)

        async def fetch_replay(**kwargs):
            return replay

        result = await recover_query_ids(
            role, identity_repo=repo, candidates=[], publish=True, sk01_season_start=100,
            indicator_fetcher=fetch_indicator, history_fetcher=fetch_history,
            replay_fetcher=fetch_replay, **kw)
        self.assertEqual(repo.replace_sk01_if_unchanged.await_count, int(not mutate and not kw))
        return result

    async def test_rotation(self):
        result = await self.probe()
        self.assertEqual((result["status"], result["logical_calls"]), ("recovered", 5))

    async def test_reject(self):
        for mutate in (
            lambda h,r,i: h.pop(),
            lambda h,r,i: h[0].update(total_mmr=0),
            lambda h,r,i: h[1].update(match_id=3),
            lambda h,r,i: h[2].update(start_time=99),
            lambda h,r,i: h[0].update(pvp_type=2),
            lambda h,r,i: r.update(match_id=4),
            lambda h,r,i: r["players"][0].update(global_role_id="9"),
            lambda h,r,i: r["players"][0].update(role_name="another"),
            lambda h,r,i: r["players"][1].update(role_id=200),
            lambda h,r,i: i.update(global_role_id=OLD),
            lambda h,r,i: i.update(roleId=True),
            lambda h,r,i: i.update(name="other"),
        ):
            with self.subTest(case=mutate.__code__.co_firstlineno):
                await self.probe(mutate)
        await self.probe(max_logical_calls=4)
        await self.probe(deadline_seconds=0)
        expired = await self.probe(foreground_deadline=0.0)
        self.assertEqual((expired["reason"], expired["logical_calls"]), ("deadline", 0))
