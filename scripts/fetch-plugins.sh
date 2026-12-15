#!/usr/bin/env bash
# Downloads the third-party LADSPA binaries into ./lib (they are not committed
# to this repo; see THIRD_PARTY_NOTICES.md).
#   - werman/noise-suppression-for-voice v1.22 (GPL-3.0) -> librnnoise_ladspa.so
#   - Ubuntu swh-plugins 0.4.17 (GPL-2.0-or-later)      -> sc4m_1916.so, fast_lookahead_limiter_1913.so, gate_1410.so
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
LIB="$ROOT/lib"
CACHE="$ROOT/.cache/plugins"
mkdir -p "$LIB" "$CACHE"

RNNOISE_URL="https://github.com/werman/noise-suppression-for-voice/releases/download/v1.22/linux-rnnoise.zip"
RNNOISE_SHA="df97df45a4ce81709ec20db75d3f771e4fcad33c5b863d1c29a87e9a49f186aa"
SWH_VERSION="0.4.17-3build2"
SWH_SHA="2d28c7d8a0b525d1736bcff02e278781d3cee7ff02e63cbff9f11ea82bb32814"

for tool in curl unzip sha256sum; do
    command -v "$tool" >/dev/null 2>&1 || { echo "fetch-plugins: missing '$tool'" >&2; exit 1; }
done

# --- RNNoise (werman) --------------------------------------------------------
if [ ! -f "$LIB/librnnoise_ladspa.so" ]; then
    echo "Fetching noise-suppression-for-voice v1.22..."
    curl -fL --retry 3 -o "$CACHE/linux-rnnoise.zip" "$RNNOISE_URL"
    echo "$RNNOISE_SHA  $CACHE/linux-rnnoise.zip" | sha256sum -c -
    unzip -p "$CACHE/linux-rnnoise.zip" linux-rnnoise/ladspa/librnnoise_ladspa.so > "$LIB/librnnoise_ladspa.so.tmp"
    mv "$LIB/librnnoise_ladspa.so.tmp" "$LIB/librnnoise_ladspa.so"
fi

# --- SWH plugins (compressor, limiter, gate) --------------------------------
if [ ! -f "$LIB/sc4m_1916.so" ] || [ ! -f "$LIB/fast_lookahead_limiter_1913.so" ] || [ ! -f "$LIB/gate_1410.so" ]; then
    if ! command -v apt-get >/dev/null 2>&1 || ! command -v dpkg-deb >/dev/null 2>&1; then
        echo "fetch-plugins: apt-get/dpkg-deb not available." >&2
        echo "Install your distro's 'swh-plugins' package and copy sc4m_1916.so, fast_lookahead_limiter_1913.so and gate_1410.so into $LIB" >&2
        exit 1
    fi
    echo "Fetching swh-plugins (Ubuntu package, extracted to lib/)..."
    rm -f "$CACHE"/swh-plugins_*.deb
    (cd "$CACHE" && apt-get download swh-plugins >/dev/null)
    DEB="$(ls -t "$CACHE"/swh-plugins_*.deb | head -1)"
    if echo "$DEB" | grep -q "$SWH_VERSION"; then
        echo "$SWH_SHA  $DEB" | sha256sum -c -
    fi
    rm -rf "$CACHE/swh-root"
    dpkg-deb -x "$DEB" "$CACHE/swh-root"
    for file in sc4m_1916.so fast_lookahead_limiter_1913.so gate_1410.so; do
        found="$(find "$CACHE/swh-root" -name "$file" -print -quit)"
        [ -n "$found" ] || { echo "fetch-plugins: $file not found inside $DEB" >&2; exit 1; }
        cp "$found" "$LIB/$file"
    done
fi

echo "LADSPA plugins ready in $LIB:"
ls -1 "$LIB"/*.so
