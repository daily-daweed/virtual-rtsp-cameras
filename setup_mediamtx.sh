#!/bin/bash
# Download and extract the latest MediaMTX binary matching host architecture (amd64 or arm64/Jetson)
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT_DIR="$SCRIPT_DIR/mediamtx"
mkdir -p "$OUT_DIR"

ARCH="$(uname -m)"
case "$ARCH" in
    x86_64|amd64)
        MTX_ARCH="linux_amd64"
        ;;
    aarch64|arm64)
        MTX_ARCH="linux_arm64v8"
        ;;
    *)
        echo "Unsupported architecture: $ARCH"
        exit 1
        ;;
esac

if [ -z "$MEDIAMTX_VERSION" ]; then
    MEDIAMTX_VERSION=$(curl -fsSL https://api.github.com/repos/bluenviron/mediamtx/releases/latest \
        | python3 -c "import json,sys; print(json.load(sys.stdin)['tag_name'])")
fi

ARCHIVE="mediamtx_${MEDIAMTX_VERSION}_${MTX_ARCH}.tar.gz"
URL="https://github.com/bluenviron/mediamtx/releases/download/${MEDIAMTX_VERSION}/${ARCHIVE}"

echo "Downloading MediaMTX ${MEDIAMTX_VERSION} (${MTX_ARCH})..."
curl -fL "$URL" -o "$OUT_DIR/$ARCHIVE"
tar -xzf "$OUT_DIR/$ARCHIVE" -C "$OUT_DIR" mediamtx
chmod +x "$OUT_DIR/mediamtx"
rm -f "$OUT_DIR/$ARCHIVE"
echo "MediaMTX installed at: $OUT_DIR/mediamtx"
