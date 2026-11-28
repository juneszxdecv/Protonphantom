import os
import subprocess
from pathlib import Path

root = Path(os.environ["APPDIR"])
cache = root / "usr/lib/x86_64-linux-gnu/gdk-pixbuf-2.0/2.10.0/loaders.cache"
binary = root / "usr/lib/x86_64-linux-gnu/gdk-pixbuf-2.0/gdk-pixbuf-query-loaders"
result = subprocess.run([binary], cwd=root, env=os.environ, capture_output=True, text=True, check=True)
if "libpixbufloader-svg.so" not in result.stdout:
    raise RuntimeError("O módulo SVG não foi encontrado no AppDir.")
cache.write_text(result.stdout, encoding="utf-8")
print(f"Cache GdkPixbuf gerado em {cache}")
