from __future__ import annotations

import os
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch

from src.infra import image_fetch
from src.services.jx3 import mingpian
from src.services.jx3.mingpian import (
    EMPTY_RESULT_TEXT,
    FETCH_FAILED_TEXT,
    read_latest_cached_avatar,
    resolve_mingpian_image,
)


class FakeContextError(RuntimeError):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _card(show_hash: str = "newhash", url: str = "https://img.example/new.png") -> dict:
    return {"code": 200, "msg": "success", "data": {"showAvatar": url, "showHash": show_hash}}


class ResolveMingpianImageTests(unittest.IsolatedAsyncioTestCase):
    async def test_always_queries_api_even_when_old_cache_exists(self) -> None:
        fetch = AsyncMock(return_value=_card())
        download = AsyncMock(return_value=b"new-image")
        read_cached = AsyncMock(return_value=b"old-image")

        img, err = await resolve_mingpian_image(
            server="梦江南", role_name="冽弦", fetch_card=fetch, download=download, read_cached=read_cached,
        )

        self.assertEqual(img, b"new-image")
        self.assertIsNone(err)
        fetch.assert_awaited_once()
        download.assert_awaited_once_with("https://img.example/new.png", "梦江南-冽弦-newhash")
        read_cached.assert_not_awaited()

    async def test_api_business_error_falls_back_to_cache(self) -> None:
        fetch = AsyncMock(side_effect=FakeContextError("接口限流"))
        read_cached = AsyncMock(return_value=b"old-image")

        img, err = await resolve_mingpian_image(
            server="梦江南", role_name="冽弦", fetch_card=fetch,
            error_types=(FakeContextError,), download=AsyncMock(), read_cached=read_cached,
        )

        self.assertEqual(img, b"old-image")
        self.assertIsNone(err)

    async def test_api_error_without_cache_returns_api_message(self) -> None:
        img, err = await resolve_mingpian_image(
            server="梦江南", role_name="冽弦", fetch_card=AsyncMock(side_effect=FakeContextError("角色不存在")),
            error_types=(FakeContextError,), download=AsyncMock(), read_cached=AsyncMock(return_value=None),
        )
        self.assertIsNone(img)
        self.assertEqual(err, "角色不存在")

    async def test_unexpected_exception_without_cache(self) -> None:
        img, err = await resolve_mingpian_image(
            server="s", role_name="r", fetch_card=AsyncMock(side_effect=TimeoutError()),
            download=AsyncMock(), read_cached=AsyncMock(return_value=None),
        )
        self.assertIsNone(img)
        self.assertEqual(err, FETCH_FAILED_TEXT)

    async def test_download_failure_falls_back_to_cache(self) -> None:
        img, err = await resolve_mingpian_image(
            server="s", role_name="r", fetch_card=AsyncMock(return_value=_card()),
            download=AsyncMock(side_effect=OSError("network")), read_cached=AsyncMock(return_value=b"old"),
        )
        self.assertEqual(img, b"old")
        self.assertIsNone(err)

    async def test_missing_card_without_cache_returns_empty_text(self) -> None:
        img, err = await resolve_mingpian_image(
            server="s", role_name="r", fetch_card=AsyncMock(return_value={"msg": "success", "data": {}}),
            download=AsyncMock(), read_cached=AsyncMock(return_value=None),
        )
        self.assertIsNone(img)
        self.assertEqual(err, EMPTY_RESULT_TEXT)


class CacheFileTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _write(self, name: str, content: bytes, mtime: float) -> str:
        path = os.path.join(self.dir, name)
        with open(path, "wb") as f:
            f.write(content)
        os.utime(path, (mtime, mtime))
        return path

    async def test_read_latest_cached_avatar_picks_newest_non_empty(self) -> None:
        now = time.time()
        self._write("梦江南-冽弦-old.png", b"old", now - 100)
        self._write("梦江南-冽弦-new.png", b"new", now - 10)
        self._write("梦江南-冽弦-empty.png", b"", now)
        self._write("梦江南-别人-x.png", b"other", now + 10)

        self.assertEqual(await read_latest_cached_avatar("梦江南", "冽弦", self.dir), b"new")
        self.assertIsNone(await read_latest_cached_avatar("梦江南", "不存在", self.dir))

    async def test_role_name_with_glob_chars_is_escaped(self) -> None:
        now = time.time()
        self._write("s-a[b]-h.png", b"bracket", now)
        self._write("s-ab-h.png", b"plain", now + 5)
        self.assertEqual(await read_latest_cached_avatar("s", "a[b]", self.dir), b"bracket")

    async def test_new_hash_downloads_and_same_hash_reuses_file(self) -> None:
        self._write("s-r-oldhash.png", b"old", time.time() - 100)
        response = type("Resp", (), {"status_code": 200, "content": b"fresh"})()
        client = AsyncMock()
        client.get = AsyncMock(return_value=response)
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=False)

        with patch.object(image_fetch, "IMAGE_CACHE_DIR", self.dir), \
                patch.object(image_fetch.httpx, "AsyncClient", return_value=client):
            img, err = await resolve_mingpian_image(
                server="s", role_name="r", fetch_card=AsyncMock(return_value=_card("newhash")),
                read_cached=AsyncMock(return_value=b"old"),
            )
            self.assertEqual(img, b"fresh")
            self.assertIsNone(err)
            self.assertTrue(os.path.exists(os.path.join(self.dir, "s-r-newhash.png")))

            img2, _ = await resolve_mingpian_image(
                server="s", role_name="r", fetch_card=AsyncMock(return_value=_card("newhash")),
                read_cached=AsyncMock(return_value=b"old"),
            )
            self.assertEqual(img2, b"fresh")
            client.get.assert_awaited_once()

    async def test_proxy_transport_error_retries_direct(self) -> None:
        def make_client(**kwargs):
            client = AsyncMock()
            if kwargs.get("trust_env") is False:
                client.get = AsyncMock(return_value=type("Resp", (), {"status_code": 200, "content": b"direct"})())
            else:
                client.get = AsyncMock(side_effect=image_fetch.httpx.ConnectError("EOF"))
            client.__aenter__ = AsyncMock(return_value=client)
            client.__aexit__ = AsyncMock(return_value=False)
            return client

        with patch.object(image_fetch, "IMAGE_CACHE_DIR", self.dir), \
                patch.object(image_fetch.httpx, "AsyncClient", side_effect=make_client) as factory:
            content = await image_fetch.mp_image("https://static.example/a.png", "s-r-h")

        self.assertEqual(content, b"direct")
        self.assertEqual(factory.call_count, 2)
        self.assertTrue(os.path.exists(os.path.join(self.dir, "s-r-h.png")))


class HandlerTests(unittest.IsolatedAsyncioTestCase):
    async def test_handler_sends_fresh_image(self) -> None:
        from src.plugins.jx3bot_handlers import mingpian as handler

        class Matcher:
            def handle(self):
                def deco(cb):
                    self.cb = cb
                    return cb
                return deco

        matcher = Matcher()
        handler.register(matcher)
        with patch.object(handler, "resolve_server_and_name", AsyncMock(return_value=("梦江南", "冽弦"))), \
                patch.object(handler, "get_group_id", return_value=1), \
                patch.object(handler, "fetch_jx3api_or_raise", AsyncMock(return_value=_card())), \
                patch.object(mingpian, "read_latest_cached_avatar", AsyncMock(return_value=b"old")), \
                patch.object(mingpian, "mp_image", AsyncMock(return_value=b"new")), \
                patch.object(handler, "send_image", AsyncMock()) as send_image, \
                patch.object(handler, "send_text", AsyncMock()) as send_text:
            await matcher.cb(object(), object(), ("冽弦", None, None))

        send_image.assert_awaited_once()
        self.assertEqual(send_image.await_args.args[2], b"new")
        send_text.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
