from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import Profile


def config_dir() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "proton-phantom"


def data_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "proton-phantom"


class SettingsStore:
    DEFAULTS = {
        "language": "pt_BR",
        "theme": "phantom",
        "steam_root": "",
        "community_enabled": False,
        "auto_backup": True,
        "prefer_installed": True,
        "monitor_enabled": True,
        "update_notifications": True,
    }

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or config_dir() / "settings.json"
        self.values = dict(self.DEFAULTS)
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key, default in self.DEFAULTS.items():
                    if isinstance(raw.get(key), type(default)):
                        self.values[key] = raw[key]
        except (OSError, ValueError, TypeError):
            pass

    def get(self, key: str) -> Any:
        return self.values.get(key, self.DEFAULTS.get(key))

    def set(self, key: str, value: Any) -> None:
        if key not in self.DEFAULTS or not isinstance(value, type(self.DEFAULTS[key])):
            raise ValueError("Preferência inválida.")
        self.values[key] = value
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.values, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self.path)


class ProfileStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or config_dir() / "profiles.json"
        self.profiles: dict[str, Profile] = {}
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            items = raw.values() if isinstance(raw, dict) else raw
            self.profiles = {}
            for item in items:
                if isinstance(item, dict) and item.get("app_id"):
                    profile = Profile.from_dict(item)
                    self.profiles[profile.app_id] = profile
        except (OSError, ValueError, TypeError):
            self.profiles = {}

    def get(self, app_id: str, proton: str = "Automático", launch_options: str = "") -> Profile:
        if app_id in self.profiles:
            return self.profiles[app_id]
        return Profile(app_id=app_id, proton=proton, launch_options=launch_options)

    def save(self, profile: Profile) -> None:
        profile.updated_at = datetime.now().astimezone().isoformat(timespec="seconds")
        self.profiles[profile.app_id] = profile
        self._write({app_id: item.to_dict() for app_id, item in self.profiles.items()})

    def _write(self, payload: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self.path)
