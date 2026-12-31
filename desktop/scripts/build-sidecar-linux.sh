#!/bin/sh
set -eu

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
PYTHON=${PYTHON:-python3}
OUT="$ROOT/desktop/shell/binaries"
WORK="$ROOT/desktop/build-work"
DIST="$WORK/pyinstaller-dist"

mkdir -p "$OUT" "$WORK" "$DIST"

LIBUSB=$(ldconfig -p 2>/dev/null | awk '/libusb-1\.0\.so\.0 /{print $NF; exit}') || LIBUSB=""

set -- \
  --noconfirm --clean --onefile \
  --name dummy-panel-server \
  --distpath "$DIST" \
  --workpath "$WORK/pyinstaller" \
  --specpath "$WORK" \
  --paths "$ROOT/3rdParty" \
  --add-data "$ROOT/3rdParty:3rdParty" \
  --add-data "$ROOT/index.html:." \
  --add-data "$ROOT/three.min.js:." \
  --add-data "$ROOT/panel_model.bin:." \
  --add-data "$ROOT/urdf:urdf" \
  --hidden-import fibre \
  --hidden-import fibre.usbbulk_transport \
  --hidden-import fibre.discovery \
  --hidden-import fibre.protocol \
  --hidden-import fibre.remote_object \
  --hidden-import fibre.serial_transport \
  --hidden-import fibre.tcp_transport \
  --hidden-import fibre.udp_transport \
  --hidden-import fibre.utils \
  --hidden-import usb.backend.libusb1

if [ -n "$LIBUSB" ]; then
  set -- "$@" --add-binary "$LIBUSB:."
fi

"$PYTHON" -m PyInstaller "$@" "$ROOT/server.py"
cp "$DIST/dummy-panel-server" "$OUT/dummy-panel-server-linux-x86_64"
ls -lh "$OUT/dummy-panel-server-linux-x86_64"
