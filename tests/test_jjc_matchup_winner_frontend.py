"""Actual Chromium interactions for matchup winner filters; all HTTP is local fixtures."""

import asyncio
from copy import deepcopy
import json
from pathlib import Path
import unittest
from urllib.parse import urlencode, urlparse

from playwright.async_api import async_playwright


ROOT = Path(__file__).resolve().parents[1]
BASE = "http://matchup.test/jx3/jjc-matchups.html"
QUERY = {
    "start_time": 1700000000, "end_time": 1700086400,
    "score_min": 0, "score_max": 1000000,
    "team_a_kungfu_ids": 10001,
}
META = {
    "kungfus": [{"id": 10001, "name": "测试心法", "category": "dps", "icon_id": 10001}],
    "time_presets": [1, 3, 7, 14], "page_sizes": [20, 50, 100],
    "limits": {"max_days": 14, "score_min": 0, "score_max": 1000000,
               "max_team_kungfus": 3, "max_page": 100000},
}


def result_for(payload):
    side = payload.get("winner_side", "all")
    count = 21
    a_wins = count if side != "b" else 0
    team_a_won = side != "b"
    player = {"role_name": "合成角色", "server": "合成服", "kungfu_id": 10001,
              "kungfu": "测试心法", "game_score": 1000}
    item = {
        "match_id": 1, "match_time": 1700000300, "map": "合成地图", "duration": 60,
        "team1": {"won": team_a_won, "players": [deepcopy(player) for _ in range(3)], "score_avg": 1000},
        "team2": {"won": not team_a_won, "players": [deepcopy(player) for _ in range(3)], "score_avg": 1000},
        "matched_orientations": ["forward"],
    }
    offset = (payload["page"] - 1) * payload["page_size"]
    items = []
    for index in range(offset, min(count, offset + payload["page_size"])):
        row = deepcopy(item)
        row["match_id"] = index + 1
        items.append(row)
    return {
        "normalized_filters": deepcopy(payload),
        "statistics": {"match_count": count, "orientation_sample_count": count,
                       "bidirectional_match_count": 0, "team_a_wins": a_wins,
                       "team_b_wins": count - a_wins,
                       "team_a_win_rate": 100 if a_wins else 0,
                       "team_b_win_rate": 0 if a_wins else 100, "missing_score_match_count": 0},
        "items": items, "page": payload["page"], "page_size": payload["page_size"],
        "total": count, "has_more": offset + payload["page_size"] < count,
    }


class MatchupWinnerBrowserTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.playwright = await async_playwright().start()
        self.addAsyncCleanup(self.playwright.stop)
        self.browser = await self.playwright.chromium.launch(headless=True)
        self.addAsyncCleanup(self.browser.close)
        self.page = await self.browser.new_page(viewport={"width": 390, "height": 844})
        self.requests = []
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.held = None
        self.release = asyncio.Event()
        self.responded = asyncio.Event()
        self.mutate_result = None

        async def route(request_route):
            path = urlparse(request_route.request.url).path
            if path.endswith("jjc-matchups.html"):
                await request_route.fulfill(body=(ROOT / "public/jjc-matchups.html").read_text(), content_type="text/html")
            elif path.endswith("/meta"):
                await self.json_response(request_route, META)
            elif path.endswith("/search"):
                payload = request_route.request.post_data_json
                self.requests.append(payload)
                result = result_for(payload)
                if self.mutate_result:
                    self.mutate_result(result)
                if self.held is not None and payload["winner_side"] == self.held:
                    await self.release.wait()
                    await self.json_response(request_route, result)
                    self.responded.set()
                else:
                    await self.json_response(request_route, result)
            elif path.endswith(".css"):
                css = ROOT / "public" / Path(path).name
                await request_route.fulfill(body=css.read_text() if css.exists() else "", content_type="text/css")
            elif path.endswith(".js"):
                # Common navigation/announcement code is outside this feature's scope.
                await request_route.fulfill(body="", content_type="application/javascript")
            else:
                await request_route.fulfill(body="", content_type="image/png")

        await self.page.route("**/*", route)

    async def json_response(self, route, result):
        await route.fulfill(body=json.dumps({"status_code": 0, "status_msg": "success", "data": result}),
                            content_type="application/json")

    async def open(self, **overrides):
        query = {**QUERY, **overrides}
        query = {key: value for key, value in query.items() if value is not None}
        await self.page.goto(BASE + "?" + urlencode(query))
        await self.page.wait_for_function("document.querySelector('#team-a-picker-trigger').disabled === false")

    async def done(self):
        await self.page.wait_for_function("document.querySelector('#filter-message').textContent === '查询完成。'")

    async def test_url_restore_pagination_and_mobile_control(self):
        await self.open(winner_side="a", page=2)
        await self.done()
        self.assertEqual(await self.page.locator("#winner-side").input_value(), "a")
        self.assertEqual(self.requests[-1]["winner_side"], "a")
        self.assertEqual(self.requests[-1]["page"], 2)
        self.assertIn("winner_side=a", self.page.url)
        self.assertIn("仅统计配置 A 获胜", await self.page.locator("#statistics-scope").inner_text())
        await self.page.locator("#previous-page").click()
        await self.done()
        self.assertEqual(self.requests[-1]["page"], 1)
        self.assertEqual(self.requests[-1]["winner_side"], "a")
        box = await self.page.locator("#winner-side").bounding_box()
        self.assertGreater(box["width"], 100)
        self.assertLessEqual(box["x"] + box["width"], 390)
        self.assertEqual(self.errors, [])

    async def test_change_resets_page_statistics_and_swap_follows_lineup_then_reset(self):
        await self.open(winner_side="a", page=2)
        await self.done()
        await self.page.locator("#winner-side").select_option("b")
        self.assertEqual(await self.page.locator("#stat-match-count").inner_text(), "—")
        self.assertTrue(await self.page.locator("#pager").is_hidden())
        await self.page.locator("#submit-search").click()
        await self.done()
        self.assertEqual(self.requests[-1]["page"], 1)
        self.assertEqual(self.requests[-1]["winner_side"], "b")
        await self.page.locator("#swap-teams").click()
        await self.done()
        self.assertEqual(self.requests[-1]["winner_side"], "a")
        self.assertEqual(self.requests[-1]["team_a_kungfu_ids"], [])
        self.assertEqual(self.requests[-1]["team_b_kungfu_ids"], [10001])
        self.assertEqual(await self.page.locator("#winner-side").input_value(), "a")
        await self.page.locator("#reset-filters").click()
        self.assertEqual(await self.page.locator("#winner-side").input_value(), "all")
        self.assertTrue(await self.page.locator("#submit-search").is_disabled())
        self.assertEqual(await self.page.locator("#stat-match-count").inner_text(), "—")
        self.assertEqual(self.errors, [])

    async def test_no_heart_method_prompts_and_adding_then_removing_enables_validation(self):
        await self.open(winner_side="a", team_a_kungfu_ids=None)
        self.assertTrue(await self.page.locator("#submit-search").is_disabled())
        self.assertIn("请先选择至少一侧心法", await self.page.locator("#filter-message").inner_text())
        self.assertEqual(len(self.requests), 0)
        await self.page.locator("#team-b-picker-trigger").click()
        await self.page.locator('#team-b-picker-menu [data-picker-id="10001"]').click()
        self.assertFalse(await self.page.locator("#submit-search").is_disabled())
        await self.page.locator("#submit-search").click()
        await self.done()
        self.assertEqual(self.requests[-1]["team_a_kungfu_ids"], [])
        self.assertEqual(self.requests[-1]["team_b_kungfu_ids"], [10001])
        await self.page.locator("#team-b-tags .tag-remove").click()
        self.assertTrue(await self.page.locator("#submit-search").is_disabled())
        self.assertEqual(self.errors, [])

    async def test_old_link_defaults_all_and_legacy_all_response_is_accepted(self):
        self.mutate_result = lambda result: result["normalized_filters"].pop("winner_side")
        await self.open()
        await self.done()
        self.assertEqual(self.requests[-1]["winner_side"], "all")
        self.assertEqual(await self.page.locator("#winner-side").input_value(), "all")

    async def test_non_all_response_requires_echo_and_correct_winner(self):
        for mutate in (
            lambda result: result["normalized_filters"].pop("winner_side"),
            lambda result: result["normalized_filters"].update(winner_side="bad"),
            lambda result: result["items"][0]["team1"].update(won=False),
        ):
            self.mutate_result = mutate
            await self.open(winner_side="a")
            await self.page.wait_for_function("document.querySelector('#filter-message').textContent.includes('统计响应格式异常')")
            self.assertEqual(await self.page.locator("#stat-match-count").inner_text(), "—")
            self.assertEqual(await self.page.locator("#match-list").locator(".match-card").count(), 0)

    async def test_late_old_winner_response_cannot_replace_new_condition(self):
        self.held = "a"
        await self.open(winner_side="a")
        await self.page.wait_for_function("document.querySelector('#filter-message').textContent === '正在查询对局…'")
        await self.page.locator("#winner-side").select_option("b")
        await self.page.locator("#submit-search").click()
        await self.done()
        self.assertEqual(await self.page.locator("#stat-team-b").inner_text(), "100%")
        self.release.set()
        await asyncio.wait_for(self.responded.wait(), timeout=5)
        await self.page.wait_for_function("document.querySelector('#winner-side').value === 'b'")
        self.assertIn("winner_side=b", self.page.url)
        self.assertEqual(await self.page.locator("#stat-team-b").inner_text(), "100%")
        self.assertIn("配置 B 获胜", await self.page.locator("#statistics-scope").inner_text())
        self.assertEqual(self.errors, [])

    async def test_swap_clears_old_winner_results_while_new_request_is_delayed(self):
        await self.open(winner_side="a")
        await self.done()
        self.assertEqual(await self.page.locator("#stat-team-a").inner_text(), "100%")
        self.held = "b"
        await self.page.locator("#swap-teams").click()
        await self.page.wait_for_function("document.querySelector('#filter-message').textContent === '正在查询对局…'")
        self.assertEqual(await self.page.locator("#winner-side").input_value(), "b")
        self.assertEqual(await self.page.locator("#stat-team-a").inner_text(), "—")
        self.assertEqual(await self.page.locator("#stat-match-count").inner_text(), "—")
        self.assertEqual(await self.page.locator("#match-list").locator(".match-card").count(), 0)
        self.assertTrue(await self.page.locator("#pager").is_hidden())
        self.release.set()
        await self.done()
        self.assertEqual(await self.page.locator("#stat-team-b").inner_text(), "100%")
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
