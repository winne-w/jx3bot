from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock

from tests.test_status_monitor_jobs_admin_notification import _FakeBot, _load_jobs


class StatusMonitorCheckNewsTests(unittest.TestCase):
    def test_check_news_pushes_version_and_maintenance_announcements_while_filtering_wuxue(self) -> None:
        bot = _FakeBot()
        module = _load_jobs(bots={"test": bot})
        module.set_bot_initialized(True)
        module.previous_news_ids = set()
        module.load_id_set = AsyncMock(return_value={"100"})
        module.save_id_set = AsyncMock(return_value=True)
        module.group_config_repo.load = AsyncMock(
            return_value={
                "1001": {"servers": "唯我独尊", "新闻推送": True},
                "1002": {"servers": "唯我独尊", "新闻推送": False},
            }
        )
        module.send_group_msg = AsyncMock()
        module.get_news_data = AsyncMock(
            return_value={
                "code": 200,
                "data": [
                    {
                        "id": "100",
                        "type": "公告",
                        "title": "12月7日使用战场协议对刷处罚公告",
                        "url": "https://jx3.xoyo.com/news/100",
                        "date": "2026-12-07",
                    },
                    {
                        "id": "101",
                        "type": "公告",
                        "title": "1.0.0.1234版本更新内容公告",
                        "url": "https://jx3.xoyo.com/news/101",
                        "date": "2026-12-08",
                    },
                    {
                        "id": "102",
                        "type": "公告",
                        "title": "12月8日例行维护公告",
                        "url": "https://jx3.xoyo.com/news/102",
                        "date": "2026-12-08",
                    },
                    {
                        "id": "103",
                        "type": "公告",
                        "title": "全门派武学调整公告",
                        "url": "https://jx3.xoyo.com/news/103",
                        "date": "2026-12-08",
                    },
                ],
            }
        )

        asyncio.run(module.check_news())

        self.assertEqual(module.send_group_msg.await_count, 2)
        sent_messages = [call.kwargs["message"] for call in module.send_group_msg.await_args_list]
        sent_groups = [call.kwargs["group_id"] for call in module.send_group_msg.await_args_list]
        self.assertEqual(sent_groups, [1001, 1001])
        self.assertTrue(any("1.0.0.1234版本更新内容公告" in msg for msg in sent_messages))
        self.assertTrue(any("12月8日例行维护公告" in msg for msg in sent_messages))
        self.assertFalse(any("武学调整" in msg for msg in sent_messages))
        module.save_id_set.assert_awaited_once_with({"100", "101", "102"}, "news_ids")

    def test_check_news_handles_none_title_safely(self) -> None:
        bot = _FakeBot()
        module = _load_jobs(bots={"test": bot})
        module.set_bot_initialized(True)
        module.previous_news_ids = {"100"}
        module.save_id_set = AsyncMock(return_value=True)
        module.group_config_repo.load = AsyncMock(
            return_value={"1001": {"servers": "唯我独尊", "新闻推送": True}}
        )
        module.send_group_msg = AsyncMock()
        module.get_news_data = AsyncMock(
            return_value={
                "code": 200,
                "data": [
                    {"id": "100", "type": "公告", "title": "旧公告", "url": "https://jx3.xoyo.com/100", "date": "2026-12-07"},
                    {"id": "104", "type": "公告", "title": None, "url": "https://jx3.xoyo.com/104", "date": "2026-12-08"},
                ],
            }
        )

        asyncio.run(module.check_news())

        self.assertEqual(module.send_group_msg.await_count, 1)
        module.save_id_set.assert_awaited_once_with({"100", "104"}, "news_ids")


if __name__ == "__main__":
    unittest.main()
