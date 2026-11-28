from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import __version__
from .storage import data_dir


class PulseService:
    CACHE_SECONDS = 24 * 60 * 60

    def __init__(self, cache_path: Path | None = None) -> None:
        self.cache_path = cache_path or data_dir() / "pulse-cache.json"
        self._lock = threading.Lock()

    def get(self, app_id: str, allow_network: bool = True) -> list[dict]:
        cached = self._cached(app_id)
        if cached and time.time() - cached["fetched_at"] < self.CACHE_SECONDS:
            return cached["reports"]
        if not allow_network:
            return cached["reports"] if cached else []
        try:
            reports = self._fetch(app_id)
        except RuntimeError:
            if cached:
                return cached["reports"]
            raise
        self._store(app_id, reports)
        return reports

    def _fetch(self, app_id: str) -> list[dict]:
        if not app_id.isdigit():
            raise ValueError("AppID inválido.")
        request = urllib.request.Request(
            f"https://www.proton-pulse.com/data/{app_id}/latest.json",
            headers={"Accept": "application/json", "User-Agent": f"ProtonPhantom/{__version__}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                raw = json.loads(response.read(8 * 1024 * 1024))
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return []
            raise RuntimeError(f"A Proton Pulse respondeu com HTTP {error.code}.") from error
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            raise RuntimeError("Não foi possível consultar os relatórios da Proton Pulse.") from error
        if not isinstance(raw, list):
            raise RuntimeError("A resposta da Proton Pulse é inválida.")
        reports = []
        for item in raw:
            if isinstance(item, dict):
                reports.append({
                    "protonVersion": str(item.get("protonVersion", "")),
                    "rating": str(item.get("rating", "")),
                    "timestamp": int(item.get("timestamp") or 0),
                })
        return reports

    def _cached(self, app_id: str) -> dict | None:
        try:
            raw = json.loads(self.cache_path.read_text(encoding="utf-8"))
            item = raw.get(app_id)
            if isinstance(item, dict) and isinstance(item.get("reports"), list):
                return item
        except (OSError, ValueError, TypeError):
            pass
        return None

    def _store(self, app_id: str, reports: list[dict]) -> None:
        with self._lock:
            try:
                raw = json.loads(self.cache_path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    raw = {}
            except (OSError, ValueError):
                raw = {}
            raw[app_id] = {"fetched_at": int(time.time()), "reports": reports}
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.cache_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            temporary.replace(self.cache_path)
