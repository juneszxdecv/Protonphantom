from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
from pathlib import Path

from .graphics import FrameGenerationService, tool_available
from .models import Diagnostic, Game, Profile, SystemInfo


def _command_result(command: list[str], timeout: int = 4) -> tuple[int, str]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
        return result.returncode, (result.stdout + result.stderr).strip()
    except (OSError, subprocess.TimeoutExpired):
        return -1, ""


def _command_output(command: list[str], timeout: int = 4) -> str:
    return _command_result(command, timeout)[1]


GRAPHICS_PACKAGES = {
    "mesa", "lib32-mesa", "nvidia", "nvidia-open", "nvidia-dkms",
    "nvidia-open-dkms", "nvidia-utils", "lib32-nvidia-utils",
    "vulkan-radeon", "lib32-vulkan-radeon", "vulkan-intel",
    "lib32-vulkan-intel", "vulkan-nouveau", "lib32-vulkan-nouveau",
}


def _collect_kernel_drivers(info: SystemInfo) -> None:
    if not shutil.which("lspci"):
        return
    output = _command_output(["lspci", "-nnk"])
    drivers = []
    graphics_device = False
    for line in output.splitlines():
        if line and not line[0].isspace():
            graphics_device = bool(re.search(r"(VGA compatible|3D controller|Display controller)", line, re.IGNORECASE))
            continue
        if graphics_device:
            match = re.match(r"\s*Kernel driver in use:\s*(\S+)", line)
            if match and match.group(1) not in drivers:
                drivers.append(match.group(1))
    if drivers:
        info.driver_name = " + ".join(drivers)


def _collect_driver_packages(info: SystemInfo) -> None:
    if not shutil.which("pacman"):
        return
    status, output = _command_result(["pacman", "-Q"], timeout=8)
    if status != 0:
        return
    info.driver_packages = []
    for line in output.splitlines():
        fields = line.split(maxsplit=1)
        if fields and fields[0] in GRAPHICS_PACKAGES:
            info.driver_packages.append(line.strip())
    if not info.driver_packages:
        return
    status, output = _command_result(["pacman", "-Qu"], timeout=8)
    if status not in {0, 1} or (status == 1 and output):
        return
    for line in output.splitlines():
        fields = line.split()
        if fields and fields[0] in GRAPHICS_PACKAGES and " -> " in line:
            info.driver_updates.append(line.strip())
    info.driver_check = "update_available" if info.driver_updates else "no_pending_updates"


def collect_system_info() -> SystemInfo:
    info = SystemInfo(kernel=platform.release(), desktop=os.environ.get("XDG_CURRENT_DESKTOP", "Não identificado"))
    info.cpu_threads = os.cpu_count() or 0
    os_release = Path("/etc/os-release")
    if os_release.exists():
        values = {}
        for line in os_release.read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in line:
                key, raw = line.split("=", 1)
                values[key] = raw.strip().strip('"')
        info.distribution = values.get("PRETTY_NAME", "Linux")
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        match = re.search(r"^model name\s*:\s*(.+)$", cpuinfo.read_text(errors="replace"), re.MULTILINE)
        if match:
            info.cpu = match.group(1).strip()
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        match = re.search(r"^MemTotal:\s+(\d+)", meminfo.read_text(), re.MULTILINE)
        if match:
            info.memory_gb = round(int(match.group(1)) / 1024 / 1024, 1)
    if shutil.which("lspci"):
        output = _command_output(["lspci", "-mm"])
        devices = []
        for line in output.splitlines():
            if re.search(r'"(VGA|3D|Display)', line, re.IGNORECASE):
                fields = re.findall(r'"([^"]*)"', line)
                if len(fields) >= 4:
                    devices.append(f"{fields[1]} {fields[2]}".strip())
        if devices:
            info.gpu = " + ".join(devices)
            info.gpu_count = len(devices)
    _collect_kernel_drivers(info)
    vulkan_paths = [Path("/usr/share/vulkan/icd.d"), Path("/usr/local/share/vulkan/icd.d")]
    info.vulkan = any(path.is_dir() and any(path.glob("*.json")) for path in vulkan_paths)
    if shutil.which("nvidia-smi"):
        output = _command_output(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"], timeout=6)
        for line in output.splitlines():
            values = [value.strip() for value in line.split(',')]
            if len(values) >= 3:
                try:
                    info.gpu_memory_gb = max(info.gpu_memory_gb, round(float(values[1].split()[0]) / 1024, 1))
                except ValueError:
                    continue
                if values[2]:
                    info.driver = values[2]
                    info.driver_version = values[2]
    if not info.gpu_memory_gb:
        for path in Path("/sys/class/drm").glob("card*/device/mem_info_vram_total"):
            try:
                info.gpu_memory_gb = max(info.gpu_memory_gb, round(int(path.read_text().strip()) / 1024**3, 1))
            except (OSError, ValueError):
                continue
    if shutil.which("glxinfo"):
        output = _command_output(["glxinfo", "-B"])
        match = re.search(r"OpenGL version string:\s*(.+)", output)
        if match:
            if info.driver == "Não identificado":
                info.driver = match.group(1).strip()
            mesa = re.search(r"\bMesa\s+([^\s]+)", match.group(1))
            if mesa and not info.driver_version:
                info.driver_version = mesa.group(1)
        device = re.search(r"Device:\s*(.+)", output)
        if device and info.gpu == "Não identificada":
            info.gpu = device.group(1).strip()
    if info.driver == "Não identificado" and info.driver_name != "Não identificado":
        info.driver = info.driver_name
    _collect_driver_packages(info)
    return info


class DiagnosticsService:
    def __init__(self, system_info: SystemInfo | None = None) -> None:
        self.system_info = system_info or collect_system_info()

    def run(self, game: Game, profile: Profile) -> list[Diagnostic]:
        return [
            self._installation(game),
            self._vulkan(),
            self._prefix(game),
            self._shaders(game),
            self._storage(game),
            self._configuration(profile),
        ]

    @staticmethod
    def _installation(game: Game) -> Diagnostic:
        exists = game.install_dir.is_dir()
        return Diagnostic(
            "installation", "Arquivos do jogo", "ok" if exists else "error",
            "Pasta de instalação encontrada." if exists else "A instalação parece incompleta.",
            str(game.install_dir) if exists else "A Steam registra este jogo, mas a pasta de instalação não está acessível.",
            "" if exists else "Abra a Steam, verifique a integridade dos arquivos e tente novamente.",
        )

    def _vulkan(self) -> Diagnostic:
        available = self.system_info.vulkan
        return Diagnostic(
            "vulkan", "Vulkan e driver de vídeo", "ok" if available else "warning",
            "Vulkan está disponível neste sistema." if available else "Não encontramos um driver Vulkan.",
            f"GPU: {self.system_info.gpu}\nDriver: {self.system_info.driver}",
            "" if available else "Instale o driver Vulkan recomendado para sua GPU, incluindo a versão de 32 bits.",
        )

    @staticmethod
    def _prefix(game: Game) -> Diagnostic:
        prefix = game.prefix_path
        if not prefix.exists():
            return Diagnostic(
                "prefix", "Prefixo do Proton", "neutral", "Nenhum prefixo foi criado ainda.",
                "Isso é normal se o jogo nunca foi aberto com Proton. O prefixo guarda configurações e muitos saves.",
                "Abra o jogo uma vez pela Steam antes de alterar ou restaurar o prefixo.",
            )
        healthy = (prefix / "drive_c").is_dir() and (prefix / "user.reg").is_file()
        return Diagnostic(
            "prefix", "Prefixo do Proton", "ok" if healthy else "error",
            "Estrutura do prefixo íntegra." if healthy else "O prefixo pode estar corrompido.",
            "Os arquivos essenciais do ambiente Windows foram encontrados." if healthy else "Faltam drive_c ou user.reg. Evite apagar o prefixo antes de fazer um backup.",
            "" if healthy else "Crie um backup e teste um novo prefixo somente depois de proteger seus saves.",
        )

    @staticmethod
    def _shaders(game: Game) -> Diagnostic:
        path = game.shader_path
        exists = path.is_dir() and any(path.iterdir())
        return Diagnostic(
            "shaders", "Cache de shaders", "ok" if exists else "neutral",
            "Cache de shaders presente." if exists else "O cache ainda será criado pelo jogo.",
            "Um cache existente pode reduzir engasgos depois da compilação inicial." if exists else "Engasgos nas primeiras partidas podem indicar compilação de shaders, não necessariamente um defeito.",
            "Evite limpar o cache como primeira tentativa de correção.",
        )

    @staticmethod
    def _storage(game: Game) -> Diagnostic:
        try:
            usage = shutil.disk_usage(game.library_path)
            free_gb = usage.free / 1024**3
            healthy = free_gb >= 5
            return Diagnostic(
                "storage", "Espaço em disco", "ok" if healthy else "warning",
                f"{free_gb:.1f} GB livres nesta biblioteca.",
                "Há espaço para shaders, atualizações e o funcionamento do Proton." if healthy else "Pouco espaço pode interromper atualizações e a criação de shaders.",
                "" if healthy else "Libere espaço ou mova o jogo para outra biblioteca Steam.",
            )
        except OSError:
            return Diagnostic("storage", "Espaço em disco", "neutral", "Não foi possível verificar o disco.", "")

    def _configuration(self, profile: Profile) -> Diagnostic:
        options = profile.effective_launch_options()
        conflict = "DXVK_ASYNC=1" in options and "PROTON_NO_ESYNC" not in options
        needs_gamescope = profile.gamescope or (profile.fsr and profile.fsr_backend == "gamescope")
        missing_tools = [
            profile.mangohud and not tool_available("mangohud"),
            profile.gamemode and not tool_available("gamemoderun"),
            needs_gamescope and not tool_available("gamescope"),
        ]
        frame_generation = FrameGenerationService()
        missing_frame_generation = profile.frame_generation and not frame_generation.installed
        frame_generation_blocked = profile.frame_generation and frame_generation.is_blocked_id(profile.app_id)
        frame_generation_vulkan_missing = profile.frame_generation and not self.system_info.vulkan
        warnings = [conflict, *missing_tools, missing_frame_generation, frame_generation_blocked, frame_generation_vulkan_missing]
        actions = []
        if conflict:
            actions.append("DXVK_ASYNC depende de build DXVK específico e pode causar banimento em jogos on-line. Evite essa variável.")
        if missing_tools[0]:
            actions.append("MangoHud não está instalado. O jogo será iniciado sem a sobreposição.")
        if missing_tools[1]:
            actions.append("GameMode não está instalado. O jogo será iniciado sem a priorização de recursos.")
        if missing_tools[2]:
            actions.append("Gamescope não está instalado. A resolução e o limite pelo Gamescope não serão aplicados.")
        if missing_frame_generation:
            actions.append("O componente de frame generation não está instalado. Salve o perfil para baixá-lo com segurança.")
        if frame_generation_blocked:
            actions.append("Frame generation está bloqueado neste jogo por segurança.")
        if frame_generation_vulkan_missing:
            actions.append("Frame generation precisa de um driver Vulkan funcional.")
        return Diagnostic(
            "configuration", "Perfil de compatibilidade", "warning" if any(warnings) else "ok",
            "Revise uma variável do perfil." if any(warnings) else "Nenhum conflito conhecido no perfil.",
            f"Proton: {profile.proton}\nInicialização: {options or 'Padrão da Steam'}",
            " ".join(actions) if actions else "Altere uma opção por vez para identificar o efeito de cada ajuste.",
        )
