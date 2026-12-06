from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path


CLOSABLE_APPS = {
    "brave": "Brave",
    "brave-browser": "Brave",
    "chrome": "Google Chrome",
    "chromium": "Chromium",
    "discord": "Discord",
    "firefox": "Firefox",
    "google-chrome": "Google Chrome",
    "mpv": "mpv",
    "spotify": "Spotify",
    "vlc": "VLC",
}


@dataclass(slots=True)
class ProcessUsage:
    name: str
    pids: list[int]
    cpu_percent: float
    ram_gb: float
    owned: bool

    @property
    def display_name(self) -> str:
        return CLOSABLE_APPS.get(self.name.casefold(), self.name)

    @property
    def closable(self) -> bool:
        return self.owned and self.name.casefold() in CLOSABLE_APPS


@dataclass(slots=True)
class OptimizationAdvice:
    title: str
    detail: str
    kind: str


@dataclass(slots=True)
class PCSnapshot:
    cpu_percent: float
    cpu_pressure: float
    ram_total_gb: float
    ram_used_gb: float
    ram_available_gb: float
    swap_total_gb: float
    swap_used_gb: float
    io_pressure: float
    gpu_percent: float | None
    power_profile: str
    processes: list[ProcessUsage]
    advice: list[OptimizationAdvice]


@dataclass(slots=True)
class CloseAppsResult:
    closed: int
    failed: int


class PCOptimizer:
    def __init__(self, proc_root: Path | None = None) -> None:
        self.proc_root = proc_root or Path("/proc")
        self.sample_interval = 0.65

    def analyze(self) -> PCSnapshot:
        first_processes = self._read_processes()
        first_cpu = self._cpu_times()
        started = time.monotonic()
        time.sleep(self.sample_interval)
        elapsed = max(0.001, time.monotonic() - started)
        second_cpu = self._cpu_times()
        second_processes = self._read_processes()
        cpu = self._cpu_usage(first_cpu, second_cpu)
        memory = self._memory()
        processes = self._process_usage(first_processes, second_processes, elapsed, memory[0])
        snapshot = PCSnapshot(
            cpu_percent=cpu,
            cpu_pressure=self._pressure("cpu"),
            ram_total_gb=memory[0],
            ram_used_gb=memory[1],
            ram_available_gb=memory[2],
            swap_total_gb=memory[3],
            swap_used_gb=memory[4],
            io_pressure=self._pressure("io"),
            gpu_percent=self._gpu_usage(),
            power_profile=self._power_profile(),
            processes=processes,
            advice=[],
        )
        snapshot.advice = self._advice(snapshot)
        return snapshot

    def close_selected(self, selected: list[ProcessUsage]) -> CloseAppsResult:
        closed = 0
        failed = 0
        current_uid = os.getuid()
        for process in selected:
            if not process.closable:
                failed += 1
                continue
            for pid in process.pids:
                try:
                    path = self.proc_root / str(pid)
                    if path.stat().st_uid != current_uid:
                        failed += 1
                        continue
                    current = self._read_process(pid)
                    if not current or current[0].casefold() != process.name.casefold():
                        continue
                    os.kill(pid, signal.SIGTERM)
                    closed += 1
                except (OSError, ValueError, IndexError):
                    failed += 1
        return CloseAppsResult(closed, failed)

    def _read_processes(self) -> dict[int, tuple[str, int, int, bool]]:
        result = {}
        try:
            paths = list(self.proc_root.glob("[0-9]*/stat"))
        except OSError:
            return result
        uid = os.getuid()
        for path in paths:
            try:
                pid = int(path.parent.name)
                process = self._read_process(pid)
                if process:
                    result[pid] = (*process, path.stat().st_uid == uid)
            except (OSError, ValueError):
                continue
        return result

    def _read_process(self, pid: int) -> tuple[str, int, int] | None:
        try:
            content = (self.proc_root / str(pid) / "stat").read_text()
            opening = content.find("(")
            closing = content.rfind(")")
            if opening < 0 or closing <= opening:
                return None
            name = content[opening + 1:closing]
            fields = content[closing + 1:].split()
            ticks = int(fields[11]) + int(fields[12])
            ram = int(fields[21]) * os.sysconf("SC_PAGE_SIZE")
            return name, ticks, ram
        except (OSError, ValueError, IndexError):
            return None

    def _cpu_times(self) -> tuple[int, int]:
        try:
            fields = (self.proc_root / "stat").read_text().splitlines()[0].split()[1:]
            values = [int(value) for value in fields]
            return sum(values), values[3] + values[4]
        except (OSError, ValueError, IndexError):
            return 0, 0

    @staticmethod
    def _cpu_usage(first: tuple[int, int], second: tuple[int, int]) -> float:
        total = second[0] - first[0]
        idle = second[1] - first[1]
        if total <= 0:
            return 0.0
        return round(max(0.0, min(100.0, (total - idle) / total * 100)), 1)

    def _memory(self) -> tuple[float, float, float, float, float]:
        values = {}
        try:
            for line in (self.proc_root / "meminfo").read_text().splitlines():
                fields = line.split()
                if fields:
                    values[fields[0].rstrip(":")] = int(fields[1])
        except (OSError, ValueError, IndexError):
            pass
        total = values.get("MemTotal", 0) / 1024**2
        available = values.get("MemAvailable", 0) / 1024**2
        swap_total = values.get("SwapTotal", 0) / 1024**2
        swap_used = max(0.0, swap_total - values.get("SwapFree", 0) / 1024**2)
        return total, max(0.0, total - available), available, swap_total, swap_used

    def _pressure(self, resource: str) -> float:
        try:
            content = (self.proc_root / "pressure" / resource).read_text()
            match = re.search(r"^some\s+.*avg10=([\d.]+)", content, re.MULTILINE)
            return float(match.group(1)) if match else 0.0
        except (OSError, ValueError):
            return 0.0

    @staticmethod
    def _process_usage(
        first: dict[int, tuple[str, int, int, bool]],
        second: dict[int, tuple[str, int, int, bool]],
        elapsed: float,
        ram_total: float,
    ) -> list[ProcessUsage]:
        ticks_per_second = os.sysconf("SC_CLK_TCK")
        groups: dict[str, ProcessUsage] = {}
        for pid, current in second.items():
            name, ticks, ram, owned = current
            key = name.casefold()
            previous = first.get(pid)
            delta = ticks - previous[1] if previous and previous[0] == name else 0
            cpu = max(0, delta) / ticks_per_second / elapsed * 100
            if key not in groups:
                groups[key] = ProcessUsage(name, [], 0.0, 0.0, owned)
            group = groups[key]
            group.pids.append(pid)
            group.cpu_percent += cpu
            group.ram_gb += ram / 1024**3
            group.owned = group.owned and owned
        values = list(groups.values())
        weight = lambda process: process.cpu_percent + (process.ram_gb / ram_total * 100 if ram_total else 0)
        for process in values:
            process.cpu_percent = round(process.cpu_percent, 1)
            process.ram_gb = round(process.ram_gb, 2)
        return sorted(values, key=weight, reverse=True)[:10]

    @staticmethod
    def _gpu_usage() -> float | None:
        if not shutil.which("nvidia-smi"):
            return None
        try:
            result = subprocess.run(
                ["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=4, check=False,
            )
            return float(result.stdout.splitlines()[0].strip()) if result.returncode == 0 else None
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
            return None

    @staticmethod
    def _power_profile() -> str:
        if not shutil.which("powerprofilesctl"):
            return ""
        try:
            result = subprocess.run(["powerprofilesctl", "get"], capture_output=True, text=True, timeout=3, check=False)
            return result.stdout.strip() if result.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired):
            return ""

    @staticmethod
    def _advice(snapshot: PCSnapshot) -> list[OptimizationAdvice]:
        advice = []
        low_ram = snapshot.ram_total_gb > 0 and snapshot.ram_available_gb < max(2.0, snapshot.ram_total_gb * 0.15)
        if low_ram:
            process = max(snapshot.processes, key=lambda item: item.ram_gb, default=None)
            detail = "Feche apps que não estiver usando antes de abrir o jogo."
            if process:
                detail = f"{process.display_name} é o maior consumidor desta lista. {detail}"
            advice.append(OptimizationAdvice("A RAM está quase cheia", detail, "warning"))
        if low_ram and snapshot.swap_total_gb and snapshot.swap_used_gb / snapshot.swap_total_gb > 0.5:
            advice.append(OptimizationAdvice("O sistema está dependendo da swap", "Isso pode causar engasgos ao trocar de programa. Reduza o número de apps abertos.", "warning"))
        if snapshot.cpu_percent >= 85:
            process = max(snapshot.processes, key=lambda item: item.cpu_percent, default=None)
            detail = "Algum processo está ocupando a CPU. Feche tarefas pesadas antes de jogar."
            if process:
                detail = f"{process.display_name} aparece entre os maiores consumidores. Feche tarefas pesadas antes de jogar."
            advice.append(OptimizationAdvice("CPU próxima do limite", detail, "warning"))
        if snapshot.io_pressure >= 20:
            advice.append(OptimizationAdvice("O armazenamento está sob pressão", "Downloads, atualizações ou transferências podem atrasar a leitura do jogo. Aguarde essas tarefas terminarem.", "warning"))
        if snapshot.cpu_pressure >= 20 and snapshot.cpu_percent < 85:
            advice.append(OptimizationAdvice("Há processos esperando pela CPU", "Mesmo sem chegar a 100%, a fila de processos pode causar engasgos.", "warning"))
        if snapshot.power_profile == "power-saver":
            advice.append(OptimizationAdvice("O perfil economia de energia está ativo", "Ele pode limitar o desempenho. Se estiver jogando na tomada, avalie o modo Equilibrado ou Desempenho nas configurações do sistema.", "optional"))
        closable = [process for process in snapshot.processes if process.closable and process.ram_gb >= 0.2]
        if closable:
            names = ", ".join(process.display_name for process in closable[:4])
            advice.append(OptimizationAdvice("Há apps que podem ser fechados", f"Você pode selecionar abaixo: {names}. O Phantom só enviará um pedido de encerramento depois da sua confirmação.", "recommended"))
        return advice or [OptimizationAdvice("Nenhum gargalo evidente agora", "O sistema parece confortável neste instante. Para uma análise mais útil, compare os dados durante um jogo.", "ok")]
