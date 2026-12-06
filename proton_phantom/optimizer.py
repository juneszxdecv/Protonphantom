from __future__ import annotations

import os
import re
import shlex
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

from .backups import BackupManager
from .community import CommunityService, CommunitySummary
from .graphics import FrameGenerationService
from .models import BackupRecord, Game, Profile
from .processes import game_running
from .pulse import PulseService
from .steam import SteamLibrary
from .storage import ProfileStore, data_dir


OFFICIAL_PROTON = {
    "Proton - Experimental": "1493710",
    "Proton 11.0": "4628710",
    "Proton 10.0": "3658110",
    "Proton 9.0": "2805730",
    "Proton 8.0": "2348590",
    "Proton 7.0": "1887720",
}


@dataclass(slots=True)
class ProtonRecommendation:
    version: str
    app_id: str
    reason: str
    source_url: str
    tier: str
    reports: int
    needs_install: bool
    positive: int = 0
    confidence: str = "Baixa"


@dataclass(slots=True)
class OptimizationPlan:
    game: Game
    profile: Profile
    recommendation: ProtonRecommendation


@dataclass(slots=True)
class OptimizationResult:
    plan: OptimizationPlan
    backup: BackupRecord | None


class OptimizationCancelled(RuntimeError):
    pass


class GameOptimizer:
    def __init__(
        self,
        library: SteamLibrary,
        backups: BackupManager,
        profiles: ProfileStore,
        community: CommunityService,
        prefer_installed: bool = True,
    ) -> None:
        self.library = library
        self.backups = backups
        self.profiles = profiles
        self.community = community
        self.frame_generation = FrameGenerationService()
        self.monitor = None
        self.prefer_installed = prefer_installed
        self.uri_opener = self._open_desktop_uri
        self.pulse = PulseService()
        self.install_timeout = 15 * 60
        self.shutdown_timeout = 10
        self.launch_timeout = 90
        self.poll_interval = 2.0
        self.log_path = data_dir() / "optimizer.log"

    def prepare(self, game: Game) -> OptimizationPlan:
        summary: CommunitySummary | None = None
        warning = ""
        try:
            summary = self.community.get(game.app_id, allow_network=True)
        except (RuntimeError, OSError, ValueError) as error:
            warning = str(error)
        try:
            reports = self.pulse.get(game.app_id, allow_network=True)
        except (RuntimeError, OSError, ValueError):
            reports = []
        current = self.profiles.get(game.app_id, game.proton, game.launch_options)
        profile = Profile.from_dict(current.to_dict())
        if profile.frame_generation:
            if self.frame_generation.is_blocked(game):
                raise RuntimeError("Frame generation está desativado neste jogo por segurança.")
            if not profile.frame_generation_acknowledged:
                raise RuntimeError("Ative e confirme o frame generation pelo perfil do jogo antes de continuar.")
            self.frame_generation.install()
        recommendation = self._recommend(game, summary, warning, reports)
        profile.proton = recommendation.version
        native_options = self._native_runtime_options(game, profile.proton)
        if native_options and native_options not in profile.environment:
            profile.environment = f"{native_options} {profile.environment}".strip()
            recommendation.reason += " As bibliotecas nativas necessárias serão carregadas da Steam Runtime."
        return OptimizationPlan(game=game, profile=profile, recommendation=recommendation)

    def _native_runtime_options(self, game: Game, proton: str) -> str:
        if proton != "Automático" or not game.install_dir.is_dir():
            return ""
        executable = self._native_executable(game)
        if not executable:
            return ""
        environment = os.environ.copy()
        environment["LD_LIBRARY_PATH"] = f"{game.install_dir}:/usr/lib:{self.library.root / 'steamrt64'}"
        try:
            result = subprocess.run(
                ["ldd", str(executable)],
                env=environment,
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return ""
        missing = result.stdout + result.stderr
        needs_openal = "libopenal.so.1 => not found" in missing
        needs_png = "libpng12.so.0 => not found" in missing
        if not needs_openal and not needs_png:
            return ""
        openal = next(iter(sorted(
            self.library.root.glob("steamapps/common/SteamLinuxRuntime_soldier/soldier_platform_*/files/lib/x86_64-linux-gnu/libopenal.so.1.*"),
            reverse=True,
        )), None)
        runtime_lib = self.library.root / "steamapps/common/SteamLinuxRuntime/steam-runtime/lib/x86_64-linux-gnu"
        parts = []
        if needs_openal and openal:
            parts.append(f"LD_PRELOAD={shlex.quote(str(openal))}")
        library_path = f".:/usr/lib:{shlex.quote(str(runtime_lib))}:{shlex.quote(str(self.library.root / 'steamrt64'))}"
        parts.append(f"LD_LIBRARY_PATH={library_path}")
        return " ".join(parts) if (needs_openal and openal) or needs_png else ""

    @staticmethod
    def _native_executable(game: Game) -> Path | None:
        try:
            for candidate in game.install_dir.iterdir():
                if not candidate.is_file() or candidate.suffix == ".so":
                    continue
                try:
                    with candidate.open("rb") as source:
                        if source.read(4) == b"\x7fELF":
                            return candidate
                except OSError:
                    continue
        except OSError:
            return None
        return None

    def _recommend(
        self,
        game: Game,
        summary: CommunitySummary | None,
        warning: str,
        reports: list[dict] | None = None,
    ) -> ProtonRecommendation:
        source = summary.source_url if summary else f"https://www.protondb.com/app/{game.app_id}"
        community_choice = self._best_reported_version(reports or [])
        if community_choice:
            version, positive, total, ratio, confidence = community_choice
            reason = (
                f"{positive} de {total} relatórios recentes são Gold ou Platinum com {version} "
                f"({ratio:.0%} de avaliações positivas). Confiança: {confidence.lower()}."
            )
            if self.prefer_installed and self._needs_install(version):
                alternative = self._installed_alternative(reports or [], version, summary)
                if alternative:
                    installed_version, installed_choice = alternative
                    if installed_choice:
                        version, positive, total, ratio, confidence = installed_choice
                        reason = (
                            f"{positive} de {total} relatórios recentes são Gold ou Platinum com {version} "
                            f"({ratio:.0%}). Esta versão já está instalada e evita um novo download."
                        )
                    else:
                        version = installed_version
                        reason += f" O {version} já está instalado e será usado para evitar um download desnecessário."
            return ProtonRecommendation(
                version,
                OFFICIAL_PROTON.get(version, ""),
                reason,
                f"https://www.proton-pulse.com/app.html?appid={game.app_id}",
                summary.tier if summary else "pending",
                total,
                self._needs_install(version),
                positive,
                confidence,
            )
        if summary is None:
            version = game.proton
            reason = warning or "Ainda não há relatórios suficientes. A configuração atual será preservada."
            return ProtonRecommendation(version, OFFICIAL_PROTON.get(version, ""), reason, source, "pending", 0, self._needs_install(version))
        tier = summary.trending_tier or summary.tier
        reports = summary.total
        if reports >= 5 and tier in {"silver", "bronze", "borked"}:
            version = "Proton - Experimental"
            reason = (
                f"A classificação recente é {summary.tier_label.lower()} em {reports} relatórios. "
                "O Experimental será usado para testar as correções mais recentes da Valve."
            )
        else:
            version = "Automático"
            if reports:
                reason = (
                    f"A classificação recente é {summary.tier_label.lower()} em {reports} relatórios. "
                    "O padrão recomendado pela Steam é a escolha mais conservadora."
                )
            else:
                reason = "O padrão da Steam será usado porque não há consenso suficiente para trocar o Proton."
        return ProtonRecommendation(
            version,
            OFFICIAL_PROTON.get(version, ""),
            reason,
            source,
            tier,
            reports,
            self._needs_install(version),
        )

    def _installed_alternative(
        self,
        reports: list[dict],
        recommended_version: str,
        summary: CommunitySummary | None,
    ) -> tuple[str, tuple[str, int, int, float, str] | None] | None:
        installed = set(self.library.proton_versions)
        best_installed = self._best_reported_version(reports, installed)
        if best_installed:
            return best_installed[0], best_installed
        tier = summary.tier if summary else "pending"
        if tier in {"silver", "bronze", "borked"}:
            if recommended_version == "Proton - Experimental" and recommended_version in installed:
                return recommended_version, None
            return None
        stable = [version for version in installed if re.fullmatch(r"Proton \d+\.0", version)]
        if stable:
            newest = max(stable, key=lambda version: int(version.split()[1].split(".")[0]))
            return newest, None
        if "Proton - Experimental" in installed:
            return "Proton - Experimental", None
        return None

    @staticmethod
    def _best_reported_version(
        reports: list[dict],
        allowed_versions: set[str] | None = None,
    ) -> tuple[str, int, int, float, str] | None:
        groups: dict[str, list[dict]] = {}
        for report in reports[-100:]:
            raw_version = report.get("protonVersion", "").strip().lower()
            if "experimental" in raw_version:
                version = "Proton - Experimental"
            else:
                match = re.search(r"(\d+)\.0(?:-|$)", raw_version)
                version = f"Proton {match.group(1)}.0" if match else ""
            if version in OFFICIAL_PROTON and (allowed_versions is None or version in allowed_versions):
                groups.setdefault(version, []).append(report)
        candidates = []
        for version, items in groups.items():
            positive = sum(item.get("rating") in {"platinum", "gold"} for item in items)
            total = len(items)
            if total < 3 or positive < 3:
                continue
            ratio = positive / total
            if ratio < 0.55:
                continue
            confidence = "Alta" if positive >= 10 and ratio >= 0.7 else "Moderada"
            score = ratio * (1 - 0.5 ** (positive / 10))
            candidates.append((score, positive, version, total, ratio, confidence))
        if not candidates:
            return None
        _, positive, version, total, ratio, confidence = max(candidates)
        return version, positive, total, ratio, confidence

    def _needs_install(self, version: str) -> bool:
        return version != "Automático" and version not in self.library.proton_versions

    def execute(self, plan: OptimizationPlan, progress, cancel: threading.Event) -> OptimizationResult:
        game = plan.game
        recommendation = plan.recommendation
        if self._game_running(game):
            raise RuntimeError("Feche o jogo antes de iniciar a otimização.")
        self._log(f"INÍCIO {game.app_id} com {recommendation.version}")
        self._check_cancel(cancel)
        unchanged = (
            plan.profile.proton == game.proton
            and plan.profile.effective_launch_options() == game.launch_options
        )
        if unchanged:
            progress("launch", f"{recommendation.version} já está ativo. Iniciando {game.name}...")
            self._launch_game(game, cancel, plan.profile)
            self._log(f"CONCLUÍDO {game.app_id}")
            return OptimizationResult(plan=plan, backup=None)
        backup: BackupRecord | None = None
        if game.prefix_path.is_dir() or self.backups.external_paths(game):
            progress("backup", "Criando backup do prefixo, Steam Cloud e controles...")
            backup = self.backups.create(game, self.profiles.get(game.app_id, game.proton, game.launch_options), True, False, True)
        self._check_cancel(cancel)
        if recommendation.needs_install:
            if not recommendation.app_id:
                raise RuntimeError("A versão recomendada não tem um pacote oficial identificado.")
            progress("install", f"Instalando {recommendation.version} pela Steam. Confirme se o cliente solicitar.")
            self._install_tool(recommendation.version, recommendation.app_id, cancel)
            self.library.scan()
        self._check_cancel(cancel)
        progress("steam", "Fechando a Steam para aplicar a configuração com segurança...")
        shutdown_complete = self._shutdown_steam_if_needed(cancel)
        launched = False
        try:
            progress("profile", f"Aplicando {recommendation.version} e salvando o perfil...")
            with self._configuration_snapshot() as restore:
                try:
                    self.library.apply_profile(plan.profile)
                    self.profiles.save(plan.profile)
                except Exception:
                    restore()
                    raise
            game.proton = plan.profile.proton
            game.launch_options = plan.profile.effective_launch_options()
            self._check_cancel(cancel)
            progress("launch", f"Abrindo {game.name} com {recommendation.version}...")
            self._launch_game(game, cancel, plan.profile)
            launched = True
        except Exception:
            if shutdown_complete and not launched:
                self._start_process(["steam"])
            raise
        self._log(f"CONCLUÍDO {game.app_id}")
        return OptimizationResult(plan=plan, backup=backup)

    def _launch_game(self, game: Game, cancel: threading.Event, profile: Profile) -> None:
        if self.monitor and profile.monitor_performance:
            self.monitor.prepare_launch(game.app_id)
        self._start_process(["steam"])
        self._wait_for_steam_ready(cancel)
        self._open_steam_uri(game.app_id)
        self._wait_for_game(game, cancel)

    def _open_steam_uri(self, app_id: str) -> None:
        uri = f"steam://rungameid/{app_id}"
        self._log(f"Abrindo jogo pela integração URI: {uri}")
        try:
            if self.uri_opener(uri) is False:
                raise RuntimeError("O desktop recusou a URI.")
        except (GLib.Error, OSError, RuntimeError) as error:
            self._log(f"Falha na integração URI ({error}); usando xdg-open")
            self._open_xdg(uri)

    def _open_xdg(self, uri: str) -> None:
        try:
            result = subprocess.run(
                ["xdg-open", uri],
                env=self._process_environment(),
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise RuntimeError(f"Não foi possível executar xdg-open: {error}") from error
        self._log(f"xdg-open saída {result.returncode}: {result.stderr.strip()}")
        if result.returncode != 0:
            raise RuntimeError(f"xdg-open falhou ({result.returncode}): {result.stderr.strip()}")

    @staticmethod
    def _open_desktop_uri(uri: str) -> bool:
        return Gio.AppInfo.launch_default_for_uri(uri, None)

    def _wait_for_steam_ready(self, cancel: threading.Event) -> None:
        started = time.monotonic()
        while time.monotonic() - started < self.launch_timeout:
            if self._steam_master_pid() is not None:
                self._log("Steam pronta para receber comandos")
                return
            self._check_cancel(cancel)
            time.sleep(self.poll_interval)
        raise RuntimeError("A Steam abriu, mas não ficou pronta para iniciar o jogo no tempo esperado.")

    def _install_tool(self, version: str, app_id: str, cancel: threading.Event) -> None:
        self._wait_for_installation(app_id, version, lambda: self._tool_installed(version), cancel)

    def install_steam_app(self, app_id: str, name: str, cancel: threading.Event) -> bool:
        if self.library.is_app_installed(app_id):
            return False
        self._wait_for_installation(app_id, name, lambda: self.library.is_app_installed(app_id), cancel)
        return True

    def _wait_for_installation(self, app_id: str, name: str, installed, cancel: threading.Event) -> None:
        self._start_process(["steam", "-silent", "+app_install", app_id])
        started = time.monotonic()
        while time.monotonic() - started < self.install_timeout:
            self._check_cancel(cancel)
            if installed():
                return
            time.sleep(self.poll_interval)
        raise RuntimeError(f"A instalação de {name} não terminou no tempo esperado. Verifique os downloads da Steam.")

    def _tool_installed(self, version: str) -> bool:
        for library in self.library.library_paths:
            if (library / "steamapps/common" / version / "proton").is_file():
                return True
        return False

    def _shutdown_steam_if_needed(self, cancel: threading.Event) -> bool:
        if not self._steam_running():
            return False
        self._start_process(["steam", "-shutdown"])
        if self._wait_for_steam_exit(cancel, min(3, self.shutdown_timeout)):
            return True
        self._log("Desligamento direto não confirmado; tentando steam://exit")
        self._start_process(["steam", "steam://exit"])
        if self._wait_for_steam_exit(cancel, self.shutdown_timeout):
            return True
        master_pid = self._steam_master_pid()
        if master_pid is not None:
            self._log(f"Enviando SIGTERM ao PID mestre {master_pid}")
            os.kill(master_pid, signal.SIGTERM)
            if self._wait_for_steam_exit(cancel, self.shutdown_timeout):
                return True
        raise RuntimeError("A Steam não fechou após os comandos de saída e SIGTERM. Feche-a manualmente e tente novamente.")

    def _steam_master_pid(self) -> int | None:
        try:
            pid = int((Path.home() / ".steam/steam.pid").read_text().strip())
            process = Path("/proc") / str(pid)
            if not process.is_dir():
                return None
            pipe = Path.home() / ".steam/steam.pipe"
            for descriptor in (process / "fd").iterdir():
                try:
                    if descriptor.resolve() == pipe:
                        return pid
                except OSError:
                    continue
        except (OSError, ValueError):
            return None
        return None

    def _wait_for_steam_exit(self, cancel: threading.Event, timeout: float) -> bool:
        started = time.monotonic()
        while self._steam_running():
            if time.monotonic() - started >= timeout:
                return False
            self._check_cancel(cancel)
            time.sleep(self.poll_interval)
        return True

    def _wait_for_game(self, game: Game, cancel: threading.Event) -> None:
        started = time.monotonic()
        while time.monotonic() - started < self.launch_timeout:
            if self._game_running(game):
                self._log(f"Jogo detectado: {game.app_id}")
                return
            self._check_cancel(cancel)
            time.sleep(self.poll_interval)
        raise RuntimeError("O comando de inicialização foi enviado, mas o jogo não foi detectado. Verifique a janela da Steam.")

    def _steam_running(self) -> bool:
        result = subprocess.run(["pgrep", "-x", "steam"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        return result.returncode == 0

    def _log(self, message: str) -> None:
        timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
        safe_message = message.replace(str(Path.home()), "<pasta-pessoal>")
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as log:
            log.write(f"{timestamp} {safe_message}\n")

    def _process_environment(self) -> dict[str, str]:
        keys = [
            "HOME", "DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "XAUTHORITY",
            "DBUS_SESSION_BUS_ADDRESS", "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE",
            "KDE_SESSION_VERSION", "KDE_FULL_SESSION", "LANG", "LC_ALL",
            "XDG_DATA_HOME", "XDG_CONFIG_HOME", "QT_QPA_PLATFORM", "STEAM_RUNTIME",
        ]
        environment = {key: os.environ[key] for key in keys if key in os.environ}
        environment["PATH"] = f"/usr/local/sbin:/usr/local/bin:/usr/bin:/bin:{Path.home() / '.local/bin'}"
        environment["XDG_DATA_DIRS"] = "/usr/local/share:/usr/share"
        return environment

    def _start_process(self, arguments: list[str]) -> None:
        environment = self._process_environment()
        is_flatpak = self.library.root and ".var/app/com.valvesoftware.Steam" in str(self.library.root)
        if arguments[0] == "steam" and not is_flatpak and not self._steam_running():
            launcher = self.library.root / "steam.sh"
            if launcher.is_file():
                arguments = [str(launcher), *arguments[1:]]
        if is_flatpak and shutil.which("flatpak"):
            arguments = ["flatpak", "run", "com.valvesoftware.Steam", *arguments[1:]]
        self._log(f"COMANDO {' '.join(arguments)}")
        subprocess.Popen(arguments, env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    @staticmethod
    def _check_cancel(cancel: threading.Event) -> None:
        if cancel.is_set():
            raise OptimizationCancelled("Operação cancelada. Nenhuma nova etapa será executada.")

    def _game_running(self, game: Game) -> bool:
        return game_running(game)

    def _configuration_snapshot(self):
        temporary = tempfile.TemporaryDirectory(prefix="proton-phantom-config-")
        root = Path(temporary.name)
        copies: list[tuple[Path, Path]] = []
        paths = [self.library.root / "config/config.vdf", *self.library._localconfig_paths()[:1]]
        for index, path in enumerate(paths):
            if path.is_file():
                destination = root / f"{index}.vdf"
                shutil.copy2(path, destination)
                copies.append((path, destination))

        def restore() -> None:
            for original, copied in copies:
                shutil.copy2(copied, original)

        class Snapshot:
            def __enter__(self):
                return restore

            def __exit__(self, *_args):
                temporary.cleanup()

        return Snapshot()
