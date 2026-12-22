from __future__ import annotations

import hashlib
import os
import re
from typing import Optional

import aiofiles
import httpx

from config import IMAGE_CACHE_DIR

try:
    from nonebot import logger  # type: ignore
except Exception:  # pragma: no cover
    import logging

    logger = logging.getLogger(__name__)


_DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/58.0.3029.110 Safari/537.3"
    )
}


def _sanitize_tag(raw: Optional[str], content: bytes) -> str:
    if raw:
        cleaned = re.sub(r"[^A-Za-z0-9_-]+", "", raw.strip().strip('"'))
        if cleaned:
            return cleaned[:40]
    return hashlib.sha256(content).hexdigest()[:32]


async def fetch_image_bytes(url: str) -> tuple[Optional[bytes], Optional[str]]:
    """下载图片字节流，返回 (content, etag)。代理传输异常时回退为直连重试一次。"""
    if not url:
        logger.warning("未找到图片URL")
        return None, None

    async with httpx.AsyncClient(headers=_DEFAULT_HEADERS, verify=False, timeout=30.0) as client:
        try:
            image_response = await client.get(url)
        except httpx.TransportError as exc:
            # 容器代理与部分图片 CDN（如 static.nicemoe.cn / xoyocdn.com）TLS 握手不兼容，回退为直连重试一次
            logger.warning(f"图片经代理下载失败，改为直连重试: {type(exc).__name__} {exc}")
            image_response = None
    if image_response is None:
        async with httpx.AsyncClient(headers=_DEFAULT_HEADERS, verify=False, timeout=30.0, trust_env=False) as client:
            image_response = await client.get(url)
    if image_response.status_code != 200:
        logger.warning(f"无法下载图片，状态码：{image_response.status_code}")
        return None, None
    content = image_response.content
    if not content:
        return None, None
    headers = getattr(image_response, "headers", None)
    etag = headers.get("etag") if headers and hasattr(headers, "get") else None
    return content, etag


async def save_cached_card_image(
    server: str,
    role_name: str,
    content: bytes,
    *,
    tag: Optional[str] = None,
    cache_dir: Optional[str] = None,
) -> Optional[str]:
    """将下载到的名片图片写入本地缓存目录，用于后续兜底。"""
    if not content:
        return None
    target_dir = cache_dir if cache_dir is not None else IMAGE_CACHE_DIR
    file_tag = _sanitize_tag(tag, content)
    file_path = os.path.join(target_dir, f"{server}-{role_name}-{file_tag}.png")
    if os.path.exists(file_path) and os.path.getsize(file_path) > 0:
        return file_path
    os.makedirs(target_dir, exist_ok=True)
    async with aiofiles.open(file_path, "wb") as f:
        await f.write(content)
    logger.info("图片已下载并保存")
    return file_path


async def mp_image(url: str, name: str) -> Optional[bytes]:
    file_path = os.path.join(IMAGE_CACHE_DIR, f"{name}.png")
    if os.path.exists(file_path):
        try:
            async with aiofiles.open(file_path, "rb") as f:
                return await f.read()
        except Exception as exc:
            logger.warning(f"读取已缓存名片失败: {exc}")
            return None

    image_content, _ = await fetch_image_bytes(url)
    if not image_content:
        return None

    os.makedirs(IMAGE_CACHE_DIR, exist_ok=True)
    async with aiofiles.open(file_path, "wb") as f:
        await f.write(image_content)
    logger.info("图片已下载并保存")
    return image_content
