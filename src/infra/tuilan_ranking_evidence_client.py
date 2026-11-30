"""Read-only, bounded transport for ranking identity evidence.

Only the three role/history/replay endpoints are allowed. Authentication failures
cool down this adapter without emitting messages or treating an ID as obsolete.
"""
import asyncio
from datetime import timezone
from email.utils import parsedate_to_datetime
import math
import time
from typing import Any, Dict, Optional

from src.infra.http_client import HttpClient
from src.utils.tuilan_request import build_tuilan_request


class RankingEvidenceError(RuntimeError):
    def __init__(self, code: str, retry_after: Optional[float] = None) -> None:
        self.code = code
        self.retry_after = retry_after
        super().__init__(code)


def ranking_retry_after_seconds(response: Dict[str, Any], *, wall_clock=time.time) -> float:
    """Normalize bounded Retry-After evidence; reject bool/nonfinite/invalid TTLs.

    Transport exposes either the raw header or parsed seconds. If both are
    valid, retain the later restriction. HTTP dates require the wall clock,
    independently of the adapter's monotonic cooldown clock.
    """
    delays = []
    for field in ("retry_after", "retry_after_seconds"):
        value = response.get(field)
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            continue
        if isinstance(value, str) and len(value) > 128:
            continue
        try:
            delay = float(value)
        except (TypeError, ValueError, OverflowError):
            if field != "retry_after" or not isinstance(value, str):
                continue
            try:
                date = parsedate_to_datetime(value)
                if date.tzinfo is None:
                    date = date.replace(tzinfo=timezone.utc)
                delay = date.timestamp() - wall_clock()
            except (TypeError, ValueError, OverflowError, OSError):
                continue
        if math.isfinite(delay) and delay > 0:
            delays.append(min(3600.0, max(1.0, delay)))
    return max(delays) if delays else 300.0


class TuilanRankingEvidenceClient:
    _ENDPOINTS = {
        "indicator": ("https://m.pvp.xoyo.com/role/indicator", {"role_id", "zone", "server"}),
        "history": ("https://m.pvp.xoyo.com/3c/mine/match/history", {"global_role_id", "size", "cursor"}),
        "replay": ("https://m.pvp.xoyo.com/3c/mine/match/replay", {"match_id"}),
    }

    def __init__(self, http_client: Any = None, *, clock=time.monotonic,
                 sleep=asyncio.sleep, interval: float = 2, timeout: float = 6,
                 wall_clock=time.time) -> None:
        self.http_client = http_client if http_client is not None else HttpClient(
            timeout=timeout, retries=0, verify=True)
        self.clock, self.sleep = clock, sleep
        self.wall_clock = wall_clock
        self.interval, self.timeout = interval, timeout
        self.cooldown_until = 0.0
        self._last_start: Optional[float] = None
        self._lock: Optional[asyncio.Lock] = None

    async def request(self, endpoint: str, params: Dict[str, Any]) -> Dict[str, Any]:
        if endpoint not in self._ENDPOINTS:
            raise RankingEvidenceError("invalid_endpoint")
        url, fields = self._ENDPOINTS[endpoint]
        if not isinstance(params, dict) or set(params) != fields:
            raise RankingEvidenceError("invalid_parameters")
        if self._lock is None:
            self._lock = asyncio.Lock()
        async with self._lock:
            if self.clock() < self.cooldown_until:
                raise RankingEvidenceError("upstream_cooldown", min(3600.0,
                    max(1.0, self.cooldown_until - self.clock())))
            if self._last_start is not None:
                wait = self.interval - (self.clock() - self._last_start)
                if wait > 0:
                    await self.sleep(wait)
            # Signing is delayed until a request can actually start; credentials
            # never enter error text, evidence documents or diagnostic logs.
            headers, body = build_tuilan_request(params)
            self._last_start = self.clock()
            try:
                response = await asyncio.wait_for(self.http_client.arequest_json(
                    "POST", url, headers=headers, content=body.encode("utf-8"),
                    timeout=self.timeout, verify=True), self.timeout)
            except asyncio.CancelledError:
                raise
            except asyncio.TimeoutError as exc:
                raise RankingEvidenceError("request_timeout") from exc
            except Exception as exc:
                raise RankingEvidenceError("request_failed") from exc
            if not isinstance(response, dict):
                raise RankingEvidenceError("invalid_response")
            statuses = [response.get(k) for k in ("status_code", "code", "http", "http_status")]
            if any(code in (401, 403, 429) for code in statuses):
                delay = ranking_retry_after_seconds(response, wall_clock=self.wall_clock) if 429 in statuses else 300
                self.cooldown_until = max(self.cooldown_until, self.clock() + delay)
            return response
