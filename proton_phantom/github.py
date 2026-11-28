from __future__ import annotations

import base64
import hashlib
import json
import tempfile
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import __version__
from .i18n import tr


@dataclass(slots=True)
class DownloadedAsset:
    path: Path
    size: int
    sha256: str
    sha512: str


class GitHubClient:
    def __init__(self) -> None:
        self.headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": f"Proton-Phantom/{__version__}",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def _open(self, url: str, timeout: int = 30):
        if not url.startswith("https://"):
            raise ValueError("URL insegura")
        return urllib.request.urlopen(urllib.request.Request(url, headers=self.headers), timeout=timeout)

    def get_json(self, url: str, max_size: int = 8 * 1024 * 1024) -> Any:
        try:
            with self._open(url) as response:
                content = response.read(max_size + 1)
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise RuntimeError(tr("Não foi possível consultar o GitHub. Verifique sua conexão ou tente novamente mais tarde.")) from error
        if len(content) > max_size:
            raise RuntimeError(tr("A resposta do GitHub excedeu o tamanho esperado."))
        try:
            return json.loads(content)
        except ValueError as error:
            raise RuntimeError(tr("O GitHub retornou uma resposta inválida.")) from error

    def latest_release(self, repository: str) -> dict[str, Any]:
        release = self.get_json(f"https://api.github.com/repos/{repository}/releases/latest")
        if not isinstance(release, dict) or not isinstance(release.get("assets"), list):
            raise RuntimeError(tr("Não foi possível encontrar os arquivos da versão mais recente."))
        return release

    def get_text(self, url: str, max_size: int = 8192) -> str:
        try:
            with self._open(url) as response:
                content = response.read(max_size + 1)
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise RuntimeError(tr("Não foi possível baixar o checksum do pacote.")) from error
        if len(content) > max_size:
            raise RuntimeError(tr("O checksum recebido é inválido."))
        return content.decode("utf-8", errors="strict")

    def get_file(self, repository: str, path: str, reference: str) -> tuple[bytes, str]:
        data = self.get_json(f"https://api.github.com/repos/{repository}/contents/{path}?ref={reference}")
        if not isinstance(data, dict) or data.get("encoding") != "base64":
            raise RuntimeError(tr("Não foi possível baixar uma ferramenta necessária."))
        try:
            content = base64.b64decode(data["content"])
        except (KeyError, ValueError, TypeError) as error:
            raise RuntimeError(tr("A ferramenta baixada está corrompida.")) from error
        digest = hashlib.sha1(f"blob {len(content)}\0".encode() + content).hexdigest()
        if digest != data.get("sha"):
            raise RuntimeError(tr("A ferramenta baixada não passou na verificação de integridade."))
        return content, digest

    def download_asset(
        self,
        asset: dict[str, Any],
        progress: Callable[[int, int], None] | None = None,
        cancel: threading.Event | None = None,
    ) -> DownloadedAsset:
        url = asset.get("browser_download_url", "")
        expected_size = int(asset.get("size") or 0)
        if not url.startswith("https://") or expected_size <= 0 or expected_size > 2 * 1024**3:
            raise RuntimeError(tr("O arquivo da release é inválido ou grande demais."))
        sha256 = hashlib.sha256()
        sha512 = hashlib.sha512()
        downloaded = 0
        temporary = tempfile.NamedTemporaryFile(prefix="proton-phantom-download-", delete=False)
        path = Path(temporary.name)
        try:
            with temporary, self._open(url, timeout=60) as response:
                while chunk := response.read(1024 * 1024):
                    if cancel and cancel.is_set():
                        raise RuntimeError(tr("Download cancelado."))
                    temporary.write(chunk)
                    sha256.update(chunk)
                    sha512.update(chunk)
                    downloaded += len(chunk)
                    if downloaded > expected_size or downloaded > 2 * 1024**3:
                        raise RuntimeError(tr("O download excedeu o tamanho informado pela release."))
                    if progress:
                        progress(downloaded, expected_size)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        if downloaded != expected_size:
            path.unlink(missing_ok=True)
            raise RuntimeError(tr("O download ficou incompleto. Tente novamente."))
        expected_digest = asset.get("digest") or ""
        if expected_digest.startswith("sha256:") and sha256.hexdigest() != expected_digest.removeprefix("sha256:"):
            path.unlink(missing_ok=True)
            raise RuntimeError(tr("O download não passou na verificação de integridade."))
        return DownloadedAsset(path, downloaded, sha256.hexdigest(), sha512.hexdigest())


def checksum_from_text(content: str) -> str:
    for token in content.split():
        if len(token) == 128 and all(character in "0123456789abcdefABCDEF" for character in token):
            return token.lower()
    raise RuntimeError(tr("O arquivo de checksum é inválido."))
