from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class CleanupItem:
    key: str
    title: str
    detail: str
    paths: tuple[Path, ...]
    size_bytes: int
    file_count: int
    running_apps: tuple[str, ...] = ()


@dataclass(slots=True)
class CleanupResult:
    freed_bytes: int
    deleted_files: int
    errors: int


class CleanupManager:
    def __init__(
        self,
        home: Path | None = None,
        temp_root: Path | None = None,
        proc_root: Path | None = None,
    ) -> None:
        self.home = (home or Path.home()).absolute()
        self.cache_home = Path(os.environ.get("XDG_CACHE_HOME", self.home / ".cache")).absolute()
        self.data_home = Path(os.environ.get("XDG_DATA_HOME", self.home / ".local/share")).absolute()
        self.temp_root = (temp_root or Path("/tmp")).absolute()
        self.proc_root = proc_root or Path("/proc")
        self.minimum_temp_age = 7 * 24 * 60 * 60

    def scan(self) -> list[CleanupItem]:
        running = self._running_apps()
        items = []
        for key, title, detail, paths, watched in self._specifications():
            size, count = self._measure(paths)
            if not count:
                continue
            active = tuple(sorted(app for app in watched if app in running))
            items.append(CleanupItem(key, title, detail, paths, size, count, active))
        return items

    def delete(self, selected: list[CleanupItem]) -> CleanupResult:
        specifications = {spec[0]: spec for spec in self._specifications()}
        running = self._running_apps()
        freed = 0
        deleted = 0
        errors = 0
        for item in selected:
            if item.key not in specifications:
                errors += 1
                continue
            spec = specifications[item.key]
            if set(item.paths) != set(spec[3]):
                errors += 1
                continue
            if any(app in running for app in spec[4]):
                errors += 1
                continue
            for path in item.paths:
                try:
                    self._validate_path(path)
                    if not path.exists() and not path.is_symlink():
                        continue
                    if item.key == "old-temp" and time.time() - path.lstat().st_mtime < self.minimum_temp_age:
                        errors += 1
                        continue
                    size, count = self._remove(path, allow_directory=item.key != "old-temp")
                    freed += size
                    deleted += count
                except OSError:
                    errors += 1
        return CleanupResult(freed, deleted, errors)

    def _specifications(self) -> list[tuple[str, str, str, tuple[Path, ...], tuple[str, ...]]]:
        specifications = [
            (
                "thumbnails", "Miniaturas de imagens",
                "Capas e pré-visualizações temporárias. O sistema recria as que ainda forem necessárias.",
                (self.cache_home / "thumbnails",), (),
            ),
            (
                "firefox-cache", "Cache do Firefox",
                "Arquivos temporários de páginas. Não inclui favoritos, senhas ou sessões.",
                (self.cache_home / "mozilla/firefox", self.home / ".var/app/org.mozilla.firefox/cache"), ("firefox",),
            ),
            (
                "chrome-cache", "Cache do Google Chrome",
                "Arquivos temporários de páginas. Não inclui favoritos, senhas ou sessões.",
                (self.cache_home / "google-chrome", self.home / ".var/app/com.google.Chrome/cache"), ("chrome", "google-chrome"),
            ),
            (
                "chromium-cache", "Cache do Chromium",
                "Arquivos temporários de páginas. Não inclui favoritos, senhas ou sessões.",
                (self.cache_home / "chromium", self.home / ".var/app/org.chromium.Chromium/cache"), ("chromium",),
            ),
            (
                "brave-cache", "Cache do Brave",
                "Arquivos temporários de páginas. Não inclui favoritos, senhas ou sessões.",
                (self.cache_home / "BraveSoftware/Brave-Browser", self.home / ".var/app/com.brave.Browser/cache"), ("brave", "brave-browser"),
            ),
            (
                "discord-cache", "Cache do Discord",
                "Imagens e arquivos temporários do Discord. Não inclui conta ou configurações.",
                (self.cache_home / "discord", self.home / ".var/app/com.discordapp.Discord/cache"), ("discord",),
            ),
            (
                "spotify-cache", "Cache do Spotify",
                "Músicas e imagens temporárias que podem ser baixadas novamente. Não remove playlists ou conta.",
                (self.cache_home / "spotify", self.home / ".var/app/com.spotify.Client/cache"), ("spotify",),
            ),
            (
                "aur-cache", "Cache de builds do AUR",
                "Downloads, clones e compilações do yay/paru. Podem ser baixados novamente; alterações manuais nessas pastas serão perdidas.",
                (self.cache_home / "yay", self.cache_home / "paru"), ("yay", "paru", "makepkg"),
            ),
            (
                "winetricks-cache", "Downloads do Winetricks",
                "Instaladores guardados para reuso. Excluí-los não remove dependências já instaladas, mas exige novo download no futuro.",
                (self.cache_home / "winetricks",), ("winetricks",),
            ),
            (
                "old-temp", "Arquivos temporários antigos",
                "Somente arquivos e links do seu usuário em /tmp, sem pastas, com pelo menos sete dias sem modificação.",
                self._old_temp_files(), (),
            ),
            (
                "trash", "Lixeira do usuário",
                "Apaga permanentemente os arquivos que já estavam na lixeira. Eles não poderão ser restaurados depois.",
                (self.data_home / "Trash/files", self.data_home / "Trash/info"), (),
            ),
        ]
        return specifications

    def _old_temp_files(self) -> tuple[Path, ...]:
        paths = []
        cutoff = time.time() - self.minimum_temp_age
        try:
            entries = list(self.temp_root.iterdir())
        except OSError:
            return ()
        uid = os.getuid()
        for path in entries:
            try:
                stat = path.lstat()
                if stat.st_uid == uid and stat.st_mtime <= cutoff and not path.is_dir():
                    paths.append(path)
            except OSError:
                continue
        return tuple(paths)

    @staticmethod
    def _measure(paths: tuple[Path, ...]) -> tuple[int, int]:
        size = 0
        count = 0
        pending = list(paths)
        while pending:
            path = pending.pop()
            try:
                stat = path.lstat()
                if path.is_symlink() or not path.is_dir():
                    size += stat.st_size
                    count += 1
                    continue
                pending.extend(path.iterdir())
            except OSError:
                continue
        return size, count

    def _running_apps(self) -> set[str]:
        running = set()
        try:
            paths = list(self.proc_root.glob("[0-9]*/comm"))
        except OSError:
            return running
        for path in paths:
            try:
                running.add(path.read_text().strip().casefold())
            except OSError:
                continue
        return running

    def _validate_path(self, path: Path) -> None:
        protected = {Path("/"), self.home, self.cache_home, self.data_home, self.temp_root}
        if Path("/") in {self.home, self.cache_home, self.data_home, self.temp_root}:
            raise OSError("Unsafe cleanup root")
        if path.absolute() in protected:
            raise OSError("Protected cleanup path")

    @staticmethod
    def _remove(path: Path, allow_directory: bool) -> tuple[int, int]:
        stat = path.lstat()
        if path.is_symlink() or not path.is_dir():
            path.unlink()
            return stat.st_size, 1
        if not allow_directory:
            raise OSError("Directory not allowed")
        freed = 0
        deleted = 0
        for child in path.iterdir():
            size, count = CleanupManager._remove(child, True)
            freed += size
            deleted += count
        path.rmdir()
        return freed, deleted
