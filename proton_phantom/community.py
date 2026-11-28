from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import __version__
from .i18n import tr
from .storage import data_dir


@dataclass(slots=True)
class CommunitySummary:
    app_id: str
    tier: str
    confidence: str
    total: int
    score: float
    fetched_at: int
    trending_tier: str = ""
    best_reported_tier: str = ""

    @property
    def tier_label(self) -> str:
        return tr({
            "platinum": "Platina",
            "gold": "Ouro",
            "silver": "Prata",
            "bronze": "Bronze",
            "borked": "Não funciona",
            "native": "Nativo",
            "pending": "Sem consenso",
        }.get(self.tier, "Sem dados"))

    @property
    def source_url(self) -> str:
        return f"https://www.protondb.com/app/{self.app_id}"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CommunitySummary":
        return cls(
            app_id=str(data["app_id"]),
            tier=str(data.get("tier", "pending")),
            confidence=str(data.get("confidence", "desconhecida")),
            total=int(data.get("total") or 0),
            score=float(data.get("score") or 0),
            fetched_at=int(data.get("fetched_at", 0)),
            trending_tier=str(data.get("trending_tier") or data.get("trendingTier") or ""),
            best_reported_tier=str(data.get("best_reported_tier") or data.get("bestReportedTier") or ""),
        )


class CommunityService:
    CACHE_SECONDS = 7 * 24 * 60 * 60

    def __init__(self, cache_path: Path | None = None) -> None:
        self.cache_path = cache_path or data_dir() / "community-cache.json"
        self._lock = threading.Lock()

    def cached(self, app_id: str, allow_stale: bool = True) -> CommunitySummary | None:
        try:
            raw = json.loads(self.cache_path.read_text(encoding="utf-8"))
            data = raw.get(app_id)
            if not isinstance(data, dict):
                return None
            summary = CommunitySummary.from_dict(data)
            if not allow_stale and time.time() - summary.fetched_at > self.CACHE_SECONDS:
                return None
            return summary
        except (OSError, ValueError, TypeError, KeyError):
            return None

    def get(self, app_id: str, allow_network: bool) -> CommunitySummary | None:
        cached = self.cached(app_id, allow_stale=False)
        if cached or not allow_network:
            return cached or self.cached(app_id)
        summary = self.fetch(app_id)
        if summary:
            self._store(summary)
        return summary

    def fetch(self, app_id: str) -> CommunitySummary | None:
        if not app_id.isdigit():
            raise ValueError("AppID inválido.")
        request = urllib.request.Request(
            f"https://www.protondb.com/api/v1/reports/summaries/{app_id}.json",
            headers={"Accept": "application/json", "User-Agent": f"ProtonPhantom/{__version__}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=7) as response:
                data = json.loads(response.read(1024 * 1024))
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            raise RuntimeError(f"A ProtonDB respondeu com HTTP {error.code}.") from error
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            raise RuntimeError("Não foi possível consultar a ProtonDB. Verifique sua conexão.") from error
        return CommunitySummary(
            app_id=app_id,
            tier=str(data.get("tier", "pending")),
            confidence=str(data.get("confidence", "desconhecida")),
            total=int(data.get("total") or 0),
            score=float(data.get("score") or 0),
            fetched_at=int(time.time()),
            trending_tier=str(data.get("trending_tier") or data.get("trendingTier") or ""),
            best_reported_tier=str(data.get("best_reported_tier") or data.get("bestReportedTier") or ""),
        )

    def _store(self, summary: CommunitySummary) -> None:
        with self._lock:
            try:
                raw = json.loads(self.cache_path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    raw = {}
            except (OSError, ValueError):
                raw = {}
            raw[summary.app_id] = asdict(summary)
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.cache_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(self.cache_path)
