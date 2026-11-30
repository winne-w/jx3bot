"""Read-only, bounded transport for ranking identity evidence.

Only the three role/history/replay endpoints are allowed. Authentication failures
cool down this adapter without emitting messages or treating an ID as obsolete.
"""
import asyncio
import time
from typing import Any, Dict, Optional

from src.infra.http_client import HttpClient
from src.utils.tuilan_request import build_tuilan_request


class RankingEvidenceError(RuntimeError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class TuilanRankingEvidenceClient:
    _ENDPOINTS = {
        "indicator": ("https://m.pvp.xoyo.com/role/indicator", {"role_id", "zone", "server"}),
        "history": ("https://m.pvp.xoyo.com/3c/mine/match/history", {"global_role_id", "size", "cursor"}),
        "replay": ("https://m.pvp.xoyo.com/3c/mine/match/replay", {"match_id"}),
    }

    def __init__(self, http_client: Any = None, *, clock=time.monotonic,
                 sleep=asyncio.sleep, interval: float = 2, timeout: float = 6) -> None:
        self.http_client = http_client if http_client is not None else HttpClient(
            timeout=timeout, retries=0, verify=True)
        self.clock, self.sleep = clock, sleep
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
                raise RankingEvidenceError("upstream_cooldown")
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
            if response.get("status_code") in (401, 403, 429) or response.get("code") in (401, 403, 429):
                self.cooldown_until = self.clock() + 300
            return response
