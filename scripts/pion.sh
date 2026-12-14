#!/usr/bin/env sh
set -eu
PION_DIR="${PION_DIR:-$HOME/pionws/pion-14a5a63}"
export PION_QBE="$PION_DIR/out/qbe"
export PION_RT_LIB="$PION_DIR/out/libpionrt.a"
export PION_CACHE_DIR="${PION_CACHE_DIR:-$(cd "$(dirname "$0")/.." && pwd)/out/pion-cache}"
mkdir -p "$PION_CACHE_DIR"
exec "$PION_DIR/out/pionc2" "$@"
