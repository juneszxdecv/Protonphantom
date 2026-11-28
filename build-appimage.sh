#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "$0")" && pwd)
cd "$ROOT"
TOOLS_DIR=${APPIMAGE_TOOLS_DIR:-/tmp/proton-phantom-appimage-tools}
WORK_DIR=${APPIMAGE_WORK_DIR:-/tmp/proton-phantom-appimage-work}
DIST_DIR="$ROOT/dist"
EDITION=${1:-community}

case "$EDITION" in
  community|full|demo|development) ;;
  *) echo "Use: $0 [community]" >&2; exit 2 ;;
esac

APP_VERSION=$(python3 -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')
export APP_VERSION

mkdir -p "$TOOLS_DIR/bin" "$DIST_DIR"

download() {
  local url=$1 output=$2 expected=$3
  if [[ -f "$output" ]] && echo "$expected  $output" | sha256sum -c --status; then
    return
  fi
  rm -f "$output"
  curl -L --fail --retry 3 "$url" -o "$output"
  echo "$expected  $output" | sha256sum -c
  chmod +x "$output"
}

download \
  https://github.com/AppImageCrafters/appimage-builder/releases/download/v1.1.0/appimage-builder-1.1.0-x86_64.AppImage \
  "$TOOLS_DIR/appimage-builder.AppImage" \
  4b4f99cae9291d78ba12dbdabca7c0a67c72aa61eb2e5d424089171a9485e96f

download \
  https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-x86_64.AppImage \
  "$TOOLS_DIR/appimagetool.AppImage" \
  b90f4a8b18967545fda78a445b27680a1642f1ef9488ced28b65398f2be7add2

download \
  https://github.com/NixOS/patchelf/releases/download/0.19.3/patchelf-0.19.3-x86_64.tar.gz \
  "$TOOLS_DIR/patchelf-0.19.3-x86_64.tar.gz" \
  38861b171079e440b25ac86483284f690d0ee7921dba98b0c8fe04a9b0a11667

if [[ ! -x "$TOOLS_DIR/patchelf/bin/patchelf" ]]; then
  mkdir -p "$TOOLS_DIR/patchelf"
  tar -xzf "$TOOLS_DIR/patchelf-0.19.3-x86_64.tar.gz" -C "$TOOLS_DIR/patchelf"
fi
export PATCHELF="$TOOLS_DIR/patchelf/bin/patchelf"

ln -sf "$TOOLS_DIR/appimage-builder.AppImage" "$TOOLS_DIR/bin/appimage-builder"
ln -sf "$TOOLS_DIR/appimagetool.AppImage" "$TOOLS_DIR/bin/appimagetool"

if ! command -v apt-get >/dev/null 2>&1 || ! command -v apt-key >/dev/null 2>&1; then
  if ! command -v bsdtar >/dev/null 2>&1; then
    echo "Este host precisa de apt-get ou bsdtar para preparar o build." >&2
    exit 1
  fi
  APT_ROOT="$TOOLS_DIR/debian-apt-root"
  KEYRING_DIR="$TOOLS_DIR/keyring"
  mkdir -p "$APT_ROOT" "$TOOLS_DIR/debian-packages" "$KEYRING_DIR"
  KEY_SPECS=(
    'archive-key-12|c2a9a16fde95e037bafd0fa6b7e31f41b4ff1e85851de5558f19a2a2f0e955e2'
    'archive-key-13|6f1d277429dd7ffedcc6f8688a7ad9a458859b1139ffa026d1eeaadcbffb0da7'
    'release-12|521e9f6a9f9b92ee8d5ce74345e8cfd04028dae9db6f571259d584b293549824'
    'archive-key-12-security|74f81645b4e3156d1e9a88c8dd9259271b89c7099d64af89a2a6996b592faa1f'
    'archive-key-13-security|844c07d242db37f283afab9d5531270a0550841e90f9f1a9c3bd599722b808b7'
  )
  for spec in "${KEY_SPECS[@]}"; do
    IFS='|' read -r key_name key_hash <<< "$spec"
    key_url="https://ftp-master.debian.org/keys/$key_name.asc"
    download "$key_url" "$TOOLS_DIR/$key_name.asc" "$key_hash"
    gpg --batch --yes --dearmor -o "$KEYRING_DIR/$key_name.gpg" "$TOOLS_DIR/$key_name.asc"
  done
  PACKAGE_SPECS=(
    'https://deb.debian.org/debian/pool/main/a/apt/apt_2.6.1_amd64.deb|6ea03cbbc7a7bfcee601c9fb08d4e026fd522ede5350561f06867ad9c0a0fa6b'
    'https://deb.debian.org/debian/pool/main/a/apt/libapt-pkg6.0_2.6.1_amd64.deb|ccab743f6784b4cc7bd69e1810630edaf726cd69c1e735e39a16266d470bfdc0'
    'https://deb.debian.org/debian/pool/main/d/dpkg/dpkg_1.21.23_amd64.deb|f89e9f8d1a4a50ade44be3ed59a6ec55460fce205d2f8520c5c492137c5b609b'
    'https://deb.debian.org/debian/pool/main/d/dpkg/dpkg-dev_1.21.23_all.deb|43547075395dbe9290e6a5f34e9ba93aa5dcf7dfc5698c3d30cc3c85e5f7e3de'
    'https://deb.debian.org/debian/pool/main/d/dpkg/libdpkg-perl_1.21.23_all.deb|3f817fd9266ce2638c64b5df77da11f98f5df4f3301e1c04140be16790f72112'
    'https://deb.debian.org/debian/pool/main/libs/libselinux/libselinux1_3.4-1+b6_amd64.deb|2b07f5287b9105f40158b56e4d70cc1652dac56a408f3507b4ab3d061eed425f'
  )
  for spec in "${PACKAGE_SPECS[@]}"; do
    IFS='|' read -r url hash <<< "$spec"
    download "$url" "$TOOLS_DIR/debian-packages/${url##*/}" "$hash"
  done
  for package in "$TOOLS_DIR/debian-packages"/*.deb; do
    EXTRACT_DIR="$TOOLS_DIR/deb-extract"
    rm -rf "$EXTRACT_DIR"
    mkdir -p "$EXTRACT_DIR"
    bsdtar -xf "$package" -C "$EXTRACT_DIR"
    bsdtar -xf "$EXTRACT_DIR"/data.tar.* -C "$APT_ROOT"
  done
  for tool in apt-cache apt-config; do
    cat > "$TOOLS_DIR/bin/$tool" <<EOF
#!/bin/sh
export LD_LIBRARY_PATH="$APT_ROOT/lib/x86_64-linux-gnu:$APT_ROOT/usr/lib/x86_64-linux-gnu:$APT_ROOT/usr/lib\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}"
exec "$APT_ROOT/usr/bin/$tool" -o Dir::Bin::Methods="$APT_ROOT/usr/lib/apt/methods" -o Dir::Bin::dpkg="$TOOLS_DIR/bin/dpkg" -o Dir::Bin::apt-key="$TOOLS_DIR/bin/apt-key" -o Acquire::https::CaInfo=/etc/ssl/certs/ca-certificates.crt -o Acquire::https::CaPath=/etc/ssl/certs "\$@"
EOF
    chmod +x "$TOOLS_DIR/bin/$tool"
  done
  cat > "$TOOLS_DIR/bin/apt-get" <<EOF
#!/bin/sh
export LD_LIBRARY_PATH="$APT_ROOT/lib/x86_64-linux-gnu:$APT_ROOT/usr/lib/x86_64-linux-gnu:$APT_ROOT/usr/lib\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}"
if [[ "\${1:-}" == update && -n "\${APT_CONFIG:-}" ]]; then
  cp "$KEYRING_DIR"/*.gpg "\$(dirname "\${APT_CONFIG}")"/keys/
  for key in "\$(dirname "\${APT_CONFIG}")"/keys/*.asc; do
    [[ -e "\$key" ]] || continue
    gpg --batch --yes --dearmor -o "\${key%.asc}.gpg" "\$key"
    rm -f "\$key"
  done
fi
exec "$APT_ROOT/usr/bin/apt-get" -o Dir::Bin::Methods="$APT_ROOT/usr/lib/apt/methods" -o Dir::Bin::dpkg="$TOOLS_DIR/bin/dpkg" -o Dir::Bin::apt-key="$TOOLS_DIR/bin/apt-key" -o Acquire::https::CaInfo=/etc/ssl/certs/ca-certificates.crt -o Acquire::https::CaPath=/etc/ssl/certs "\$@"
EOF
  chmod +x "$TOOLS_DIR/bin/apt-get"
  cat > "$TOOLS_DIR/bin/apt-key" <<EOF
#!/bin/sh
export LD_LIBRARY_PATH="$APT_ROOT/lib/x86_64-linux-gnu:$APT_ROOT/usr/lib/x86_64-linux-gnu:$APT_ROOT/usr/lib\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}"
exec "$APT_ROOT/usr/bin/apt-key" "\$@"
EOF
  chmod +x "$TOOLS_DIR/bin/apt-key"
  for tool in dpkg dpkg-deb dpkg-architecture; do
    cat > "$TOOLS_DIR/bin/$tool" <<EOF
#!/bin/sh
export LD_LIBRARY_PATH="$APT_ROOT/lib/x86_64-linux-gnu:$APT_ROOT/usr/lib/x86_64-linux-gnu:$APT_ROOT/usr/lib\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}"
export DPKG_DATADIR="$APT_ROOT/usr/share/dpkg"
export PERL5LIB="$APT_ROOT/usr/share/perl5\${PERL5LIB:+:\$PERL5LIB}"
exec "$APT_ROOT/usr/bin/$tool" "\$@"
EOF
    chmod +x "$TOOLS_DIR/bin/$tool"
  done
  export DPKG_DATADIR="$APT_ROOT/usr/share/dpkg"
  export PERL5LIB="$APT_ROOT/usr/share/perl5${PERL5LIB:+:$PERL5LIB}"
fi

export PATH="$TOOLS_DIR/bin:$PATH"
rm -rf "$WORK_DIR"
mkdir -p "$WORK_DIR"
cd "$WORK_DIR"
if [[ -n "${APT_ROOT:-}" ]]; then
  if ! command -v bwrap >/dev/null 2>&1; then
    echo "bubblewrap é necessário para o build em um host sem APT." >&2
    exit 1
  fi
  SHARE_DIR="$TOOLS_DIR/usr-share"
  rm -rf "$SHARE_DIR"
  mkdir -p "$SHARE_DIR"
  for entry in /usr/share/*; do
    name=${entry##*/}
    [[ "$name" == dpkg ]] || ln -s "$entry" "$SHARE_DIR/$name"
  done
  ln -s "$APT_ROOT/usr/share/dpkg" "$SHARE_DIR/dpkg"
  export APPIMAGE_EXTRACT_AND_RUN=1
  bwrap --bind / / --dev-bind /dev /dev --bind "$SHARE_DIR" /usr/share \
    --chdir "$WORK_DIR" "$TOOLS_DIR/bin/appimage-builder" --recipe "$ROOT/packaging/appimage-builder.yml"
else
  appimage-builder --recipe "$ROOT/packaging/appimage-builder.yml"
fi
ARTIFACT="Proton-Phantom-$APP_VERSION-x86_64.AppImage"
OUTPUT_ARTIFACT="Proton-Phantom-$APP_VERSION-x86_64.AppImage"
mv "$ARTIFACT" "$DIST_DIR/$OUTPUT_ARTIFACT"
chmod +x "$DIST_DIR/$OUTPUT_ARTIFACT"
cd "$DIST_DIR"
sha256sum "$OUTPUT_ARTIFACT" > "$OUTPUT_ARTIFACT.sha256"
echo "AppImage criado: $DIST_DIR/$OUTPUT_ARTIFACT"
