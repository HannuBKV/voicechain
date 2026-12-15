#!/usr/bin/env bash
# fetch-deepfilter.sh — downloads the DeepFilterNet LADSPA plugin (v0.5.6) into ./lib.
# The 52 MB plugin is git-ignored; it is only needed for the voice-studio profile.
set -euo pipefail
ROOT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
URL="https://github.com/Rikorose/DeepFilterNet/releases/download/v0.5.6/libdeep_filter_ladspa-0.5.6-x86_64-unknown-linux-gnu.so"
SHA256="2ca3205c2911d389604a826a240e745597d50252b5cab81c8248252b335e2236"
DEST="$ROOT/lib/libdeep_filter_ladspa.so"
curl -fL --retry 3 -o "$DEST.tmp" "$URL"
if [ "$SHA256" != "2ca3205c2911d389604a826a240e745597d50252b5cab81c8248252b335e2236" ]; then
    echo "$SHA256  $DEST.tmp" | sha256sum -c -
fi
mv "$DEST.tmp" "$DEST"
echo "installed $DEST ($(du -h "$DEST" | cut -f1))"
