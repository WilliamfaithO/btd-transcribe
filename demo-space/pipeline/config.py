"""Settings. Everything that may change without a code change is an environment variable."""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("btd.config")
ROOT = Path(__file__).resolve().parent.parent


def _prompts_dir() -> Path:
    # The deploy step copies prompts/ next to app.py; in the repo it sits one level up.
    local = ROOT / "prompts"
    return local if local.is_dir() else ROOT.parent / "prompts"


def _codes(raw: str) -> tuple[str, ...]:
    """Short codes can be guessed, and an API key here is a paste mistake. Ignore both."""
    codes = [c.strip() for c in raw.split(",") if c.strip()]
    good = [c for c in codes if len(c) >= 12 and not c.startswith(("vck_", "sk-", "hf_"))]
    if len(good) < len(codes):
        log.warning("ACCESS_CODES: ignored %d (needs 12+ characters, and not an API key)", len(codes) - len(good))
    return tuple(good)


def _env(name: str, default: str) -> str:
    return os.getenv(name, "").strip() or default


def _showcase() -> bool:
    return _env("SHOWCASE", "").lower() in {"1", "true", "yes"}


def _owner() -> str:
    """The password for the page that makes access codes. Too short to be safe means off."""
    password = _env("OWNER_CODE", "")
    if password and len(password) < 20:
        log.warning("OWNER_CODE ignored: it needs 20 or more characters")
        return ""
    return password


def _data_dir() -> Path:
    return Path(_env("DATA_DIR", "/data" if os.path.isdir("/data") else str(ROOT / "data")))


def _durable() -> bool:
    """On Hugging Face only the attached storage at /data survives a restart."""
    if not os.getenv("SPACE_ID"):
        return True
    attached = _data_dir() == Path("/data") and os.path.ismount("/data")
    log.info("permanent storage attached: %s", attached)
    return attached


def _contact_field() -> str:
    name = _env("CONTACT_FIELD", "")
    return name if re.fullmatch(r"entry\.\d+", name) else ""


def _contact() -> str:
    url = _env("CONTACT_URL", "")
    return url if url.startswith(("https://", "mailto:")) else ""


# Dollars per million tokens: input, cached input, output. Used only when the gateway
# does not report a cost itself.
PRICES = {
    "anthropic/claude-opus-5.6": (4.0, 0.4, 20.0),
    "anthropic/claude-haiku-5.5": (0.10, 0.01, 0.50),
    "openai/gpt-6.3-astra": (8.0, 0.4, 40.0),
    "google/gemini-4-carbon": (4.0, 0.2, 20.0),
}


@dataclass(frozen=True)
class Settings:
    gateway_key: str = field(default_factory=lambda: _env("AI_GATEWAY_API_KEY", ""), repr=False)
    openrouter_key: str = field(default_factory=lambda: _env("OPENROUTER_API_KEY", ""), repr=False)
    access_codes: tuple[str, ...] = field(
        default_factory=lambda: _codes(_env("ACCESS_CODES", "")),
        repr=False,
    )
    owner_code: str = field(default_factory=_owner, repr=False)
    # Visitors see the examples and the contact button. Making a week needs an access code.
    showcase: bool = field(default_factory=_showcase)
    # "api" uses paid services. "gpu" runs open models on Hugging Face's free shared GPU.
    engine: str = field(default_factory=lambda: _env("ENGINE", "api"))
    # Where every offer leads: a form or a mailto link. The buttons are hidden when empty.
    contact_url: str = field(default_factory=_contact)
    # The Google Forms question that asks which offer someone wants, so a button can fill it in.
    contact_field: str = field(default_factory=_contact_field)
    writer: str = field(default_factory=lambda: _env("WRITER_MODEL", "anthropic/claude-opus-5.6"))
    checker: str = field(default_factory=lambda: _env("CHECKER_MODEL", "anthropic/claude-haiku-5.5"))
    speech: str = field(default_factory=lambda: _env("SPEECH_MODEL", "cohere/transcribe-2"))
    speech_backup: str = field(
        default_factory=lambda: _env("SPEECH_BACKUP_MODEL", "microsoft/mai-transcribe-2.5")
    )
    # "api" or "zerogpu". Applies to public visitors; pilots always use the API.
    public_speech: str = field(default_factory=lambda: _env("PUBLIC_SPEECH", "api"))
    public_minutes: int = field(default_factory=lambda: int(_env("PUBLIC_MAX_MINUTES", "10")))
    pilot_minutes: int = field(default_factory=lambda: int(_env("PILOT_MAX_MINUTES", "60" if _env("ENGINE", "api") == "gpu" else "150")))
    public_daily: int = field(default_factory=lambda: int(_env("PUBLIC_DAILY_KITS", "15")))
    visitor_daily: int = field(default_factory=lambda: int(_env("VISITOR_DAILY_KITS", "2")))
    pilot_daily: int = field(default_factory=lambda: int(_env("PILOT_DAILY_KITS", "20")))
    data_dir: Path = field(default_factory=_data_dir)
    durable: bool = field(default_factory=_durable)
    prompts: Path = field(default_factory=_prompts_dir)

    def prompt(self, name: str) -> str:
        return (self.prompts / f"{name}.md").read_text(encoding="utf-8")


class UserError(Exception):
    """A problem worth showing to the user as written."""
