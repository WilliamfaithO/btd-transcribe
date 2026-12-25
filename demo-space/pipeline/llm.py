"""Structured text generation through Vercel AI Gateway."""

from __future__ import annotations

import json
import logging
import random
import threading
import time

import httpx

from .config import PRICES, UserError

log = logging.getLogger("btd.llm")
URL = "https://ai-gateway.vercel.sh/v1/chat/completions"
RETRY = {408, 409, 429, 500, 502, 503, 504, 529}


class Meter:
    """Adds up what one kit costs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.dollars = 0.0
        self.known = True

    def add(self, dollars: float | None) -> None:
        with self._lock:
            if dollars is None:
                self.known = False
            else:
                self.dollars += dollars


def _cost(model: str, usage: dict) -> float | None:
    if isinstance(usage.get("cost"), (int, float)):
        return float(usage["cost"])
    if model not in PRICES:
        return None
    fresh, cached, out = PRICES[model]
    total = usage.get("prompt_tokens") or 0
    hit = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
    return ((total - hit) * fresh + hit * cached + (usage.get("completion_tokens") or 0) * out) / 1e6


def _wait(attempt: int, response: httpx.Response | None) -> None:
    hinted = response.headers.get("retry-after", "") if response is not None else ""
    delay = min(float(hinted), 20) if hinted.isdigit() else 1.5 * 2**attempt
    time.sleep(delay + random.random())


class Gateway:
    checks_claims = True

    def __init__(self, key: str, client: httpx.Client | None = None):
        self.key = key
        self.client = client or httpx.Client(timeout=httpx.Timeout(240, connect=15))

    def json(
        self, model: str, messages: list[dict], name: str, schema: dict, meter: Meter,
        max_tokens: int = 16000,
    ) -> dict:
        if not self.key:
            raise UserError("The writing service isn't set up yet.")
        body = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": name, "strict": True, "schema": schema},
            },
        }
        for attempt in range(3):
            response = None
            try:
                response = self.client.post(
                    URL, json=body, headers={"Authorization": f"Bearer {self.key}"}
                )
                if response.status_code in RETRY and attempt < 2:
                    _wait(attempt, response)
                    continue
                response.raise_for_status()
                payload = response.json()
                meter.add(_cost(model, payload.get("usage") or {}))
                result = json.loads(payload["choices"][0]["message"]["content"])
                if not isinstance(result, dict):
                    raise ValueError("expected an object")
                return result
            except httpx.HTTPStatusError as exc:
                # Log the status only: response bodies can echo customer text.
                log.error("%s: %s returned HTTP %s", name, model, exc.response.status_code)
                raise UserError("The writing service refused this request.") from exc
            except (httpx.TransportError, ValueError, KeyError, IndexError, TypeError) as exc:
                log.warning("%s: %s attempt %d: %s", name, model, attempt + 1, type(exc).__name__)
                if attempt == 2:
                    raise UserError("The writing service didn't give a usable answer.") from exc
                _wait(attempt, None)
        raise UserError("The writing service is busy. Try again in a few minutes.")
