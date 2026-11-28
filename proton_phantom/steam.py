from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from .models import Game, Profile


IGNORED_GAMES = {
    "proton", "steam linux runtime", "steamworks common redistributables",
    "steamvr", "steam deck", "easy anti-cheat", "battleye",
}
PROTON_TOOL_IDS = {
    "Proton - Experimental": "proton-experimental",
    "Proton Hotfix": "proton-hotfix",
    "Proton 11.0": "proton_11",
    "Proton 10.0": "proton_10",
    "Proton 9.0": "proton_9",
    "Proton 8.0": "proton_8",
    "Proton 7.0": "proton_7",
    "Proton 6.3": "proton_63",
    "Proton 5.13": "proton_513",
    "Proton 5.0": "proton_50",
    "Proton 4.11": "proton_411",
    "Proton 4.2": "proton_42",
}
PROTON_TOOL_NAMES = {identifier: name for name, identifier in PROTON_TOOL_IDS.items()}
_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|[{}]')


def parse_vdf(text: str) -> dict[str, Any]:
    tokens = _TOKEN.findall(re.sub(r"//[^\r\n]*", "", text))

    def unquote(token: str) -> str:
        return token[1:-1].replace(r'\"', '"').replace(r"\\", "\\")

    def parse_object(index: int) -> tuple[dict[str, Any], int]:
        result: dict[str, Any] = {}
        while index < len(tokens) and tokens[index] != "}":
            key = unquote(tokens[index])
            index += 1
            if index >= len(tokens):
                break
            if tokens[index] == "{":
                value, index = parse_object(index + 1)
                result[key] = value
            else:
                result[key] = unquote(tokens[index])
                index += 1
        return result, index + 1

    parsed, _ = parse_object(0)
    return parsed


def read_vdf(path: Path) -> dict[str, Any]:
    try:
        return parse_vdf(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return {}


def write_vdf(path: Path, data: dict[str, Any]) -> None:
    def lines_for(mapping: dict[str, Any], depth: int = 0) -> list[str]:
        indent = "\t" * depth
        lines: list[str] = []
        for key, value in mapping.items():
            escaped = str(key).replace("\\", "\\\\").replace('"', r'\"')
            if isinstance(value, dict):
                lines.append(f'{indent}"{escaped}"')
                lines.append(f"{indent}{{")
                lines.extend(lines_for(value, depth + 1))
                lines.append(f"{indent}}}")
            else:
                clean = str(value).replace("\\", "\\\\").replace('"', r'\"')
                lines.append(f'{indent}"{escaped}"\t\t"{clean}"')
        return lines

    temporary = path.with_suffix(path.suffix + ".phantom-tmp")
    temporary.write_text("\n".join(lines_for(data)) + "\n", encoding="utf-8")
    temporary.replace(path)


def child(mapping: dict[str, Any], key: str) -> dict[str, Any]:
    for existing_key, value in mapping.items():
        if existing_key.lower() == key.lower() and isinstance(value, dict):
            return value
    return {}


def value(mapping: dict[str, Any], key: str, default: str = "") -> str:
    for existing_key, item in mapping.items():
        if existing_key.lower() == key.lower():
            return str(item)
    return default


def nested(mapping: dict[str, Any], *keys: str) -> dict[str, Any]:
    current = mapping
    for key in keys:
        current = child(current, key)
    return current


def ensure_nested(mapping: dict[str, Any], *keys: str) -> dict[str, Any]:
    current = mapping
    for key in keys:
        found = next((item for item in current if item.lower() == key.lower()), key)
        if not isinstance(current.get(found), dict):
            current[found] = {}
        current = current[found]
    return current


def discover_steam() -> Path | None:
    home = Path.home()
    candidates = [
        home / ".local/share/Steam",
        home / ".steam/steam",
        home / ".var/app/com.valvesoftware.Steam/.local/share/Steam",
        home / "snap/steam/common/.local/share/Steam",
    ]
    for candidate in candidates:
        if (candidate / "steamapps").is_dir():
            return candidate.resolve()
    return None


class SteamLibrary:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or discover_steam()
        self.games: list[Game] = []
        self.library_paths: list[Path] = []
        self.proton_versions: list[str] = []

    def scan(self) -> list[Game]:
        self.games = []
        self.library_paths = []
        self.proton_versions = []
        if not self.root:
            return []
        folders_data = read_vdf(self.root / "steamapps/libraryfolders.vdf")
        folders = child(folders_data, "libraryfolders") or folders_data
        for key, item in folders.items():
            if key.isdigit() and isinstance(item, dict):
                raw_path = value(item, "path")
                if raw_path:
                    path = Path(raw_path)
                    if (path / "steamapps").is_dir() and path not in self.library_paths:
                        self.library_paths.append(path)
        if self.root not in self.library_paths:
            self.library_paths.insert(0, self.root)
        for library in self.library_paths:
            self._scan_library(library)
            self._scan_proton(library)
        unique = {game.app_id: game for game in self.games}
        self.games = sorted(unique.values(), key=lambda game: game.name.casefold())
        self.proton_versions = sorted(set(self.proton_versions), reverse=True)
        return self.games

    def _scan_library(self, library: Path) -> None:
        steamapps = library / "steamapps"
        launch_options = self._launch_options()
        compat_mapping = self._compat_mapping()
        for manifest in steamapps.glob("appmanifest_*.acf"):
            state = child(read_vdf(manifest), "AppState")
            app_id = value(state, "appid") or manifest.stem.removeprefix("appmanifest_")
            name = value(state, "name", f"Jogo {app_id}")
            install_dir_name = value(state, "installdir")
            if not name or not install_dir_name or self._is_tool(name):
                continue
            mapping = child(compat_mapping, app_id)
            artwork = self._artwork(app_id)
            tool_id = value(mapping, "name", "Automático")
            self.games.append(Game(
                app_id=app_id,
                name=name,
                install_dir=steamapps / "common" / install_dir_name,
                library_path=library,
                size_on_disk=int(value(state, "SizeOnDisk", "0") or 0),
                last_updated=int(value(state, "LastUpdated", "0") or 0),
                proton=PROTON_TOOL_NAMES.get(tool_id, tool_id),
                launch_options=launch_options.get(app_id, ""),
                cover_path=artwork.get("cover"),
                hero_path=artwork.get("hero"),
            ))

    @staticmethod
    def _is_tool(name: str) -> bool:
        lowered = name.casefold()
        return any(lowered.startswith(ignored) for ignored in IGNORED_GAMES)

    def _artwork(self, app_id: str) -> dict[str, Path | None]:
        if not self.root:
            return {"cover": None, "hero": None}
        cache = self.root / "appcache/librarycache"
        result: dict[str, Path | None] = {}
        for kind, names in {
            "cover": ["library_600x900.jpg", "library_600x900.png", "portrait.png"],
            "hero": ["library_hero.jpg", "library_hero.png", "hero.jpg"],
        }.items():
            candidates = [cache / app_id / name for name in names]
            candidates += [cache / f"{app_id}_{name}" for name in names]
            result[kind] = next((path for path in candidates if path.is_file()), None)
            if not result[kind] and (cache / app_id).is_dir():
                result[kind] = next(
                    (path for name in names for path in (cache / app_id).rglob(name) if path.is_file()),
                    None,
                )
        if not result["cover"]:
            result["cover"] = result["hero"]
        return result

    def _localconfig_paths(self) -> list[Path]:
        if not self.root:
            return []
        return sorted(
            self.root.glob("userdata/*/config/localconfig.vdf"),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )

    def _launch_options(self) -> dict[str, str]:
        result: dict[str, str] = {}
        paths = self._localconfig_paths()
        if not paths:
            return result
        data = read_vdf(paths[0])
        apps = nested(data, "UserLocalConfigStore", "Software", "Valve", "Steam", "Apps")
        for app_id, settings in apps.items():
            if isinstance(settings, dict):
                result[app_id] = value(settings, "LaunchOptions")
        return result

    def _compat_mapping(self) -> dict[str, Any]:
        if not self.root:
            return {}
        data = read_vdf(self.root / "config/config.vdf")
        return nested(data, "InstallConfigStore", "Software", "Valve", "Steam", "CompatToolMapping")

    def _scan_proton(self, library: Path) -> None:
        common = library / "steamapps/common"
        for path in common.glob("Proton*"):
            if path.is_dir() and (path / "proton").exists():
                self.proton_versions.append(path.name)
        for folder in [common / "compatibilitytools.d", self.root / "compatibilitytools.d"]:
            for path in folder.iterdir() if folder.is_dir() else []:
                manifest = path / "compatibilitytool.vdf"
                if manifest.exists():
                    tools = nested(read_vdf(manifest), "compatibilitytools", "compat_tools")
                    self.proton_versions.extend(tools.keys() or [path.name])

    def get_game(self, app_id: str) -> Game | None:
        return next((game for game in self.games if game.app_id == app_id), None)

    def is_app_installed(self, app_id: str) -> bool:
        for library in self.library_paths:
            manifest = library / f"steamapps/appmanifest_{app_id}.acf"
            if not manifest.is_file():
                continue
            state = child(read_vdf(manifest), "AppState")
            install_dir = value(state, "installdir")
            try:
                fully_installed = int(value(state, "StateFlags", "0")) & 4 != 0
            except ValueError:
                fully_installed = False
            if fully_installed and install_dir and (library / "steamapps/common" / install_dir).is_dir():
                return True
        return False

    def apply_profile(self, profile: Profile) -> None:
        if not self.root:
            raise RuntimeError("A instalação da Steam não foi encontrada.")
        self._apply_proton(profile)
        self._apply_launch_options(profile)

    def _apply_proton(self, profile: Profile) -> None:
        path = self.root / "config/config.vdf"
        data = read_vdf(path)
        if not data:
            raise RuntimeError("Não foi possível ler a configuração da Steam.")
        mapping = ensure_nested(data, "InstallConfigStore", "Software", "Valve", "Steam", "CompatToolMapping")
        existing_key = next((key for key in mapping if key == profile.app_id), profile.app_id)
        if profile.proton == "Automático":
            mapping.pop(existing_key, None)
        else:
            tool_id = PROTON_TOOL_IDS.get(profile.proton, profile.proton)
            mapping[existing_key] = {"name": tool_id, "config": "", "priority": "250"}
        self._backup_and_write(path, data)

    def _apply_launch_options(self, profile: Profile) -> None:
        paths = self._localconfig_paths()
        if not paths:
            return
        path = paths[0]
        data = read_vdf(path)
        if not data:
            return
        apps = ensure_nested(data, "UserLocalConfigStore", "Software", "Valve", "Steam", "Apps")
        settings = ensure_nested(apps, profile.app_id)
        key = next((item for item in settings if item.lower() == "launchoptions"), "LaunchOptions")
        options = profile.effective_launch_options()
        if options:
            settings[key] = options
        else:
            settings.pop(key, None)
        self._backup_and_write(path, data)

    @staticmethod
    def _backup_and_write(path: Path, data: dict[str, Any]) -> None:
        backup = path.with_suffix(path.suffix + ".phantom-backup")
        if not backup.exists():
            shutil.copy2(path, backup)
        write_vdf(path, data)
