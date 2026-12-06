from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .models import Game


def game_processes(game: Game) -> set[int]:
    markers = [str(game.install_dir), f"compatdata/{game.app_id}"]
    result = set()
    try:
        for command_line in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                content = command_line.read_bytes().decode("utf-8", errors="ignore")
                if any(marker in content for marker in markers):
                    result.add(int(command_line.parent.name))
            except (OSError, ValueError):
                continue
    except OSError:
        return set()
    return result


def game_running(game: Game) -> bool:
    return bool(game_processes(game))
