from __future__ import annotations

import getpass
import json
import platform
import re
import zipfile
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from .i18n import tr
from .models import Diagnostic, Game, Profile, SystemInfo
from .storage import data_dir


def sanitize(text: str) -> str:
    home = str(Path.home())
    result = text.replace(home, "<pasta-pessoal>")
    try:
        result = result.replace(getpass.getuser(), "<usuário>")
    except (OSError, KeyError):
        pass
    result = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "<email>", result)
    result = re.sub(r"\b7656119\d{10}\b", "<steam-id>", result)
    result = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "<endereço-ip>", result)
    return result


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        return sanitize(value)
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(item) for item in value]
    return value


def build_report(
    game: Game,
    profile: Profile,
    diagnostics: list[Diagnostic],
    system_info: SystemInfo,
    proton_versions: list[str],
) -> dict[str, Any]:
    return _clean({
        "formato": "proton-phantom-support-v1",
        "gerado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
        "privacidade": tr("Caminhos pessoais, usuário, e-mails, IPs e Steam IDs foram removidos."),
        "jogo": {
            "app_id": game.app_id,
            "nome": game.name,
            "tamanho_bytes": game.size_on_disk,
            "pasta_instalacao": sanitize(str(game.install_dir)),
            "prefixo_existe": game.prefix_path.exists(),
        },
        "perfil": profile.to_dict(),
        "sistema": asdict(system_info),
        "proton_instalado": proton_versions,
        "diagnosticos": [asdict(item) for item in diagnostics],
        "plataforma": sanitize(platform.platform()),
    })


def export_support_package(
    destination: Path,
    game: Game,
    profile: Profile,
    diagnostics: list[Diagnostic],
    system_info: SystemInfo,
    proton_versions: list[str],
    steam_root: Path | None,
) -> None:
    report = build_report(game, profile, diagnostics, system_info, proton_versions)
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as package:
        package.writestr("relatorio.json", json.dumps(report, ensure_ascii=False, indent=2))
        package.writestr(
            "LEIA-ME.txt",
            tr(
                "Pacote gerado pelo Proton Phantom.\n"
                "Revise os arquivos antes de compartilhar. Os filtros automáticos reduzem "
                "dados pessoais, mas não substituem uma revisão humana.\n"
            ),
        )
        if not steam_root:
            return
        logs_dir = steam_root / "logs"
        for name in ["content_log.txt", "bootstrap_log.txt", "console_log.txt", "shader_log.txt"]:
            path = logs_dir / name
            if not path.is_file():
                continue
            try:
                with path.open("rb") as source:
                    source.seek(0, 2)
                    size = source.tell()
                    source.seek(max(0, size - 256 * 1024))
                    content = source.read().decode("utf-8", errors="replace")
                package.writestr(f"logs/{name}", sanitize(content))
            except OSError:
                continue
        optimizer_log = data_dir() / "optimizer.log"
        if optimizer_log.is_file():
            try:
                with optimizer_log.open("rb") as source:
                    source.seek(0, 2)
                    size = source.tell()
                    source.seek(max(0, size - 64 * 1024))
                    content = source.read().decode("utf-8", errors="replace")
                package.writestr("logs/optimizer.log", sanitize(content))
            except OSError:
                pass
