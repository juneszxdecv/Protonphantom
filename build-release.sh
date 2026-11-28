#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "$0")" && pwd)
cd "$ROOT"
VERSION=$(python3 -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')
OUTPUT="$ROOT/dist/github-release-v$VERSION"

"$ROOT/build-appimage.sh" community

mkdir -p "$OUTPUT"
cp "$ROOT/dist/Proton-Phantom-$VERSION-x86_64.AppImage" "$OUTPUT/"
cp "$ROOT/dist/Proton-Phantom-$VERSION-x86_64.AppImage.sha256" "$OUTPUT/"
cp "$ROOT/packaging/release-notes.md" "$OUTPUT/LEIA-ME.md"
cp "$ROOT/packaging/THIRD_PARTY_NOTICES.md" "$OUTPUT/THIRD_PARTY_NOTICES.md"
cp "$ROOT/LICENSE" "$OUTPUT/"
cp "$ROOT/README.md" "$OUTPUT/"
python3 - "$ROOT" "$OUTPUT" "$VERSION" <<'PY'
from pathlib import Path
import sys
import zipfile

root, output, version = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
paths = [root / name for name in [
    "LICENSE", "README.md", "pyproject.toml", "install.py", "proton-phantom",
    "build-appimage.sh", "build-release.sh",
]]
for directory in ["proton_phantom", "packaging", "docs"]:
    paths.extend(
        path for path in (root / directory).rglob("*")
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
    )
source = output / f"Proton-Phantom-{version}-source.zip"
with zipfile.ZipFile(source, "w", compression=zipfile.ZIP_DEFLATED) as archive:
    for path in sorted(paths):
        archive.write(path, Path(f"Proton-Phantom-{version}") / path.relative_to(root))
PY
cd "$OUTPUT"
sha256sum "Proton-Phantom-$VERSION-source.zip" > "Proton-Phantom-$VERSION-source.zip.sha256"
ls -lh "$OUTPUT"
