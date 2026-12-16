#!/usr/bin/env bash
# Downloads the optional QuadCast 2 S LED controller into led/:
#   - qc2srgb v0.4.0 (MuffinMario/quadcast2Srgb, MIT) from its GitHub release
#   - its runtime libraries libhidapi-hidraw and libportaudio (Ubuntu packages)
# The files stay git-ignored; see THIRD_PARTY_NOTICES.md.
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
LED="$ROOT/led"
CACHE="$ROOT/.cache/led"
mkdir -p "$LED/bin" "$LED/lib" "$CACHE"

DEB_URL="https://github.com/MuffinMario/quadcast2Srgb/releases/download/v0.4.0/quadcast2srgb_0.4.0_amd64.deb"
DEB_SHA="4a60f6e26540e8f41f0e7d6bdc3e47afb49083e020df00c5bc1859cd911d6e56"

for tool in curl sha256sum dpkg-deb; do
    command -v "$tool" >/dev/null 2>&1 || { echo "fetch-led: missing '$tool'" >&2; exit 1; }
done

if [ ! -x "$LED/bin/qc2srgb" ]; then
    echo "Fetching quadcast2srgb v0.4.0..."
    curl -fL --retry 3 -o "$CACHE/qc2srgb.deb" "$DEB_URL"
    echo "$DEB_SHA  $CACHE/qc2srgb.deb" | sha256sum -c -
    rm -rf "$CACHE/qc2srgb-root"
    dpkg-deb -x "$CACHE/qc2srgb.deb" "$CACHE/qc2srgb-root"
    cp "$CACHE/qc2srgb-root/usr/bin/qc2srgb" "$LED/bin/qc2srgb"
    if [ -d "$CACHE/qc2srgb-root/usr/share/quadcast2srgb/shaders" ]; then
        rm -rf "$LED/shaders"
        cp -r "$CACHE/qc2srgb-root/usr/share/quadcast2srgb/shaders" "$LED/shaders"
    fi
    chmod +x "$LED/bin/qc2srgb"
fi

if [ ! -f "$LED/lib/libhidapi-hidraw.so.0" ] || [ ! -f "$LED/lib/libportaudio.so.2" ]; then
    if command -v apt-get >/dev/null 2>&1; then
        echo "Fetching libhidapi-hidraw0 + libportaudio2 (Ubuntu packages)..."
        rm -f "$CACHE"/libhidapi-hidraw0_*.deb "$CACHE"/libportaudio2_*.deb
        (cd "$CACHE" && apt-get download libhidapi-hidraw0 libportaudio2 >/dev/null)
        rm -rf "$CACHE/libroot"
        for deb in "$CACHE"/libhidapi-hidraw0_*.deb "$CACHE"/libportaudio2_*.deb; do
            dpkg-deb -x "$deb" "$CACHE/libroot"
        done
        cp -a "$CACHE"/libroot/usr/lib/x86_64-linux-gnu/libhidapi-hidraw.so.0* "$LED/lib/"
        cp -a "$CACHE"/libroot/usr/lib/x86_64-linux-gnu/libportaudio.so.2* "$LED/lib/"
    else
        echo "fetch-led: apt-get not found; install hidapi and portaudio runtime libraries with your package manager." >&2
    fi
fi

echo "LED controller ready:"
ls -l "$LED/bin/qc2srgb"
