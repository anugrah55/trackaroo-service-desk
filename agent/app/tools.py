"""Client for the dealership mock tools: slow (1-3 s) and failing ~15% of the time with 503.

Every call retries 503/timeouts with jittered backoff inside a shared deadline.
create_ticket always carries an Idempotency-Key, so retrying after a 503 that happened
*after* the ticket was saved replays the stored ticket instead of creating a duplicate.
"""
from __future__ import annotations

import asyncio
import os
import random
import time

import httpx

BASE = os.getenv("MOCK_TOOLS_URL", "http://localhost:8081").rstrip("/")
RETRYABLE = {502, 503, 504}


class ToolError(Exception):
    pass


class Tools:
    def __init__(self, deadline: float, stats: dict):
        self.deadline = deadline  # time.monotonic() value we must finish by
        self.stats = stats        # shared per-thread counters for the cockpit
        self.client = httpx.AsyncClient(base_url=BASE, timeout=10.0)

    async def close(self):
        await self.client.aclose()

    async def _call(self, method: str, path: str, **kw) -> httpx.Response:
        attempt = 0
        while True:
            attempt += 1
            left = self.deadline - time.monotonic()
            if left < 2:
                raise ToolError(f"{path}: out of time")
            self.stats["tool_calls"] = self.stats.get("tool_calls", 0) + 1
            try:
                r = await self.client.request(method, path, timeout=min(10.0, left - 1), **kw)
                if r.status_code not in RETRYABLE:
                    return r
                self.stats["tool_retries"] = self.stats.get("tool_retries", 0) + 1
            except httpx.TransportError:
                self.stats["tool_retries"] = self.stats.get("tool_retries", 0) + 1
            wait = min(4.0, 0.4 * 2 ** (attempt - 1)) * (0.5 + random.random())
            if time.monotonic() + wait + 3.5 > self.deadline:
                raise ToolError(f"{path}: gave up after {attempt} attempts")
            await asyncio.sleep(wait)

    async def customer_by_phone(self, phone: str) -> dict | None:
        r = await self._call("GET", "/customer_lookup", params={"phone": phone})
        return r.json() if r.status_code == 200 else None

    async def customer_by_reg(self, reg: str) -> dict | None:
        r = await self._call("GET", "/customer_lookup", params={"reg_number": reg})
        return r.json() if r.status_code == 200 else None

    async def slot(self, date: str, window: str) -> dict | None:
        """The slot, or None when the date has no slots (Sunday / out of range)."""
        r = await self._call("GET", "/slot_availability", params={"date": date, "window": window})
        if r.status_code == 200:
            return r.json()
        if r.status_code == 404:
            return None
        raise ToolError(f"slot_availability {r.status_code}")

    async def create_ticket(self, body: dict, key: str) -> tuple[int, dict]:
        r = await self._call("POST", "/create_ticket", json=body, headers={"Idempotency-Key": key})
        try:
            data = r.json()
        except ValueError:
            data = {}
        return r.status_code, data
