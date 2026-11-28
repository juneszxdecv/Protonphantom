from __future__ import annotations

import shlex
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .graphics import BLOCKED_FRAME_GENERATION_GAMES, FrameGenerationService, tool_available
from .i18n import tr


@dataclass(slots=True)
class Game:
    app_id: str
    name: str
    install_dir: Path
    library_path: Path
    size_on_disk: int = 0
    last_updated: int = 0
    proton: str = "Automático"
    launch_options: str = ""
    cover_path: Path | None = None
    hero_path: Path | None = None

    @property
    def prefix_path(self) -> Path:
        return self.library_path / "steamapps" / "compatdata" / self.app_id / "pfx"

    @property
    def shader_path(self) -> Path:
        return self.library_path / "steamapps" / "shadercache" / self.app_id


@dataclass(slots=True)
class Profile:
    app_id: str
    proton: str = "Automático"
    launch_options: str = ""
    environment: str = ""
    resolution: str = "Nativa"
    dedicated_gpu: bool = False
    mangohud: bool = False
    fsr: bool = False
    gamemode: bool = False
    gamescope: bool = False
    fps_limit: int = 0
    frame_generation: bool = False
    frame_generation_multiplier: int = 2
    frame_generation_performance: bool = True
    frame_generation_acknowledged: bool = False
    updated_at: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Profile":
        allowed = cls.__dataclass_fields__.keys()
        profile = cls(**{key: value for key, value in data.items() if key in allowed})
        try:
            profile.fps_limit = max(0, min(360, int(profile.fps_limit)))
        except (TypeError, ValueError):
            profile.fps_limit = 0
        try:
            profile.frame_generation_multiplier = int(profile.frame_generation_multiplier)
        except (TypeError, ValueError):
            profile.frame_generation_multiplier = 2
        if profile.frame_generation_multiplier not in {2, 3, 4}:
            profile.frame_generation_multiplier = 2
        return profile

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def effective_launch_options(self) -> str:
        parts: list[str] = []
        if self.dedicated_gpu:
            parts.extend(["DRI_PRIME=1", "__NV_PRIME_RENDER_OFFLOAD=1", "__GLX_VENDOR_LIBRARY_NAME=nvidia"])
        use_gamescope = self.gamescope and tool_available("gamescope")
        if self.fps_limit > 0 and not use_gamescope:
            parts.extend([f"DXVK_FRAME_RATE={self.fps_limit}", f"VKD3D_FRAME_RATE={self.fps_limit}"])
        if self.fsr:
            parts.extend(["WINE_FULLSCREEN_FSR=1", "WINE_FULLSCREEN_FSR_STRENGTH=2"])
        if self.frame_generation and self.app_id not in BLOCKED_FRAME_GENERATION_GAMES:
            parts.extend(FrameGenerationService().launch_environment(
                self.frame_generation_multiplier,
                self.frame_generation_performance,
            ))
        if self.environment.strip():
            parts.append(self.environment.strip())
        if self.mangohud and tool_available("mangohud"):
            parts.append("mangohud")
        if self.gamemode and tool_available("gamemoderun"):
            parts.append("gamemoderun")
        if use_gamescope:
            gamescope = ["gamescope"]
            if self.resolution != "Nativa":
                try:
                    width, height = [value.strip() for value in self.resolution.split("×", 1)]
                    int(width)
                    int(height)
                    gamescope.extend(["-w", width, "-h", height, "-W", width, "-H", height, "-f"])
                except ValueError:
                    pass
            if self.fps_limit > 0:
                gamescope.extend(["-r", str(self.fps_limit)])
            gamescope.append("--")
            parts.append(shlex.join(gamescope))
        command = " ".join(parts)
        options = self.launch_options.strip()
        if command and "%command%" not in options:
            options = f"{options} %command%".strip()
        return f"{command} {options}".strip()


@dataclass(slots=True)
class Diagnostic:
    key: str
    title: str
    status: str
    summary: str
    detail: str
    action: str = ""

    def __post_init__(self) -> None:
        self.title = tr(self.title)
        self.summary = tr(self.summary)
        self.detail = tr(self.detail)
        self.action = tr(self.action)


@dataclass(slots=True)
class BackupRecord:
    backup_id: str
    app_id: str
    game_name: str
    created_at: str
    path: str
    size_bytes: int
    includes_prefix: bool
    includes_shaders: bool
    includes_external: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BackupRecord":
        allowed = cls.__dataclass_fields__.keys()
        return cls(**{key: value for key, value in data.items() if key in allowed})

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class SystemInfo:
    distribution: str = "Linux"
    kernel: str = ""
    desktop: str = ""
    cpu: str = ""
    gpu: str = "Não identificada"
    memory_gb: float = 0
    vulkan: bool = False
    driver: str = "Não identificado"
    extra: dict[str, Any] = field(default_factory=dict)
