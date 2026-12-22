from __future__ import annotations

import glob
import os
from typing import Any, Awaitable, Callable

import aiofiles

from config import IMAGE_CACHE_DIR
from src.infra.image_fetch import mp_image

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
    download: Callable[[str | None, str | None], Awaitable[bytes | None]] = download_avatar_if_needed,
    read_cached: Callable[[str, str], Awaitable[bytes | None]] = read_latest_cached_avatar,
) -> tuple[bytes | None, str | None]:
    """
    获取名片图片，返回 (image_bytes, error_text)。

    每次先查询接口获取最新 showHash：同 hash 已缓存则直接复用文件，hash 变化则下载新图。
    仅当接口失败、未返回名片或下载失败时，才回退到本地最近一次缓存的名片。
    """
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
