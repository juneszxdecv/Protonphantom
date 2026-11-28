from __future__ import annotations

import os
import shutil
import signal
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from .backups import BackupManager
from .github import GitHubClient
from .i18n import tr
from .models import BackupRecord, Game, Profile
from .processes import game_running
from .runners import RunnerManager
from .steam import SteamLibrary
from .storage import data_dir


@dataclass(frozen=True, slots=True)
class DependencyPackage:
    key: str
    description: str
    files: tuple[str, ...]


PACKAGES = {
    "vcrun2019": DependencyPackage(
        "vcrun2019",
        "Bibliotecas Microsoft Visual C++ 2015–2022 usadas por muitos jogos.",
        ("drive_c/windows/system32/vcruntime140.dll", "drive_c/windows/system32/msvcp140.dll"),
    ),
    "d3dcompiler_47": DependencyPackage(
        "d3dcompiler_47",
        "Compilador de shaders Direct3D usado por diversos jogos.",
        ("drive_c/windows/system32/d3dcompiler_47.dll",),
    ),
    "dotnet48": DependencyPackage(
        "dotnet48",
        ".NET Framework 4.8, necessário apenas para jogos que dependem dele.",
        ("drive_c/windows/Microsoft.NET/Framework64/v4.0.30319/mscorlib.dll",),
    ),
    "mf": DependencyPackage(
        "mf",
        "Media Foundation, útil quando vídeos ou cutscenes não abrem.",
        ("drive_c/windows/system32/mfplat.dll", "drive_c/windows/system32/mfreadwrite.dll"),
    ),
}

GAME_DEPENDENCIES = {
    "200260": ("d3dcompiler_47",),
    "244850": ("vcrun2019", "dotnet48"),
    "377160": ("vcrun2019", "d3dcompiler_47"),
    "489830": ("vcrun2019", "d3dcompiler_47"),
    "567640": ("mf",),
    "582010": ("vcrun2019", "d3dcompiler_47"),
    "851850": ("vcrun2019", "d3dcompiler_47"),
}


@dataclass(slots=True)
class DependencyResult:
    installed: list[str]
    skipped: list[str]
    backup: BackupRecord | None


class DependencyManager:
    def __init__(
        self,
        library: SteamLibrary,
        backups: BackupManager,
        runners: RunnerManager,
        github: GitHubClient | None = None,
        wine_path: Path | None = None,
        winetricks_path: Path | None = None,
    ) -> None:
        self.library = library
        self.backups = backups
        self.runners = runners
        self.github = github or GitHubClient()
        self.wine_path = wine_path
        self.winetricks_path = winetricks_path or data_dir() / "tools/winetricks/winetricks"
        self.log_path = data_dir() / "winetricks.log"

    def recommendations(self, game: Game) -> list[str]:
        return [key for key in GAME_DEPENDENCIES.get(game.app_id, ()) if not self.is_installed(game, key)]

    def is_installed(self, game: Game, package: str) -> bool:
        definition = PACKAGES[package]
        if not all((game.prefix_path / relative).is_file() for relative in definition.files):
            return False
        if package == "dotnet48":
            return True
        try:
            installed = (game.prefix_path / "winetricks.log").read_text(encoding="utf-8", errors="replace")
            if any(line.split() and line.split()[0] == package for line in installed.splitlines()):
                return True
        except OSError:
            pass
        return False

    def ensure_winetricks(self) -> Path:
        if self.winetricks_path.is_file():
            return self.winetricks_path
        content, commit = self.github.get_file("Winetricks/winetricks", "src/winetricks", "master")
        self.winetricks_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.winetricks_path.with_suffix(".tmp")
        temporary.write_bytes(content)
        temporary.chmod(0o755)
        temporary.replace(self.winetricks_path)
        self.winetricks_path.with_suffix(".commit").write_text(commit + "\n", encoding="ascii")
        return self.winetricks_path

    def install(
        self,
        game: Game,
        package_ids: list[str],
        progress: Callable[[str, str, int, int], None] | None = None,
        cancel: threading.Event | None = None,
        force: bool = False,
    ) -> DependencyResult:
        if game_running(game):
            raise RuntimeError(tr("Feche o jogo antes de instalar dependências no prefixo."))
        selected = list(dict.fromkeys(package_ids))
        if not selected or any(package not in PACKAGES for package in selected):
            raise ValueError("Pacote de dependência inválido")
        skipped = [] if force else [package for package in selected if self.is_installed(game, package)]
        pending = selected if force else [package for package in selected if package not in skipped]
        if not pending:
            return DependencyResult([], skipped, None)
        wine = self.wine_path or self.runners.wine_binary()
        if not wine or not wine.is_file():
            raise RuntimeError(tr("Instale o Wine-GE na área Runners antes de instalar dependências."))
        winetricks = self.ensure_winetricks()
        self._validate_wine(wine)
        backup = None
        if game.prefix_path.is_dir() or self.backups.external_paths(game):
            profile = Profile(app_id=game.app_id, proton=game.proton, launch_options=game.launch_options)
            backup = self.backups.create(game, profile, True, False, True)
        game.prefix_path.mkdir(parents=True, exist_ok=True)
        self._prepare_prefix(game, wine, cancel)
        installed = []
        for index, package in enumerate(pending, start=1):
            if cancel and cancel.is_set():
                raise RuntimeError(tr("Instalação cancelada. O backup continua disponível."))
            if progress:
                progress(package, "installing", index, len(pending))
            self._run_package(game, wine, winetricks, package, cancel)
            installed.append(package)
        if progress:
            progress("", "done", len(pending), len(pending))
        return DependencyResult(installed, skipped, backup)

    def _validate_wine(self, wine: Path) -> None:
        environment = self._base_environment(wine)
        try:
            result = subprocess.run([str(wine), "--version"], env=environment, capture_output=True, text=True, timeout=20, check=False)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise RuntimeError(tr("Não foi possível executar o Wine escolhido.")) from error
        if result.returncode != 0:
            raise RuntimeError(tr("O Wine escolhido não funcionou neste sistema. Teste outro runner."))

    @staticmethod
    def _base_environment(wine: Path) -> dict[str, str]:
        keys = ["HOME", "USER", "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "APPDIR"]
        environment = {key: os.environ[key] for key in keys if key in os.environ}
        environment.update({
            "PATH": f"{wine.parent}:{os.environ.get('PATH', '/usr/local/bin:/usr/bin:/bin')}",
            "LC_ALL": "C.UTF-8",
            "LANG": "C.UTF-8",
        })
        return environment

    def _environment(self, game: Game, wine: Path, package: str) -> dict[str, str]:
        environment = self._base_environment(wine)
        environment.update({
            "WINE": str(wine),
            "WINELOADER": str(wine),
            "WINESERVER": str(wine.parent / "wineserver"),
            "WINEPREFIX": str(game.prefix_path),
            "WINEARCH": "win64",
            "WINETRICKS_GUI": "none",
            "WINETRICKS_SUPER_QUIET": "1",
        })
        if package != "dotnet48":
            environment["WINEDLLOVERRIDES"] = "mscoree=disabled"
            environment.pop("DISPLAY", None)
            environment.pop("WAYLAND_DISPLAY", None)
        return environment

    def _prepare_prefix(self, game: Game, wine: Path, cancel: threading.Event | None) -> None:
        regedit = [
            game.prefix_path / "drive_c/windows/system32/regedit.exe",
            game.prefix_path / "drive_c/windows/syswow64/regedit.exe",
        ]
        if (game.prefix_path / "system.reg").is_file() and (game.prefix_path / "user.reg").is_file() and any(path.is_file() for path in regedit):
            return
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        action = "--update" if (game.prefix_path / "system.reg").is_file() else "--init"
        with self.log_path.open("a", encoding="utf-8") as log:
            process = subprocess.Popen(
                [str(wine), "wineboot.exe", action],
                cwd=wine.parent,
                env=self._environment(game, wine, "d3dcompiler_47"),
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        self._wait_for_process(process, cancel, 180, tr("Não foi possível preparar o prefixo do jogo. Restaure um backup antes de tentar novamente."))
        if not any(path.is_file() for path in regedit):
            raise RuntimeError(tr("O prefixo continua incompleto. Restaure um backup ou crie um novo prefixo antes de instalar dependências."))

    def _run_package(self, game: Game, wine: Path, winetricks: Path, package: str, cancel: threading.Event | None) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
        with self.log_path.open("a", encoding="utf-8") as log:
            log.write(f"\n[{timestamp}] {game.app_id}: {package}\n")
            log.flush()
            process = subprocess.Popen(
                [str(winetricks), "-q", package],
                cwd=game.install_dir if game.install_dir.is_dir() else wine.parent,
                env=self._environment(game, wine, package),
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        self._wait_for_process(process, cancel, 30 * 60, tr(f"{package} não foi instalado corretamente. Consulte {self.log_path}."))

    def _wait_for_process(self, process: subprocess.Popen, cancel: threading.Event | None, timeout: int, error: str) -> None:
        deadline = time.monotonic() + timeout
        while process.poll() is None:
            if cancel and cancel.is_set():
                self._stop_process(process)
                raise RuntimeError(tr("Instalação cancelada. O backup continua disponível."))
            if time.monotonic() >= deadline:
                self._stop_process(process)
                raise RuntimeError(error)
            if cancel:
                cancel.wait(1)
            else:
                time.sleep(1)
        if process.returncode != 0:
            raise RuntimeError(error)

    @staticmethod
    def _stop_process(process: subprocess.Popen) -> None:
        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)
        except ProcessLookupError:
            pass
