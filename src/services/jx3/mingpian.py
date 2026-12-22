from __future__ import annotations

import asyncio
import base64
import glob
import os
from typing import Any, Awaitable, Callable

import aiofiles

from config import IMAGE_CACHE_DIR
from src.infra.image_fetch import fetch_image_bytes, mp_image, save_cached_card_image

try:
    from nonebot import logger  # type: ignore
except Exception:  # pragma: no cover
    import logging

    logger = logging.getLogger(__name__)


EMPTY_RESULT_TEXT = "   查询结果为空：未获取到名片图片"
FETCH_FAILED_TEXT = "   名片查询失败，请稍后再试"


def extract_avatar_meta(items: dict[str, Any], *, server: str, role_name: str) -> tuple[str | None, str | None]:
    """
    从名片查询 API 响应中提取 (avatar_url, image_name)。
    """
    data = (items or {}).get("data") or {}
    avatar_url = data.get("showAvatar")
    show_hash = data.get("showHash")
    if not avatar_url or not show_hash:
        return None, None
    image_name = f"{server}-{role_name}-{show_hash}"
    return avatar_url, image_name


async def download_avatar_if_needed(avatar_url: str | None, image_name: str | None) -> bytes | None:
    if not avatar_url or not image_name:
        return None
    return await mp_image(url=avatar_url, name=image_name)


def decrypt_card_preset_url(encrypted_b64: str | None, *, key: str, iv: str) -> str | None:
    """使用 AES-CBC + PKCS7 解密推栏名片预设返回的 showCardPresetUrl。"""
    if not encrypted_b64 or not key or not iv:
        return None
    key_bytes = key.encode("utf-8")
    iv_bytes = iv.encode("utf-8")
    if len(key_bytes) not in (16, 24, 32) or len(iv_bytes) != 16:
        logger.warning("推栏名片 AES 密钥或 IV 长度无效")
        return None
    try:
        from cryptography.hazmat.primitives import padding
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    except ImportError:
        logger.warning("未安装 cryptography，跳过推栏名片 URL 解密")
        return None
    try:
        ciphertext = base64.b64decode(encrypted_b64)
        if not ciphertext or len(ciphertext) % 16 != 0:
            return None
        decryptor = Cipher(algorithms.AES(key_bytes), modes.CBC(iv_bytes)).decryptor()
        padded = decryptor.update(ciphertext) + decryptor.finalize()
        unpadder = padding.PKCS7(128).unpadder()
        url = (unpadder.update(padded) + unpadder.finalize()).decode("utf-8").strip()
    except Exception as exc:
        logger.warning(f"推栏名片 URL 解密失败: {type(exc).__name__} {exc}")
        return None
    if not (url.startswith("https://") or url.startswith("http://")):
        return None
    return url


async def _resolve_role_identity_for_card(
    *,
    server: str,
    role_name: str,
    role_meta_urls: tuple[str, ...],
    jx3api_get: Callable[..., Awaitable[dict[str, Any] | None]],
    token: str | None,
    ticket: str | None,
) -> tuple[str, str, str] | None:
    """通过 JX3API 获取 (role_id, zone, canonical_server)。"""
    for url in role_meta_urls:
        if not url:
            continue
        try:
            resp = await jx3api_get(url=url, server=server, name=role_name, token=token, ticket=ticket)
        except Exception as exc:
            logger.warning(f"查询角色基础信息失败: url={url} server={server} role={role_name} error={exc}")
            continue
        data = (resp or {}).get("data") if isinstance(resp, dict) else None
        if not isinstance(data, dict):
            continue
        role_id = str(data.get("roleId") or "").strip()
        zone = str(data.get("zoneName") or "").strip()
        canonical_server = str(data.get("serverName") or server).strip() or server
        if role_id and zone:
            return role_id, zone, canonical_server
    return None


async def fetch_tuilan_card_image(
    *,
    server: str,
    role_name: str,
    aes_key: str,
    aes_iv: str,
    role_meta_urls: tuple[str, ...],
    indicator_url: str,
    card_preset_url: str,
    jx3api_get: Callable[..., Awaitable[dict[str, Any] | None]],
    tuilan_post: Callable[[str, dict[str, Any]], Any],
    token: str | None,
    ticket: str | None,
    download_bytes: Callable[[str], Awaitable[tuple[bytes | None, str | None]]] = fetch_image_bytes,
    save_cache: Callable[..., Awaitable[str | None]] = save_cached_card_image,
) -> bytes | None:
    """通过推栏 /badge/get-role-card-preset 获取实时名片图片。未配置密钥或任意步骤失败时返回 None。"""
    if not aes_key or not aes_iv or not indicator_url or not card_preset_url:
        return None

    identity = await _resolve_role_identity_for_card(
        server=server,
        role_name=role_name,
        role_meta_urls=role_meta_urls,
        jx3api_get=jx3api_get,
        token=token,
        ticket=ticket,
    )
    if not identity:
        return None
    role_id, zone, canonical_server = identity

    try:
        indicator_resp = await asyncio.to_thread(
            tuilan_post,
            indicator_url,
            {"role_id": role_id, "zone": zone, "server": canonical_server},
        )
    except Exception as exc:
        logger.warning(f"推栏 role/indicator 请求异常: server={server} role={role_name} error={exc}")
        return None

    role_info = ((indicator_resp or {}).get("data") or {}).get("role_info") if isinstance(indicator_resp, dict) else None
    global_role_id = str((role_info or {}).get("global_role_id") or "").strip() if isinstance(role_info, dict) else ""
    if not global_role_id:
        return None

    try:
        preset_resp = await asyncio.to_thread(
            tuilan_post,
            card_preset_url,
            {
                "game_global_role_id": global_role_id,
                "game_role_id": role_id,
                "zone": zone,
                "server": canonical_server,
            },
        )
    except Exception as exc:
        logger.warning(f"推栏名片预设请求异常: server={server} role={role_name} error={exc}")
        return None

    if not isinstance(preset_resp, dict) or preset_resp.get("code") != 0:
        return None
    encrypted_url = ((preset_resp.get("data") or {}).get("showCardPresetUrl") or "").strip()
    image_url = decrypt_card_preset_url(encrypted_url, key=aes_key, iv=aes_iv)
    if not image_url:
        return None

    content, etag = await download_bytes(image_url)
    if not content:
        return None
    try:
        await save_cache(server, role_name, content, tag=etag)
    except Exception as exc:
        logger.warning(f"保存推栏名片缓存失败: server={server} role={role_name} error={exc}")
    return content


def _cached_avatar_files(server: str, role_name: str, cache_dir: str) -> list[str]:
    pattern = os.path.join(glob.escape(cache_dir), f"{glob.escape(server)}-{glob.escape(role_name)}-*.png")
    files = [path for path in glob.glob(pattern) if os.path.isfile(path) and os.path.getsize(path) > 0]
    files.sort(key=os.path.getmtime, reverse=True)
    return files


async def read_latest_cached_avatar(server: str, role_name: str, cache_dir: str = IMAGE_CACHE_DIR) -> bytes | None:
    """读取本地最近一次缓存的名片，仅作为接口不可用时的兜底。"""
    try:
        files = _cached_avatar_files(server, role_name, cache_dir)
    except Exception as exc:
        logger.warning(f"查找本地名片缓存失败: {exc}")
        return None
    for path in files:
        try:
            async with aiofiles.open(path, "rb") as f:
                content = await f.read()
        except Exception as exc:
            logger.warning(f"读取本地名片缓存失败: {path} {exc}")
            continue
        if content:
            return content
    return None


async def resolve_mingpian_image(
    *,
    server: str,
    role_name: str,
    fetch_card: Callable[[], Awaitable[dict[str, Any] | None]],
    error_types: tuple[type[BaseException], ...] = (),
    fetch_tuilan: Callable[[], Awaitable[bytes | None]] | None = None,
    download: Callable[[str | None, str | None], Awaitable[bytes | None]] = download_avatar_if_needed,
    read_cached: Callable[[str, str], Awaitable[bytes | None]] = read_latest_cached_avatar,
) -> tuple[bytes | None, str | None]:
    """
    获取名片图片，返回 (image_bytes, error_text)。

    优先级：
    1. 推栏名片预设接口（实时最新、不依赖 JX3API 收录）；
    2. JX3API card/record（以最新 showHash 为准，同 hash 复用缓存，变化则下载）；
    3. 本地最近一次缓存兜底。
    """
    if fetch_tuilan is not None:
        try:
            tuilan_img = await fetch_tuilan()
        except Exception as exc:
            logger.warning(f"推栏名片获取异常，回退 JX3API: server={server} role={role_name} error={exc}")
            tuilan_img = None
        if tuilan_img:
            return tuilan_img, None

    error_text: str | None = None
    items: dict[str, Any] | None = None
    try:
        items = await fetch_card()
    except error_types as exc:  # type: ignore[misc]
        error_text = getattr(exc, "message", None) or str(exc) or FETCH_FAILED_TEXT
    except Exception as exc:
        logger.warning(f"名片接口查询异常: server={server} role={role_name} error={exc}")
        error_text = FETCH_FAILED_TEXT

    if items is not None:
        avatar_url, image_name = extract_avatar_meta(items, server=server, role_name=role_name)
        if avatar_url and image_name:
            try:
                img = await download(avatar_url, image_name)
            except Exception as exc:
                logger.warning(f"名片图片下载异常: server={server} role={role_name} error={exc}")
                img = None
            if img:
                return img, None
            error_text = EMPTY_RESULT_TEXT
        else:
            error_text = EMPTY_RESULT_TEXT

    cached = await read_cached(server, role_name)
    if cached:
        logger.info(f"名片使用本地缓存兜底: server={server} role={role_name}")
        return cached, None
    return None, error_text or EMPTY_RESULT_TEXT
