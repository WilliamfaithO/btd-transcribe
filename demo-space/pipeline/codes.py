"""Access codes made for customers: each covers a number of recordings until a date."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import threading
from collections.abc import Callable
from datetime import UTC, date, datetime

from .config import Settings, UserError

log = logging.getLogger("btd.codes")
ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o or 1/l/i, which people mix up


class StorageProblem(UserError):
    """Codes can't be read or saved safely, so nothing is changed."""


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


def _hash(code: str) -> str:
    return hashlib.sha256(code.strip().lower().encode()).hexdigest()


class Codes:
    """Only hashes are saved, so the file can't be used to get in. A code is long and random,
    which is what makes it safe to hash quickly and to let anyone ask about."""

    def __init__(self, settings: Settings):
        self.path = settings.data_dir / "access-codes.json"
        self.durable = settings.durable
        self._lock = threading.Lock()

    # --- storage -----------------------------------------------------------

    def _read(self) -> dict[str, dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return {str(k): dict(v) for k, v in data["codes"].items()}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            log.error("access codes can't be read: %s", type(exc).__name__)
            raise StorageProblem("Access codes can't be checked right now. Please try again later.") from exc

    def _write(self, codes: dict[str, dict]) -> None:
        if not self.durable:
            raise StorageProblem("Permanent storage isn't attached, so new access codes would be lost.")
        temp = self.path.with_suffix(".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp.write_text(json.dumps({"codes": codes}, ensure_ascii=False), encoding="utf-8")
            os.replace(temp, self.path)
        except OSError as exc:
            log.error("access codes can't be saved: %s", type(exc).__name__)
            raise StorageProblem("Access codes can't be saved right now. Nothing was changed.") from exc

    def _change(self, key: str, edit: Callable[[dict], None]) -> dict:
        with self._lock:
            codes = self._read()
            if key not in codes:
                raise UserError("That access code no longer exists.")
            edit(codes[key])
            self._write(codes)
            return self._shown(key, codes[key])

    @staticmethod
    def _shown(key: str, c: dict) -> dict:
        return {"id": key, **{k: c[k] for k in ("name", "total", "used", "expires", "off", "made")},
                "left": max(0, c["total"] - c["used"]), "expired": c["expires"] < _today()}

    # --- for customers -----------------------------------------------------

    def look_up(self, code: str) -> dict | None:
        """What is left on a customer's access code, or None if we never made it."""
        key = _hash(code)
        found = self._read().get(key) if code.strip() else None
        return self._shown(key, found) if found else None

    def reserve(self, code: str) -> None:
        """Use one recording, or explain why not."""

        def edit(c: dict) -> None:
            if c["off"]:
                raise UserError("This access code has been turned off. Contact us if that's a surprise.")
            if c["expires"] < _today():
                raise UserError("This access code has expired. Contact us to get another.")
            if c["used"] >= c["total"]:
                raise UserError("This access code has no recordings left. Get another to make more.")
            c["used"] += 1

        self._change(_hash(code), edit)

    def give_back(self, code: str) -> None:
        def edit(c: dict) -> None:
            c["used"] = max(0, c["used"] - 1)

        self._change(_hash(code), edit)

    # --- for the owner -----------------------------------------------------

    def create(self, name: str, recordings: int, expires: date) -> tuple[str, dict]:
        """The code itself is returned once and never stored."""
        code = "btd-" + "-".join("".join(secrets.choice(ALPHABET) for _ in range(5)) for _ in range(4))
        key = _hash(code)
        with self._lock:
            codes = self._read()
            codes[key] = {"name": name, "total": recordings, "used": 0, "expires": expires.isoformat(),
                          "off": False, "made": _today()}
            self._write(codes)
            return code, self._shown(key, codes[key])

    def update(self, key: str, add: int = 0, expires: date | None = None, off: bool | None = None) -> dict:
        def edit(c: dict) -> None:
            c["total"] += add
            if expires:
                c["expires"] = expires.isoformat()
            if off is not None:
                c["off"] = off

        return self._change(key, edit)

    def all(self) -> list[dict]:
        return sorted((self._shown(k, c) for k, c in self._read().items()), key=lambda c: c["made"], reverse=True)
