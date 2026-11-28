from __future__ import annotations

from pathlib import Path

from .models import Game


def game_running(game: Game) -> bool:
    markers = [str(game.install_dir), f"compatdata/{game.app_id}"]
    try:
        for command_line in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                content = command_line.read_bytes().decode("utf-8", errors="ignore")
                if any(marker in content for marker in markers):
                    return True
            except OSError:
                continue
    except OSError:
        return False
    return False
