from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import __version__
from .github import GitHubClient
from .i18n import tr
from .storage import data_dir


REPOSITORY = "juneszxdecv/Protonphantom"


@dataclass(slots=True)
class UpdateInfo:
    version: str
    current_version: str
    notes: str
    page_url: str
    asset: dict[str, Any]
    checksum_asset: dict[str, Any]


@dataclass(slots=True)
class UpdateDownload:
    path: Path
    already_downloaded: bool


class UpdateManager:
    def __init__(self, github: GitHubClient | None = None, download_dir: Path | None = None) -> None:
        self.github = github or GitHubClient()
        self.download_dir = download_dir

    @staticmethod
    def version_number(value: str) -> tuple[int, int, int]:
        match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", value.strip(), re.IGNORECASE)
        if not match:
            raise RuntimeError(tr("A versão recebida do GitHub é inválida."))
        return tuple(int(part) for part in match.groups())

    def check(self) -> UpdateInfo | None:
        release = self.github.latest_release(REPOSITORY)
        version = str(release.get("tag_name") or release.get("name") or "")
        latest = self.version_number(version)
        if latest <= self.version_number(__version__):
            return None
        normalized = ".".join(str(part) for part in latest)
        asset_name = f"Proton-Phantom-{normalized}-x86_64.AppImage"
        asset = next((item for item in release["assets"] if item.get("name") == asset_name), None)
        checksum = next((item for item in release["assets"] if item.get("name") == asset_name + ".sha256"), None)
        if not asset or not checksum:
            raise RuntimeError(tr("A nova versão não oferece AppImage e checksum para uma atualização segura."))
        return UpdateInfo(
            version=normalized,
            current_version=__version__,
            notes=str(release.get("body") or "")[:6000],
            page_url=str(release.get("html_url") or f"https://github.com/{REPOSITORY}/releases/latest"),
            asset=asset,
            checksum_asset=checksum,
        )

    def destination(self, update: UpdateInfo) -> Path:
        filename = str(update.asset["name"])
        if self.download_dir:
            return self.download_dir / filename
        appimage = os.environ.get("APPIMAGE", "")
        if appimage:
            current = Path(appimage).absolute()
            if current.parent.is_dir() and os.access(current.parent, os.W_OK):
                return current.parent / filename
        downloads = Path.home() / "Downloads"
        if downloads.is_dir() and os.access(downloads, os.W_OK):
            return downloads / filename
        return data_dir() / "updates" / filename

    def download(
        self,
        update: UpdateInfo,
        progress: Callable[[int, int], None] | None = None,
        cancel: threading.Event | None = None,
    ) -> UpdateDownload:
        destination = self.destination(update)
        expected = self._checksum(update)
        if destination.is_file():
            if self._file_sha256(destination) == expected:
                return UpdateDownload(destination, True)
            raise RuntimeError(tr("Já existe um arquivo com o nome da atualização, mas o checksum é diferente. Nada foi substituído."))
        downloaded = self.github.download_asset(update.asset, progress, cancel)
        try:
            with downloaded.path.open("rb") as source:
                if source.read(4) != b"\x7fELF":
                    raise RuntimeError(tr("O arquivo baixado não é um AppImage executável válido."))
            if downloaded.sha256 != expected:
                raise RuntimeError(tr("A atualização não passou na verificação SHA-256."))
            destination.parent.mkdir(parents=True, exist_ok=True)
            temporary = tempfile.NamedTemporaryFile(prefix=".proton-phantom-update-", dir=destination.parent, delete=False)
            temporary_path = Path(temporary.name)
            try:
                with temporary, downloaded.path.open("rb") as source:
                    shutil.copyfileobj(source, temporary)
                    temporary.flush()
                    os.fsync(temporary.fileno())
                temporary_path.chmod(0o755)
                try:
                    os.link(temporary_path, destination)
                except FileExistsError as error:
                    raise RuntimeError(tr("O arquivo de atualização apareceu durante o download. Nada foi substituído.")) from error
                except OSError as error:
                    raise RuntimeError(tr("Não foi possível salvar a atualização na pasta escolhida.")) from error
            finally:
                temporary_path.unlink(missing_ok=True)
        finally:
            downloaded.path.unlink(missing_ok=True)
        return UpdateDownload(destination, False)

    def _checksum(self, update: UpdateInfo) -> str:
        content = self.github.get_text(str(update.checksum_asset["browser_download_url"]))
        tokens = content.split()
        if not tokens or len(tokens[0]) != 64 or not all(character in "0123456789abcdefABCDEF" for character in tokens[0]):
            raise RuntimeError(tr("O checksum da atualização é inválido."))
        if str(update.asset["name"]) not in tokens[1:]:
            raise RuntimeError(tr("O checksum não corresponde ao nome do AppImage."))
        return tokens[0].lower()

    @staticmethod
    def _file_sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as source:
            while chunk := source.read(1024 * 1024):
                digest.update(chunk)
        return digest.hexdigest()
