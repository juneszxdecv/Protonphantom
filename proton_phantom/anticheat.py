from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .github import GitHubClient
from .i18n import tr
from .models import Game
from .storage import data_dir


CATALOG_URL = "https://raw.githubusercontent.com/Starz0r/AreWeAntiCheatYet/master/games.json"
RUNTIMES = {
    "eac": ("1826330", "Proton EasyAntiCheat Runtime"),
    "battleye": ("1161040", "Proton BattlEye Runtime"),
}


@dataclass(slots=True)
class AntiCheatStatus:
    app_id: str
    engine: str
    support: str
    detail: str
    source_url: str
    catalog_entry: bool

    @property
    def runtime(self) -> tuple[str, str] | None:
        if self.support not in {"supported", "running"}:
            return None
        return RUNTIMES.get(self.engine)


class AntiCheatService:
    CACHE_SECONDS = 24 * 60 * 60

    def __init__(self, cache_path: Path | None = None, github: GitHubClient | None = None) -> None:
        self.cache_path = cache_path or data_dir() / "anticheat-cache.json"
        self.github = github or GitHubClient()

    def check(self, game: Game, allow_network: bool = True) -> AntiCheatStatus:
        local_engine = self.detect_local_engine(game)
        entry = None
        cached = self._read_cache()
        if cached:
            entry = self._find_entry(game.app_id, cached["games"])
        if allow_network and (not cached or time.time() - cached["fetched_at"] >= self.CACHE_SECONDS):
            try:
                games = self.github.get_json(CATALOG_URL, max_size=32 * 1024 * 1024)
                if not isinstance(games, list):
                    raise RuntimeError(tr("O catálogo de anti-cheat retornou um formato inesperado."))
                self._write_cache(games)
                entry = self._find_entry(game.app_id, games)
            except (OSError, RuntimeError, ValueError):
                pass
        engine = local_engine or self._catalog_engine(entry)
        support = self._support(entry)
        detail = self._detail(entry, engine, bool(local_engine))
        source = str(entry.get("url") or "https://areweanticheatyet.com/") if entry else "https://areweanticheatyet.com/"
        return AntiCheatStatus(game.app_id, engine, support, detail, source, entry is not None)

    @staticmethod
    def detect_local_engine(game: Game) -> str:
        found = set()
        if not game.install_dir.is_dir():
            return ""
        try:
            for root, directories, files in os.walk(game.install_dir):
                relative = Path(root).relative_to(game.install_dir)
                if len(relative.parts) >= 5:
                    directories[:] = []
                for name in [*directories, *files]:
                    lowered = name.casefold()
                    if "easyanticheat" in lowered:
                        found.add("eac")
                    if "battleye" in lowered or "beservice" in lowered or "bedaisy" in lowered:
                        found.add("battleye")
        except OSError:
            return ""
        if len(found) > 1:
            return "other"
        return next(iter(found), "")

    @staticmethod
    def _find_entry(app_id: str, games: list[dict[str, Any]]) -> dict[str, Any] | None:
        return next(
            (game for game in games if isinstance(game, dict) and str((game.get("storeIds") or {}).get("steam", "")) == app_id),
            None,
        )

    @staticmethod
    def _catalog_engine(entry: dict[str, Any] | None) -> str:
        if not entry:
            return ""
        names = [str(name).casefold() for name in entry.get("anticheats") or []]
        if any("easy anti-cheat" in name for name in names):
            return "eac"
        if any("battleye" in name for name in names):
            return "battleye"
        return "other" if names else "none"

    @staticmethod
    def _support(entry: dict[str, Any] | None) -> str:
        if not entry:
            return "unknown"
        status = str(entry.get("status", "")).casefold()
        if status == "supported":
            return "supported"
        if status == "running":
            return "running"
        if status in {"broken", "denied", "planned"}:
            return "unsupported"
        return "unknown"

    @staticmethod
    def _detail(entry: dict[str, Any] | None, engine: str, local: bool) -> str:
        if entry:
            notes = entry.get("notes") or []
            texts = [str(note[0]) for note in notes[:2] if isinstance(note, list) and note]
            if texts:
                return " ".join(texts)
            return tr("O jogo está catalogado no AreWeAntiCheatYet.")
        if local:
            return tr("Arquivos de anti-cheat encontrados na instalação, mas não há dados da comunidade para confirmar o suporte.")
        if engine == "none":
            return tr("Nenhum anti-cheat conhecido foi identificado para este jogo.")
        return tr("Não foi possível confirmar o anti-cheat sem uma conexão com o catálogo.")

    def _read_cache(self) -> dict[str, Any] | None:
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("games"), list) and isinstance(data.get("fetched_at"), (int, float)):
                return data
        except (OSError, ValueError, TypeError):
            pass
        return None

    def _write_cache(self, games: list[dict[str, Any]]) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.cache_path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"fetched_at": time.time(), "games": games}, ensure_ascii=False), encoding="utf-8")
        temporary.replace(self.cache_path)
