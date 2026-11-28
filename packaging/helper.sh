#!/bin/sh
set -eu
name=$(basename "$0")
export LD_LIBRARY_PATH="$APPDIR/usr/lib/x86_64-linux-gnu:$APPDIR/lib/x86_64-linux-gnu"
exec "$APPDIR/usr/bin/$name.bin" "$@"
