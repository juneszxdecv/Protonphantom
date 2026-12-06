from __future__ import annotations

import io
import json
import os
import shlex
import shutil
import subprocess
import tarfile
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .archives import validate_tar_members
from .github import GitHubClient
from .i18n import tr
from .monitor import monitor_launch_environment


@dataclass(slots=True)
class ToolRecord:
    name: str
    version: str
    path: Path
    launcher: Path
    already_installed: bool
    source_url: str


class ToolManager:
    def __init__(self, root: Path | None = None, github: GitHubClient | None = None) -> None:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
        self.root = (root or base / "proton-phantom" / "tools").resolve()
        self.github = github or GitHubClient()
        self.current = self.root / "mangohud" / "current"

    def is_installed(self, name: str) -> bool:
        if name == "mangohud":
            return (self.current / "usr/bin/mangohud").is_file() or shutil.which("mangohud") is not None
        return shutil.which(name) is not None

    def launcher_path(self) -> Path | None:
        local = self.current / "usr/bin/mangohud"
        if local.is_file():
            return local
        system = shutil.which("mangohud")
        return Path(system) if system else None

    def environment(self, app_id: str, monitor_enabled: bool) -> list[str]:
        if not (self.current / "usr/bin/mangohud").is_file():
            return monitor_launch_environment(app_id) if monitor_enabled else []
        layer_path = self.current / "usr/share/vulkan/implicit_layer.d"
        result = [f"VK_ADD_LAYER_PATH={shlex.quote(str(layer_path))}"]
        if monitor_enabled:
            result.extend(monitor_launch_environment(app_id))
        return result

    def install_mangohud(
        self,
        progress: Callable[[str, int, int], None] | None = None,
        cancel: threading.Event | None = None,
    ) -> ToolRecord:
        release = self.github.latest_release("flightlessmango/MangoHud")
        version = str(release.get("tag_name") or release.get("name") or "latest")
        if self.current.is_symlink() and self.current.resolve().name == version and self.launcher_path():
            return ToolRecord("MangoHud", version, self.current.resolve(), self.launcher_path(), True, str(release.get("html_url") or ""))
        assets = [
            asset for asset in release["assets"]
            if str(asset.get("name", "")).startswith("MangoHud-")
            and str(asset.get("name", "")).endswith(".tar.gz")
            and "Source" not in str(asset.get("name", ""))
        ]
        if len(assets) != 1:
            raise RuntimeError(tr("Não foi possível identificar o pacote portátil do MangoHud."))
        asset = assets[0]
        final_path = self.root / "mangohud" / version
        if (final_path / "usr/bin/mangohud").is_file():
            self._activate(final_path)
            return ToolRecord("MangoHud", version, final_path, final_path / "usr/bin/mangohud", True, str(release.get("html_url") or ""))
        download = self.github.download_asset(asset, lambda current, total: progress and progress("download", current, total), cancel)
        final_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.TemporaryDirectory(prefix=".mangohud-", dir=final_path.parent) as temporary:
                staging = Path(temporary) / "payload"
                staging.mkdir()
                with tarfile.open(download.path, "r:gz") as outer:
                    package = outer.extractfile("MangoHud/MangoHud-package.tar")
                    if not package:
                        raise RuntimeError(tr("O pacote do MangoHud está incompleto."))
                    content = package.read(64 * 1024 * 1024)
                with tarfile.open(fileobj=io.BytesIO(content), mode="r:") as inner:
                    validate_tar_members(inner.getmembers())
                    inner.extractall(staging)
                self._prepare(staging, final_path)
                self._validate_libraries(staging)
                if final_path.exists():
                    raise RuntimeError(tr("A versão do MangoHud já existe no destino. Revise a pasta antes de atualizar."))
                staging.rename(final_path)
            self._activate(final_path)
        finally:
            download.path.unlink(missing_ok=True)
        return ToolRecord("MangoHud", version, final_path, final_path / "usr/bin/mangohud", False, str(release.get("html_url") or ""))

    def _prepare(self, staging: Path, final_path: Path) -> None:
        launcher = staging / "usr/bin/mangohud"
        if not launcher.is_file():
            raise RuntimeError(tr("O pacote não contém o lançador do MangoHud."))
        content = launcher.read_text(encoding="utf-8")
        content = content.replace(
            '"/usr/lib/mangohud/\\$LIB/libMangoHud_shim.so"',
            f'"{final_path}/usr/lib/mangohud/\\$LIB/libMangoHud_shim.so"',
        )
        launcher.write_text(content, encoding="utf-8")
        launcher.chmod(0o755)
        for architecture, directory in [("x86_64", "lib64"), ("x86", "lib32")]:
            manifest_path = staging / f"usr/share/vulkan/implicit_layer.d/MangoHud.{architecture}.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["layer"]["library_path"] = str(final_path / f"usr/lib/mangohud/{directory}/libMangoHud.so")
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        license_content, _ = self.github.get_file("flightlessmango/MangoHud", "LICENSE", "master")
        (staging / "LICENSE.md").write_bytes(license_content)

    @staticmethod
    def _validate_libraries(staging: Path) -> None:
        for relative in ["usr/lib/mangohud/lib64/libMangoHud.so", "usr/lib/mangohud/lib64/libMangoHud_shim.so"]:
            result = subprocess.run(["ldd", str(staging / relative)], capture_output=True, text=True, timeout=20, env={**os.environ, "LC_ALL": "C"}, check=False)
            if result.returncode != 0 or "not found" in result.stdout + result.stderr:
                raise RuntimeError(tr("O MangoHud não tem todas as bibliotecas necessárias neste sistema."))

    def _activate(self, final_path: Path) -> None:
        temporary = self.current.with_name("current.tmp")
        temporary.unlink(missing_ok=True)
        temporary.symlink_to(final_path)
        temporary.replace(self.current)
