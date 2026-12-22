from __future__ import annotations

import base64
import os
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch

try:
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    _HAS_CRYPTOGRAPHY = True
except ImportError:  # pragma: no cover
    _HAS_CRYPTOGRAPHY = False

from src.infra import image_fetch
from src.services.jx3 import mingpian
from src.services.jx3.mingpian import (
    EMPTY_RESULT_TEXT,
    FETCH_FAILED_TEXT,
    decrypt_card_preset_url,
    fetch_tuilan_card_image,
    read_latest_cached_avatar,
    resolve_mingpian_image,
)

TEST_AES_KEY = "0123456789abcdef"
TEST_AES_IV = "fedcba9876543210"


def _encrypt_test_url(url: str, key: str = TEST_AES_KEY, iv: str = TEST_AES_IV) -> str:
    padder = padding.PKCS7(128).padder()
    padded = padder.update(url.encode("utf-8")) + padder.finalize()
    enc = Cipher(algorithms.AES(key.encode("utf-8")), modes.CBC(iv.encode("utf-8"))).encryptor()
    return base64.b64encode(enc.update(padded) + enc.finalize()).decode("ascii")


class FakeContextError(RuntimeError):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _card(show_hash: str = "newhash", url: str = "https://img.example/new.png") -> dict:
    return {"code": 200, "msg": "success", "data": {"showAvatar": url, "showHash": show_hash}}


@unittest.skipUnless(_HAS_CRYPTOGRAPHY, "cryptography not installed")
class DecryptCardPresetUrlTests(unittest.TestCase):
    def test_decrypts_valid_aes_cbc_url(self) -> None:
        raw_url = "https://cdn.example/123456_1.png?auth_key=abc"
        encrypted = _encrypt_test_url(raw_url)
        self.assertEqual(decrypt_card_preset_url(encrypted, key=TEST_AES_KEY, iv=TEST_AES_IV), raw_url)

    def test_rejects_missing_or_invalid_inputs(self) -> None:
        encrypted = _encrypt_test_url("https://cdn.example/a.png")
        self.assertIsNone(decrypt_card_preset_url("", key=TEST_AES_KEY, iv=TEST_AES_IV))
        self.assertIsNone(decrypt_card_preset_url(encrypted, key="", iv=TEST_AES_IV))
        self.assertIsNone(decrypt_card_preset_url(encrypted, key="short", iv=TEST_AES_IV))
        self.assertIsNone(decrypt_card_preset_url("not-base64!!!", key=TEST_AES_KEY, iv=TEST_AES_IV))
        self.assertIsNone(decrypt_card_preset_url(encrypted, key="wrongkeywrongkey", iv=TEST_AES_IV))
        non_url = _encrypt_test_url("ftp://not-http.example/a.png")
        self.assertIsNone(decrypt_card_preset_url(non_url, key=TEST_AES_KEY, iv=TEST_AES_IV))


@unittest.skipUnless(_HAS_CRYPTOGRAPHY, "cryptography not installed")
class FetchTuilanCardImageTests(unittest.IsolatedAsyncioTestCase):
    async def test_skips_when_key_not_configured(self) -> None:
        jx3api_get = AsyncMock()
        tuilan_post = Mock()
        result = await fetch_tuilan_card_image(
            server="唯我独尊", role_name="难见故人眉",
            aes_key="", aes_iv="",
            role_meta_urls=("https://www.jx3api.com/calcd/attribute",),
            indicator_url="https://m.pvp.xoyo.com/role/indicator",
            card_preset_url="https://m.pvp.xoyo.com/badge/get-role-card-preset",
            jx3api_get=jx3api_get, tuilan_post=tuilan_post, token="t", ticket="tk",
        )
        self.assertIsNone(result)
        jx3api_get.assert_not_awaited()
        tuilan_post.assert_not_called()

    async def test_happy_path_and_caches_with_etag(self) -> None:
        url = "https://cdn.example/342273571692848686_1.png?auth_key=xyz"
        encrypted = _encrypt_test_url(url)
        jx3api_get = AsyncMock(return_value={
            "code": 200,
            "data": {"roleId": "12690990", "zoneName": "电信区", "serverName": "唯我独尊"},
        })

        def fake_tuilan(endpoint: str, params: dict) -> dict:
            if endpoint.endswith("/role/indicator"):
                return {"code": 0, "data": {"role_info": {"global_role_id": "SK01-TEST"}}}
            if endpoint.endswith("/badge/get-role-card-preset"):
                self.assertEqual(params["game_global_role_id"], "SK01-TEST")
                self.assertEqual(params["game_role_id"], "12690990")
                return {"code": 0, "data": {"showCardPresetUrl": encrypted}}
            raise AssertionError(f"unexpected endpoint {endpoint}")

        download_bytes = AsyncMock(return_value=(b"\x89PNGdata", '"etag1234"'))
        save_cache = AsyncMock(return_value="/tmp/cache.png")

        result = await fetch_tuilan_card_image(
            server="唯我独尊", role_name="难见故人眉",
            aes_key=TEST_AES_KEY, aes_iv=TEST_AES_IV,
            role_meta_urls=("https://www.jx3api.com/calcd/attribute", "https://www.jx3api.com/arena/recent"),
            indicator_url="https://m.pvp.xoyo.com/role/indicator",
            card_preset_url="https://m.pvp.xoyo.com/badge/get-role-card-preset",
            jx3api_get=jx3api_get, tuilan_post=fake_tuilan, token="t", ticket="tk",
            download_bytes=download_bytes, save_cache=save_cache,
        )

        self.assertEqual(result, b"\x89PNGdata")
        download_bytes.assert_awaited_once_with(url)
        save_cache.assert_awaited_once_with("唯我独尊", "难见故人眉", b"\x89PNGdata", tag='"etag1234"')

    async def test_falls_back_to_second_role_meta_url(self) -> None:
        url = "https://cdn.example/card.png?auth_key=1"
        encrypted = _encrypt_test_url(url)
        jx3api_get = AsyncMock(side_effect=[
            {"code": 404, "error": "upstream_error"},
            {"code": 200, "data": {"roleId": "99", "zoneName": "电信区", "serverName": "唯我独尊"}},
        ])
        tuilan_post = Mock(side_effect=[
            {"code": 0, "data": {"role_info": {"global_role_id": "SK01-99"}}},
            {"code": 0, "data": {"showCardPresetUrl": encrypted}},
        ])
        result = await fetch_tuilan_card_image(
            server="唯我独尊", role_name="测试角色",
            aes_key=TEST_AES_KEY, aes_iv=TEST_AES_IV,
            role_meta_urls=("https://www.jx3api.com/calcd/attribute", "https://www.jx3api.com/arena/recent"),
            indicator_url="https://m.pvp.xoyo.com/role/indicator",
            card_preset_url="https://m.pvp.xoyo.com/badge/get-role-card-preset",
            jx3api_get=jx3api_get, tuilan_post=tuilan_post, token="t", ticket="tk",
            download_bytes=AsyncMock(return_value=(b"png", None)),
            save_cache=AsyncMock(return_value=None),
        )
        self.assertEqual(result, b"png")
        self.assertEqual(jx3api_get.await_count, 2)


class ResolveMingpianImageTests(unittest.IsolatedAsyncioTestCase):
    async def test_prefers_tuilan_when_available(self) -> None:
        fetch_tuilan = AsyncMock(return_value=b"tuilan-image")
        fetch_card = AsyncMock(return_value=_card())
        download = AsyncMock(return_value=b"jx3api-image")
        read_cached = AsyncMock(return_value=b"old-image")

        img, err = await resolve_mingpian_image(
            server="唯我独尊", role_name="难见故人眉",
            fetch_tuilan=fetch_tuilan, fetch_card=fetch_card,
            download=download, read_cached=read_cached,
        )
        self.assertEqual(img, b"tuilan-image")
        self.assertIsNone(err)
        fetch_card.assert_not_awaited()
        read_cached.assert_not_awaited()

    async def test_tuilan_failure_falls_back_to_jx3api(self) -> None:
        fetch_tuilan = AsyncMock(side_effect=RuntimeError("tuilan down"))
        fetch_card = AsyncMock(return_value=_card())
        download = AsyncMock(return_value=b"jx3api-image")

        img, err = await resolve_mingpian_image(
            server="梦江南", role_name="冽弦",
            fetch_tuilan=fetch_tuilan, fetch_card=fetch_card,
            download=download, read_cached=AsyncMock(return_value=b"old"),
        )
        self.assertEqual(img, b"jx3api-image")
        self.assertIsNone(err)
        fetch_card.assert_awaited_once()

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
        response = type("Resp", (), {"status_code": 200, "content": b"fresh", "headers": {}})()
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
                client.get = AsyncMock(return_value=type("Resp", (), {"status_code": 200, "content": b"direct", "headers": {"etag": '"e1"'}})())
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

    async def test_save_cached_card_image_writes_sanitized_etag(self) -> None:
        path = await image_fetch.save_cached_card_image("唯我独尊", "难见故人眉", b"png-bytes", tag='"abc-123"', cache_dir=self.dir)
        self.assertIsNotNone(path)
        self.assertTrue(path.endswith("唯我独尊-难见故人眉-abc-123.png"))
        self.assertEqual(await read_latest_cached_avatar("唯我独尊", "难见故人眉", self.dir), b"png-bytes")


class HandlerTests(unittest.IsolatedAsyncioTestCase):
    async def test_handler_prefers_tuilan_then_falls_back_to_jx3api(self) -> None:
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
                patch.object(handler, "fetch_tuilan_card_image", AsyncMock(return_value=b"tuilan-png")), \
                patch.object(handler, "fetch_jx3api_or_raise", AsyncMock(return_value=_card())) as jx3_mock, \
                patch.object(handler, "send_image", AsyncMock()) as send_image, \
                patch.object(handler, "send_text", AsyncMock()) as send_text:
            await matcher.cb(object(), object(), ("冽弦", None, None))

        send_image.assert_awaited_once()
        self.assertEqual(send_image.await_args.args[2], b"tuilan-png")
        jx3_mock.assert_not_awaited()
        send_text.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
