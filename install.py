from __future__ import annotations

import argparse
import shutil
from pathlib import Path


APP_ID = "com.protonphantom.app"


def main() -> int:
    parser = argparse.ArgumentParser(description="Instala o Proton Phantom sem exigir root.")
    parser.add_argument("--prefix", type=Path, default=Path.home() / ".local")
    parser.add_argument("--edition", choices=["development", "demo", "full", "community"], help=argparse.SUPPRESS)
    parser.add_argument("--uninstall", action="store_true")
    args = parser.parse_args()
    prefix = args.prefix.expanduser().resolve()
    app_dir = prefix / "lib/proton-phantom"
    launcher = prefix / "bin/proton-phantom"
    desktop = prefix / f"share/applications/{APP_ID}.desktop"
    icon = prefix / f"share/icons/hicolor/scalable/apps/{APP_ID}.svg"
    metainfo = prefix / f"share/metainfo/{APP_ID}.metainfo.xml"
    if args.uninstall:
        shutil.rmtree(app_dir, ignore_errors=True)
        for path in [launcher, desktop, icon, metainfo]:
            path.unlink(missing_ok=True)
        print("Proton Phantom removido. Perfis, backups e preferências foram preservados.")
        return 0
    source = Path(__file__).resolve().parent
    app_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        source / "proton_phantom",
        app_dir / "proton_phantom",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    launcher.parent.mkdir(parents=True, exist_ok=True)
    launcher.write_text(
        "#!/bin/sh\n"
        f"export PYTHONPATH=\"{app_dir}${{PYTHONPATH:+:$PYTHONPATH}}\"\n"
        "exec python3 -m proton_phantom.app \"$@\"\n",
        encoding="utf-8",
    )
    launcher.chmod(0o755)
    desktop.parent.mkdir(parents=True, exist_ok=True)
    desktop_template = (source / "packaging" / f"{APP_ID}.desktop").read_text(encoding="utf-8")
    desktop.write_text(desktop_template.replace("Exec=proton-phantom", f'Exec="{launcher}"'), encoding="utf-8")
    icon.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source / "proton_phantom/assets/logo.svg", icon)
    metainfo.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source / "packaging" / f"{APP_ID}.metainfo.xml", metainfo)
    print(f"Proton Phantom instalado em {prefix}")
    print(f"Execute: {launcher}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
