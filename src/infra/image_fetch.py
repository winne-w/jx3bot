from __future__ import annotations

import os
from typing import Optional

import aiofiles
import httpx

from config import IMAGE_CACHE_DIR

try:
    from nonebot import logger  # type: ignore
except Exception:  # pragma: no cover
    import logging

    logger = logging.getLogger(__name__)


async def mp_image(url: str, name: str) -> Optional[bytes]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/58.0.3029.110 Safari/537.3"
        )
    }

    file_path = os.path.join(IMAGE_CACHE_DIR, f"{name}.png")
    if os.path.exists(file_path):
        try:
            async with aiofiles.open(file_path, "rb") as f:
                return await f.read()
        except Exception as exc:
            logger.warning(f"读取已缓存名片失败: {exc}")
            return None

    if not url:
        logger.warning("未找到图片URL")
        return None

    async with httpx.AsyncClient(headers=headers, verify=False, timeout=30.0) as client:
        try:
            image_response = await client.get(url)
        except httpx.TransportError as exc:
            # 容器代理与部分图片 CDN（如 static.nicemoe.cn）TLS 握手不兼容，回退为直连重试一次
            logger.warning(f"图片经代理下载失败，改为直连重试: {type(exc).__name__} {exc}")
            image_response = None
    if image_response is None:
        async with httpx.AsyncClient(headers=headers, verify=False, timeout=30.0, trust_env=False) as client:
            image_response = await client.get(url)
    if image_response.status_code != 200:
        logger.warning(f"无法下载图片，状态码：{image_response.status_code}")
        return None
    image_content = image_response.content

    os.makedirs(IMAGE_CACHE_DIR, exist_ok=True)
    async with aiofiles.open(file_path, "wb") as f:
        await f.write(image_content)
    logger.info("图片已下载并保存")
    return image_content
