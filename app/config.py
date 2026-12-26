"""Settings from environment variables, and per-brand configuration.

See .env.example for every variable. Nothing secret has a default.
"""
import json
import os
from pathlib import Path

TMS_BASE_URL = os.getenv("TMS_BASE_URL", "http://localhost:8001")
TMS_API_KEY = os.getenv("TMS_API_KEY", "")            # key for the background NDR poller
POLL_ENABLED = os.getenv("POLL_ENABLED", "false").lower() == "true"
# With no TMS_API_KEY, the poller may create its own sandbox tenant (sandbox only).
TMS_AUTO_TENANT = os.getenv("TMS_AUTO_TENANT", "false").lower() == "true"
POLL_MAX_NEW = int(os.getenv("POLL_MAX_NEW", "20"))        # new conversations per tick
POLL_MAX_TOTAL = int(os.getenv("POLL_MAX_TOTAL", "0"))     # 0 = no cap; a cap keeps a demo console readable
EVAL_HOOKS_ENABLED = os.getenv("EVAL_HOOKS_ENABLED", "true").lower() == "true"
SESSION_SECRET = os.getenv("SESSION_SECRET", "dev-only-change-me")
CRON_TOKEN = os.getenv("CRON_TOKEN", "")              # protects /api/cron/tick when set
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000")

# Timers (minutes). One reminder after REMINDER_AFTER, then hand to the desk.
REMINDER_AFTER_MIN = int(os.getenv("REMINDER_AFTER_MIN", "60"))
HANDOFF_AFTER_MIN = int(os.getenv("HANDOFF_AFTER_MIN", "60"))
# Bonus: one outbound voice call between the reminder and the hand-off to the desk.
# Keep a free host awake by calling our own /healthz every 10 minutes (on Render by default).
SELF_PING_URL = os.getenv("SELF_PING_URL") or (os.getenv("PUBLIC_BASE_URL", "") if os.getenv("RENDER") else "")
SEED_SAMPLE_DAY = os.getenv("SEED_SAMPLE_DAY", "true" if os.getenv("RENDER") else "false").lower() == "true"
BACKGROUND_TICK_SECONDS = int(os.getenv("BACKGROUND_TICK_SECONDS", "120"))   # 0 turns the in-app ticker off
VOICE_ENABLED = os.getenv("VOICE_ENABLED", "true").lower() == "true"
QUIET_START_HOUR, QUIET_END_HOUR = 21, 8              # no reminders 9 PM to 8 AM IST

# Console users: "username:role:password,..." Roles: ops_head, desk.
CONSOLE_USERS = os.getenv("CONSOLE_USERS", "ritu:ops_head:demo-ritu,fatima:desk:demo-fatima")


def console_users() -> dict:
    users = {}
    for entry in CONSOLE_USERS.split(","):
        parts = entry.strip().split(":")
        if len(parts) == 3:
            users[parts[0]] = {"role": parts[1], "password": parts[2]}
    return users


_BRANDS = json.loads((Path(__file__).parent / "brands.json").read_text())


def brand_config(brand: str | None) -> dict:
    cfg = dict(_BRANDS["_default"])
    cfg.update(_BRANDS.get(brand or "", {}))
    return cfg


def all_brands() -> list[str]:
    return sorted(k for k in _BRANDS if not k.startswith("_"))
