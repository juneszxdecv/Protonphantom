from __future__ import annotations

import csv
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from .i18n import tr

if TYPE_CHECKING:
    from .models import Game, Profile, SystemInfo


def monitor_root() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    return base / "proton-phantom" / "monitor"


def monitor_launch_environment(app_id: str) -> list[str]:
    config = (
        f"output_folder={monitor_root() / app_id},output_file=phantom.csv,"
        "autostart_log=1,log_interval=1000,fps=1,frametime=1,"
        "permit_upload=0,upload_logs=0"
    )
    return [f"MANGOHUD_CONFIG={shlex.quote(config)}"]


@dataclass(slots=True)
class SessionSummary:
    app_id: str
    game_name: str
    started_at: str
    duration_seconds: int
    samples: int
    cpu_average: float
    cpu_peak: float
    ram_average_gb: float
    ram_peak_gb: float
    gpu_average: float
    gpu_peak: float
    fps_average: float
    fps_min: float
    fps_max: float
    fps_samples: int
    advice: list[str]

    @classmethod
    def from_dict(cls, data: dict) -> "SessionSummary":
        allowed = cls.__dataclass_fields__.keys()
        return cls(**{key: value for key, value in data.items() if key in allowed})

    def to_dict(self) -> dict:
        return asdict(self)


class GameMonitor:
    def __init__(self) -> None:
        self.active_game = None
        self.waiting = False
        self._stop = threading.Event()
        self._fps_rows = 0
        self._previous_ticks: dict[int, int] = {}
        self._last_cpu_sample = 0.0
        self._samples: list[tuple[float | None, float, float | None]] = []
        self._fps: list[float] = []
        self._started_monotonic = 0.0
        self._started_wall = datetime.now().astimezone()

    def start(self, game: Game, on_finished: Callable[[SessionSummary], None], on_status: Callable[[str], None] | None = None) -> None:
        if self.active_game:
            raise RuntimeError(tr("Já existe uma sessão sendo monitorada."))
        self.active_game = game
        self.waiting = True
        self._stop.clear()
        self._fps_rows = 0
        self._previous_ticks = {}
        self._samples = []
        self._fps = []
        self._started_monotonic = 0.0
        self._started_wall = datetime.now().astimezone()
        from .processes import game_running
        if not game_running(game):
            self._archive_log(game.app_id)
        if on_status:
            on_status("waiting")

        def work() -> None:
            summary = self._run(game, on_status)
            on_finished(summary)

        threading.Thread(target=work, daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def prepare_launch(self, app_id: str) -> None:
        (monitor_root() / app_id).mkdir(parents=True, exist_ok=True)
        if not self.active_game or self.active_game.app_id != app_id:
            self._archive_log(app_id)

    def _archive_log(self, app_id: str) -> None:
        path = monitor_root() / app_id / "phantom.csv"
        if not path.is_file() or path.stat().st_size == 0:
            return
        destination = path.with_name(f"phantom-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.csv")
        path.rename(destination)

    def _run(self, game: Game, on_status: Callable[[str], None] | None) -> SessionSummary:
        from .processes import game_processes
        seen = False
        while not self._stop.is_set():
            processes = game_processes(game)
            if not processes:
                if seen:
                    break
                self._stop.wait(2)
                continue
            if not seen:
                seen = True
                self.waiting = False
                self._started_monotonic = time.monotonic()
                self._started_wall = datetime.now().astimezone()
                if on_status:
                    on_status("running")
            sample = self._collect(processes)
            self._samples.append(sample)
            self._fps.extend(self._read_new_fps(game.app_id))
            self._stop.wait(2)
        self.active_game = None
        self.waiting = False
        summary = self._summary(game)
        self._save(summary)
        return summary

    def _collect(self, processes: set[int]) -> tuple[float | None, float, float | None]:
        now = time.monotonic()
        elapsed = max(0.001, now - self._last_cpu_sample)
        ticks_per_second = os.sysconf("SC_CLK_TCK")
        current_ticks = {}
        ram = 0
        for pid in processes:
            try:
                stat = Path(f"/proc/{pid}/stat").read_text()
                fields = stat[stat.rfind(")") + 1:].split()
                current_ticks[pid] = int(fields[11]) + int(fields[12])
                status = Path(f"/proc/{pid}/status").read_text()
                match = re.search(r"^VmRSS:\s+(\d+) kB", status, re.MULTILINE)
                if match:
                    ram += int(match.group(1))
            except (OSError, ValueError, IndexError):
                continue
        cpu = None
        if self._previous_ticks and self._last_cpu_sample:
            cpu = sum(max(0, current_ticks[pid] - self._previous_ticks.get(pid, current_ticks[pid])) for pid in current_ticks)
            cpu = cpu / ticks_per_second / elapsed * 100
        self._previous_ticks = current_ticks
        self._last_cpu_sample = now
        gpu = self._gpu_usage()
        return cpu, ram / 1024**2, gpu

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
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return None

    def _read_new_fps(self, app_id: str) -> list[float]:
        path = monitor_root() / app_id / "phantom.csv"
        if not path.is_file():
            return []
        try:
            rows = list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8", errors="replace"))))
        except (OSError, csv.Error):
            return []
        values = []
        for row in rows[self._fps_rows:]:
            for key, value in row.items():
                if key and key.strip().casefold() == "fps":
                    try:
                        fps = float(value)
                    except (TypeError, ValueError):
                        continue
                    if 0 < fps <= 1000:
                        values.append(fps)
        self._fps_rows = len(rows)
        return values

    def _summary(self, game: Game) -> SessionSummary:
        cpu = [sample[0] for sample in self._samples if sample[0] is not None]
        ram = [sample[1] for sample in self._samples]
        gpu = [sample[2] for sample in self._samples if sample[2] is not None]
        duration = max(0, round(time.monotonic() - self._started_monotonic)) if self._started_monotonic else 0
        average = lambda values: round(sum(values) / len(values), 1) if values else 0.0
        summary = SessionSummary(
            app_id=game.app_id,
            game_name=game.name,
            started_at=self._started_wall.isoformat(timespec="seconds"),
            duration_seconds=duration,
            samples=len(self._samples),
            cpu_average=average(cpu),
            cpu_peak=round(max(cpu), 1) if cpu else 0.0,
            ram_average_gb=average(ram),
            ram_peak_gb=round(max(ram), 2) if ram else 0.0,
            gpu_average=average(gpu),
            gpu_peak=round(max(gpu), 1) if gpu else 0.0,
            fps_average=average(self._fps),
            fps_min=round(min(self._fps), 1) if self._fps else 0.0,
            fps_max=round(max(self._fps), 1) if self._fps else 0.0,
            fps_samples=len(self._fps),
            advice=[],
        )
        summary.advice = self._advice(summary)
        return summary

    def _advice(self, summary: SessionSummary) -> list[str]:
        if not summary.samples:
            return [tr("Não houve amostras suficientes. Na próxima vez, inicie o monitor antes de abrir o jogo.")]
        advice = []
        if summary.fps_samples:
            if summary.fps_average < 30:
                advice.append(tr("O FPS médio ficou baixo. Teste uma resolução menor ou um preset de desempenho."))
            elif summary.fps_average < 45:
                advice.append(tr("O FPS ficou abaixo do ideal. Experimente reduzir os efeitos gráficos mais pesados."))
            else:
                advice.append(tr("A sessão teve boa fluidez. Compare os resultados antes de fazer novas mudanças."))
            if summary.fps_min < summary.fps_average * 0.65:
                advice.append(tr("Houve quedas de FPS. Feche outros programas e observe se acontecem durante a compilação de shaders."))
        else:
            advice.append(tr("Não foi possível medir FPS nesta sessão. Ative o MangoHud para registrar esse dado na próxima vez."))
        if summary.ram_peak_gb > 0 and summary.cpu_peak > 90:
            advice.append(tr("A CPU ficou próxima do limite. Feche processos pesados antes de jogar."))
        if summary.gpu_peak >= 95:
            advice.append(tr("A GPU ficou próxima do limite. Reduzir a qualidade gráfica pode ajudar."))
        return advice or [tr("Não encontrei sinais claros de gargalo nesta sessão.")]

    @staticmethod
    def _save(summary: SessionSummary) -> None:
        directory = monitor_root() / summary.app_id
        directory.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        path = directory / f"session-{timestamp}.json"
        path.write_text(json.dumps(summary.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def latest(app_id: str) -> SessionSummary | None:
        directory = monitor_root() / app_id
        paths = sorted(directory.glob("session-*.json"), key=lambda path: path.stat().st_mtime, reverse=True)
        for path in paths:
            try:
                return SessionSummary.from_dict(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError, TypeError):
                continue
        return None
