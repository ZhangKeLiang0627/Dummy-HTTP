#!/bin/sh
set -eu

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT/desktop/shell"

if [ ! -f binaries/dummy-panel-server-linux-x86_64 ]; then
  echo "缺少 binaries/dummy-panel-server-linux-x86_64，先跑 desktop/scripts/build-sidecar-linux.sh" >&2
  exit 1
fi

export PATH="$HOME/.cargo/bin:$PATH"
cargo build --release
mkdir -p "$ROOT/desktop/dist"
cp target/release/dummy-panel "$ROOT/desktop/dist/dummy-panel"
chmod +x "$ROOT/desktop/dist/dummy-panel"
ls -lh "$ROOT/desktop/dist/dummy-panel"
