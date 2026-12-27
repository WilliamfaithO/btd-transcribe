"""Access codes and daily caps."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path

from .config import Settings, UserError


class Limits:
    """Counts kits per day in a small file, so a restart does not reset the cap when the
    folder is persistent. Set a spending limit at the AI provider as well: this is the first
    line of defence, not the last."""

    def __init__(self, settings: Settings):
        self.s = settings
        self.path = Path(settings.data_dir) / "usage.json"
        self._lock = threading.Lock()

    def is_team(self, code: str) -> bool:
        """One of the owner's own access codes, set as a secret rather than sold."""
        return any([hmac.compare_digest(code.strip().encode(), c.encode()) for c in self.s.access_codes])

    def is_pilot(self, code: str) -> bool:
        if not (code or "").strip():
            return False
        if not self.is_team(code):
            raise UserError("That access code isn't right. Check it, or clear it to try a short clip.")
        return True

    def take(self, pilot: bool, who: str) -> None:
        """Count one kit, or explain why it isn't allowed."""
        # Hashed so the file never holds IP addresses or access codes.
        key = ("pilot:" if pilot else "visitor:") + hashlib.sha256(who.encode()).hexdigest()[:16]
        today = datetime.now(UTC).date().isoformat()
        with self._lock:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            if data.get("day") != today:
                data = {"day": today, "counts": {}}
            counts = data["counts"]
            if counts.get(key, 0) >= (self.s.pilot_daily if pilot else self.s.visitor_daily):
                raise UserError("You've reached today's limit. It resets at midnight UTC.")
            if not pilot and counts.get("public", 0) >= self.s.public_daily:
                raise UserError("The free demo is full for today. It opens again at midnight UTC.")
            counts[key] = counts.get(key, 0) + 1
            if not pilot:
                counts["public"] = counts.get("public", 0) + 1
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(data), encoding="utf-8")
            os.replace(temp, self.path)
