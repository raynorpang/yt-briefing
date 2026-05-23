"""
Local config helpers — reads/writes config/channels.json on disk.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

CONFIG_PATH = Path(__file__).parent / "config" / "channels.json"


def load_config() -> dict:
    with open(CONFIG_PATH) as f:
        return json.load(f)


def save_config(config: dict) -> None:
    with open(CONFIG_PATH, "w") as f:
        json.dump(config, f, indent=2)


def get_active_channels(config: dict) -> list[dict]:
    return [ch for ch in config.get("channels", []) if ch.get("active", True)]


def get_max_videos_per_channel(config: dict) -> int:
    return int(config.get("max_videos_per_channel", 3))


def get_max_age_days(config: dict) -> int:
    return int(config.get("max_age_days", 1))


def get_one_off_urls(config: dict) -> list[str]:
    return config.get("one_off_urls", [])


def clear_one_off_urls(config: dict) -> dict:
    config["one_off_urls"] = []
    return config


def update_last_run(config: dict, ts: datetime | None = None) -> dict:
    if ts is None:
        ts = datetime.now(timezone.utc)
    config["last_run"] = ts.strftime("%Y-%m-%dT%H:%M:%SZ")
    return config


def get_last_run(config: dict) -> datetime | None:
    raw = config.get("last_run")
    if not raw:
        return None
    return datetime.strptime(raw, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def get_notion_token() -> str:
    token = os.environ.get("NOTION_TOKEN", "")
    if not token:
        raise RuntimeError("NOTION_TOKEN is not set. Add it to .env")
    return token
