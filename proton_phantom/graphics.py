from __future__ import annotations

import hashlib
import io
import json
import os
import shlex
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING

from . import __version__
from .i18n import tr

if TYPE_CHECKING:
    from .models import Game


LSFG_URL = "https://github.com/PancakeTAS/lsfg-vk/releases/download/v1.0.0/lsfg-vk_noui.zip"
LSFG_SHA256 = "af5ee1626d9543349245520689da107c3ebc5ef3755086441fbb854173b8e096"
LSFG_SOURCE_URL = "https://github.com/PancakeTAS/lsfg-vk/tree/v1.0.0"
LSFG_LAYER_PATH = Path("share/vulkan/implicit_layer.d/VkLayer_LS_frame_generation.json")
LSFG_LIBRARY_PATH = Path("lib/liblsfg-vk.so")

BLOCKED_FRAME_GENERATION_GAMES = {
    "730": "Counter-Strike 2",
    "1172470": "Apex Legends",
    "1085660": "Destiny 2",
    "1203220": "Naraka: Bladepoint",
    "2073850": "THE FINALS",
    "2767030": "Marvel Rivals",
    "359550": "Tom Clancy's Rainbow Six Siege",
    "381210": "Dead by Daylight",
    "578080": "PUBG: Battlegrounds",
    "739630": "Phasmophobia",
    "594650": "Hunt: Showdown",
}


def tool_available(command: str) -> bool:
    if shutil.which(command):
        return True
    if command == "mangohud":
        from .tools import ToolManager
        return ToolManager().is_installed("mangohud")
    return False


def lsfg_root() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    return base / "proton-phantom" / "lsfg-vk-1.0.0"


class FrameGenerationService:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or lsfg_root()

    @property
    def installed(self) -> bool:
        return (self.root / LSFG_LIBRARY_PATH).is_file() and (self.root / LSFG_LAYER_PATH).is_file()

    def is_blocked(self, game: Game) -> bool:
        return self.is_blocked_id(game.app_id)

    @staticmethod
    def is_blocked_id(app_id: str) -> bool:
        return app_id in BLOCKED_FRAME_GENERATION_GAMES

    def install(self) -> Path:
        if self.installed:
            return self.root
        archive = self._download_archive()
        self._verify_archive(archive)
        self.root.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".lsfg-vk-", dir=self.root.parent) as temporary:
            staging = Path(temporary) / "payload"
            staging.mkdir()
            with zipfile.ZipFile(io.BytesIO(archive)) as package:
                expected = {str(LSFG_LAYER_PATH), str(LSFG_LIBRARY_PATH)}
                if set(package.namelist()) != expected:
                    raise RuntimeError(tr("O pacote de frame generation tem uma estrutura inesperada."))
                for relative in expected:
                    target = staging / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(package.read(relative))
            layer = staging / LSFG_LAYER_PATH
            manifest = json.loads(layer.read_text(encoding="utf-8"))
            manifest["layer"]["library_path"] = str(self.root / LSFG_LIBRARY_PATH)
            layer.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            shutil.copyfile(Path(__file__).parent / "assets" / "lsfg-vk-LICENSE.txt", staging / "LICENSE.md")
            self._validate_library(staging / LSFG_LIBRARY_PATH)
            previous = self.root.with_name(self.root.name + ".previous")
            if previous.exists():
                shutil.rmtree(previous)
            if self.root.exists():
                self.root.rename(previous)
            try:
                staging.rename(self.root)
            except Exception:
                if previous.exists() and not self.root.exists():
                    previous.rename(self.root)
                raise
            shutil.rmtree(previous, ignore_errors=True)
        return self.root

    def _download_archive(self) -> bytes:
        request = urllib.request.Request(LSFG_URL, headers={"User-Agent": f"Proton-Phantom/{__version__}"})
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                archive = response.read(2 * 1024 * 1024)
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise RuntimeError(tr("Não foi possível baixar o frame generation. Confira sua conexão e tente novamente.")) from error
        if len(archive) > 1024 * 1024:
            raise RuntimeError(tr("O download do frame generation não passou na verificação de segurança."))
        return archive

    @staticmethod
    def _verify_archive(archive: bytes) -> None:
        if hashlib.sha256(archive).hexdigest() != LSFG_SHA256:
            raise RuntimeError(tr("O download do frame generation não passou na verificação de segurança."))
        try:
            with zipfile.ZipFile(io.BytesIO(archive)) as package:
                if set(package.namelist()) != {str(LSFG_LAYER_PATH), str(LSFG_LIBRARY_PATH)}:
                    raise RuntimeError(tr("O pacote de frame generation tem uma estrutura inesperada."))
        except zipfile.BadZipFile as error:
            raise RuntimeError(tr("O pacote de frame generation está corrompido.")) from error

    @staticmethod
    def _validate_library(library: Path) -> None:
        try:
            result = subprocess.run(["ldd", str(library)], capture_output=True, text=True, timeout=15, check=False, env={**os.environ, "LC_ALL": "C"})
        except (OSError, subprocess.TimeoutExpired) as error:
            raise RuntimeError(tr("Não foi possível validar as bibliotecas do frame generation.")) from error
        if result.returncode != 0 or "not found" in result.stdout + result.stderr:
            raise RuntimeError(tr("Este sistema não tem todas as bibliotecas exigidas pelo lsfg-vk 1.0.0."))

    def launch_environment(self, multiplier: int, performance: bool) -> list[str]:
        if not self.installed:
            return []
        options = [
            f"VK_LAYER_PATH={shlex.quote(str(self.root / LSFG_LAYER_PATH.parent))}",
            "LSFG_LEGACY=1",
            f"LSFG_MULTIPLIER={multiplier}",
            "LSFG_FLOW_SCALE=1.0",
        ]
        if performance:
            options.append("LSFG_PERFORMANCE_MODE=1")
        return options
