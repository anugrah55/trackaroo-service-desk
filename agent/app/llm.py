"""Free-tier LLM client: one OpenAI-compatible endpoint per provider, a model fallback chain,
429 handling, request pacing and an optional on-disk cache for dev runs.

Env:
  LLM_PROVIDER        gemini | groq | openrouter
  LLM_MODEL           primary model
  LLM_API_KEY         key for the provider
  LLM_FALLBACK_MODEL  optional comma list of models tried in order when the primary is rate-limited
  LLM_RPM             pacing: max requests per minute we send (default 10)
  LLM_REASONING_EFFORT optional, passed through (e.g. none/low) to keep thinking tokens down
  LLM_CACHE_DIR       optional; caches responses by prompt hash (dev only)
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import random
import re
import time
from pathlib import Path

import httpx

ENDPOINTS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
    "groq": "https://api.groq.com/openai/v1/chat/completions",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
}


class LLMUnavailable(Exception):
    pass


class _Pacer:
    """Spaces requests so a sequential grader never trips the per-minute limit."""

    def __init__(self):
        self.lock = asyncio.Lock()
        self.next_ok = 0.0

    async def wait(self, rpm: float):
        async with self.lock:
            now = time.monotonic()
            if self.next_ok > now:
                await asyncio.sleep(self.next_ok - now)
            self.next_ok = time.monotonic() + 60.0 / max(rpm, 1)


_pacer = _Pacer()
# model -> monotonic time until which we skip it (after a long retry-after / daily cap)
_cooldown: dict[str, float] = {}


def config() -> dict:
    provider = os.getenv("LLM_PROVIDER", "gemini").lower()
    models = [os.getenv("LLM_MODEL", "gemini-3.5-flash-lite")]
    models += [m.strip() for m in os.getenv("LLM_FALLBACK_MODEL", "").split(",") if m.strip()]
    return {
        "provider": provider,
        "url": ENDPOINTS.get(provider, ENDPOINTS["gemini"]),
        "models": list(dict.fromkeys(models)),
        "key": os.getenv("LLM_API_KEY", ""),
        "rpm": float(os.getenv("LLM_RPM", "10")),
        "effort": os.getenv("LLM_REASONING_EFFORT", "").strip(),
        "cache": os.getenv("LLM_CACHE_DIR", "").strip(),
    }


def _retry_after(r: httpx.Response) -> float:
    h = r.headers.get("retry-after")
    if h:
        try:
            return float(h)
        except ValueError:
            pass
    m = re.search(r"retry in ([\d.]+)s|\"retryDelay\":\s*\"(\d+)s", r.text)
    if m:
        return float(m.group(1) or m.group(2))
    return 8.0


def parse_json(text: str) -> dict:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", t, re.S)
        if not m:
            raise
        return json.loads(m.group(0))


async def complete_json(system: str, user: str, deadline: float, usage: dict,
                        info: dict | None = None) -> tuple[dict, str]:
    """Return (parsed JSON, model used). Adds to usage. Raises LLMUnavailable."""
    cfg = config()
    if not cfg["key"]:
        raise LLMUnavailable("LLM_API_KEY not set")
    cache_path = None
    if cfg["cache"]:
        h = hashlib.sha256(json.dumps([cfg["models"][0], system, user]).encode()).hexdigest()[:24]
        cache_path = Path(cfg["cache"]) / f"{h}.json"
        if cache_path.exists():
            c = json.loads(cache_path.read_text())
            # Report the original call's cost: that is what production pays.
            usage["llm_calls"] += 1
            usage["prompt_tokens"] += c["usage"]["prompt_tokens"]
            usage["completion_tokens"] += c["usage"]["completion_tokens"]
            return c["data"], c["model"] + " (cached)"

    errors = []
    async with httpx.AsyncClient(timeout=45.0) as client:
        for model in cfg["models"]:
            if _cooldown.get(model, 0) > time.monotonic():
                errors.append(f"{model}: cooling down")
                continue
            effort = cfg["effort"]
            for attempt in range(3):
                if time.monotonic() + 8 > deadline:
                    raise LLMUnavailable("out of time; " + "; ".join(errors))
                await _pacer.wait(cfg["rpm"])
                body = {"model": model, "temperature": 0,
                        "response_format": {"type": "json_object"},
                        "messages": [{"role": "system", "content": system},
                                     {"role": "user", "content": user}]}
                if effort:
                    body["reasoning_effort"] = effort
                try:
                    r = await client.post(cfg["url"], json=body, timeout=min(45.0, deadline - time.monotonic() - 5),
                                          headers={"Authorization": f"Bearer {cfg['key']}"})
                except httpx.TransportError as e:
                    errors.append(f"{model}: {type(e).__name__}")
                    continue
                if r.status_code == 429:
                    wait = _retry_after(r)
                    errors.append(f"{model}: 429 retry-after {wait:.0f}s")
                    if wait > 20 or time.monotonic() + wait + 10 > deadline:
                        _cooldown[model] = time.monotonic() + min(wait, 600)
                        break  # next model in the chain
                    await asyncio.sleep(wait + random.random())
                    continue
                if r.status_code == 400 and effort and re.search(r"reasoning|thinking", r.text, re.I):
                    effort = ""  # model doesn't take the knob; retry without it
                    continue
                if r.status_code >= 500:
                    errors.append(f"{model}: {r.status_code}")
                    await asyncio.sleep(1 + random.random())
                    continue
                if r.status_code != 200:
                    errors.append(f"{model}: HTTP {r.status_code} {r.text[:120]}")
                    break
                j = r.json()
                u = j.get("usage") or {}
                pt = int(u.get("prompt_tokens") or 0)
                # Gemini leaves thinking tokens out of completion_tokens but counts them in total.
                ct = max(int(u.get("completion_tokens") or 0), int(u.get("total_tokens") or 0) - pt)
                usage["llm_calls"] += 1
                usage["prompt_tokens"] += pt
                usage["completion_tokens"] += ct
                content = (j.get("choices") or [{}])[0].get("message", {}).get("content") or ""
                try:
                    data = parse_json(content)
                    if not isinstance(data, dict):
                        raise ValueError("not a JSON object")
                except (json.JSONDecodeError, ValueError):
                    errors.append(f"{model}: bad JSON")
                    continue
                if cache_path and model == cfg["models"][0]:  # never cache a fallback under the primary key
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    cache_path.write_text(json.dumps({"model": model, "data": data, "usage": {
                        "prompt_tokens": pt, "completion_tokens": ct}}))
                if info is not None:
                    info["errors"] = errors  # 429s and fallbacks, for the trace/cockpit
                return data, model
    raise LLMUnavailable("; ".join(errors) or "no model available")
