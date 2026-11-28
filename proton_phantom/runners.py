from __future__ import annotations

import posixpath
import shutil
import tarfile
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from .github import GitHubClient, checksum_from_text
from .i18n import tr
from .steam import SteamLibrary, nested, read_vdf


@dataclass(frozen=True, slots=True)
class RunnerSource:
    key: str
    name: str
    repository: str
    description: str


RUNNER_SOURCES = (
    RunnerSource("proton-ge", "Proton-GE", "GloriousEggroll/proton-ge-custom", "Proton com correções e recursos adicionais da comunidade."),
    RunnerSource("proton-cachyos", "Proton-CachyOS", "CachyOS/proton-cachyos", "Build do Proton mantida pela equipe CachyOS."),
    RunnerSource("wine-ge", "Wine-GE", "GloriousEggroll/wine-ge-custom", "Wine para ferramentas e para quem prefere essa variante."),
)


@dataclass(slots=True)
class RunnerRecord:
    source: RunnerSource
    release: str
    path: Path
    tool_name: str
    source_url: str
    already_installed: bool


class RunnerManager:
    def __init__(self, library: SteamLibrary, github: GitHubClient | None = None, tools_dir: Path | None = None) -> None:
        self.library = library
        self.github = github or GitHubClient()
        self.tools_dir = tools_dir or (library.root / "compatibilitytools.d" if library.root else None)

    def install(
        self,
        source_key: str,
        progress: Callable[[str, int, int], None] | None = None,
        cancel: threading.Event | None = None,
    ) -> RunnerRecord:
        source = next((item for item in RUNNER_SOURCES if item.key == source_key), None)
        if not source:
            raise ValueError("Runner desconhecido")
        if not self.tools_dir:
            raise RuntimeError(tr("Localize a instalação da Steam antes de instalar um runner."))
        release = self.github.latest_release(source.repository)
        asset = self._select_asset(source, release)
        final_path = self.tools_dir / self._archive_stem(asset["name"])
        if (final_path / "compatibilitytool.vdf").is_file():
            return self._record(source, release, final_path, True)
        expected_sha512 = None
        if not (asset.get("digest") or "").startswith("sha256:"):
            checksum_asset = next(
                (item for item in release["assets"] if item.get("name") == self._archive_stem(asset["name"]) + ".sha512sum"),
                None,
            )
            if not checksum_asset:
                raise RuntimeError(tr("Esta release não oferece um checksum para validar o download."))
            expected_sha512 = checksum_from_text(self.github.get_text(checksum_asset["browser_download_url"]))
        self.tools_dir.mkdir(parents=True, exist_ok=True)
        download = self.github.download_asset(
            asset,
            lambda current, total: progress and progress("download", current, total),
            cancel,
        )
        try:
            if expected_sha512 and download.sha512 != expected_sha512:
                raise RuntimeError(tr("O download não passou na verificação SHA-512."))
            try:
                self._extract(download.path, final_path, source, progress, cancel)
            except tarfile.TarError as error:
                raise RuntimeError(tr("Não foi possível extrair o pacote do runner.")) from error
        finally:
            download.path.unlink(missing_ok=True)
        if progress:
            progress("done", 1, 1)
        return self._record(source, release, final_path, False)

    @staticmethod
    def _archive_stem(name: str) -> str:
        for suffix in (".tar.gz", ".tar.xz"):
            if name.endswith(suffix):
                return name.removesuffix(suffix)
        raise RuntimeError(tr("O formato do pacote do runner não é suportado."))

    def _select_asset(self, source: RunnerSource, release: dict[str, Any]) -> dict[str, Any]:
        def matches(name: str) -> bool:
            if source.key == "proton-ge":
                return name.startswith("GE-Proton") and name.endswith("-x86_64.tar.gz")
            if source.key == "proton-cachyos":
                return name.startswith("proton-cachyos-") and name.endswith("-slr-x86_64.tar.xz")
            return name.startswith("wine-lutris-GE") and name.endswith("-x86_64.tar.xz")

        assets = [item for item in release["assets"] if matches(str(item.get("name", "")))]
        if len(assets) != 1:
            raise RuntimeError(tr("Não foi possível identificar o pacote x86_64 correto desta release."))
        return assets[0]

    def _record(self, source: RunnerSource, release: dict[str, Any], path: Path, already_installed: bool) -> RunnerRecord:
        manifest = nested(read_vdf(path / "compatibilitytool.vdf"), "compatibilitytools", "compat_tools")
        tool_name = next(iter(manifest), path.name)
        return RunnerRecord(source, str(release.get("tag_name") or release.get("name") or path.name), path, tool_name, str(release.get("html_url") or ""), already_installed)

    def _extract(
        self,
        archive_path: Path,
        destination: Path,
        source: RunnerSource,
        progress: Callable[[str, int, int], None] | None,
        cancel: threading.Event | None,
    ) -> None:
        if destination.exists():
            raise RuntimeError(tr("A pasta de destino do runner já existe. Revise-a antes de tentar novamente."))
        assert self.tools_dir is not None
        with tempfile.TemporaryDirectory(prefix=".phantom-runner-", dir=self.tools_dir) as temporary:
            payload = Path(temporary) / "payload"
            payload.mkdir()
            with tarfile.open(archive_path, "r:*") as archive:
                members = archive.getmembers()
                total_size = self._validate_members(members)
                if shutil.disk_usage(self.tools_dir).free < total_size + 512 * 1024**2:
                    raise RuntimeError(tr("Não há espaço livre suficiente para extrair este runner."))
                extracted = 0
                for index, member in enumerate(members):
                    if cancel and cancel.is_set():
                        raise RuntimeError(tr("Instalação cancelada."))
                    archive.extract(member, payload)
                    extracted += max(0, member.size)
                    if progress and index % 128 == 0:
                        progress("extract", extracted, total_size)
            manifests = sorted(payload.rglob("compatibilitytool.vdf"), key=lambda path: len(path.parts))
            if not manifests and source.key == "wine-ge":
                manifests = [self._create_wine_manifest(payload)]
            if not manifests:
                raise RuntimeError(tr("O pacote não contém um compatibilitytool.vdf válido."))
            manifests[0].parent.rename(destination)

    @staticmethod
    def _create_wine_manifest(payload: Path) -> Path:
        wine = next(iter(sorted(payload.rglob("bin/wine"), key=lambda path: len(path.parts))), None)
        if not wine:
            raise RuntimeError(tr("O pacote do Wine-GE não contém o executável esperado."))
        root = wine.parent.parent
        launcher = root / "proton"
        launcher.write_text(
            "#!/bin/sh\n"
            "case \"${1:-}\" in run|waitforexitandrun) shift ;; esac\n"
            "SCRIPT_DIR=$(CDPATH= cd -- \"$(dirname -- \"$0\")\" && pwd)\n"
            "export WINE=\"$SCRIPT_DIR/bin/wine\"\n"
            "export WINESERVER=\"$SCRIPT_DIR/bin/wineserver\"\n"
            "export WINELOADER=\"$WINE\"\n"
            "export WINEPREFIX=\"${STEAM_COMPAT_DATA_PATH:-$SCRIPT_DIR}/pfx\"\n"
            "export WINEARCH=win64\n"
            "mkdir -p \"$WINEPREFIX\"\n"
            "if [ ! -f \"$WINEPREFIX/drive_c/windows/Microsoft.NET/Framework64/v4.0.30319/mscorlib.dll\" ]; then\n"
            "  export WINEDLLOVERRIDES=\"${WINEDLLOVERRIDES:-mscoree=disabled}\"\n"
            "fi\n"
            "exec \"$WINE\" \"$@\"\n",
            encoding="utf-8",
        )
        launcher.chmod(0o755)
        manifest = root / "compatibilitytool.vdf"
        manifest.write_text(
            '"compatibilitytools"\n{\n  "compat_tools"\n  {\n    "Wine-GE"\n    {\n'
            '      "install_path" "."\n      "display_name" "Wine-GE"\n'
            '      "from_oslist" "windows"\n      "to_oslist" "linux"\n'
            "    }\n  }\n}\n",
            encoding="utf-8",
        )
        return manifest

    @staticmethod
    def _validate_members(members: list[tarfile.TarInfo]) -> int:
        total_size = 0
        if len(members) > 100000:
            raise RuntimeError(tr("O pacote contém arquivos demais."))
        for member in members:
            name = PurePosixPath(member.name)
            if name.is_absolute() or ".." in name.parts:
                raise RuntimeError(tr("O pacote contém um caminho inseguro."))
            if member.isreg():
                total_size += member.size
            elif not (member.isdir() or member.issym() or member.islnk()):
                raise RuntimeError(tr("O pacote contém um tipo de arquivo não permitido."))
            if member.issym():
                target = posixpath.normpath(posixpath.join(posixpath.dirname(member.name), member.linkname))
                if target == ".." or target.startswith("../") or target.startswith("/"):
                    raise RuntimeError(tr("O pacote contém um link inseguro."))
            elif member.islnk():
                target = posixpath.normpath(member.linkname)
                if target == ".." or target.startswith("../") or target.startswith("/"):
                    raise RuntimeError(tr("O pacote contém um link inseguro."))
            if total_size > 8 * 1024**3:
                raise RuntimeError(tr("O pacote excede o tamanho máximo permitido depois de extraído."))
        return total_size

    def wine_binary(self) -> Path | None:
        if self.tools_dir:
            candidates = sorted(self.tools_dir.glob("wine*/bin/wine"), reverse=True)
            existing = next((path for path in candidates if path.is_file()), None)
            if existing:
                return existing
        system_wine = shutil.which("wine")
        return Path(system_wine) if system_wine else None
