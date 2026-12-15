#!/usr/bin/env bash
# VoiceChain installer (rootless): fetches the third-party DSP plugins into
# lib/, links the CLI, installs the control-panel user service and desktop
# launcher, and starts the UI on http://127.0.0.1:17820.
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"

for tool in curl unzip python3 systemctl; do
    command -v "$tool" >/dev/null 2>&1 || { echo "voicechain: missing required tool '$tool'" >&2; exit 1; }
done

chmod +x "$ROOT/voicechain" "$ROOT/scripts/"*.sh

if [ ! -f "$ROOT/lib/librnnoise_ladspa.so" ] || [ ! -f "$ROOT/lib/sc4m_1916.so" ] || [ ! -f "$ROOT/lib/fast_lookahead_limiter_1913.so" ]; then
    "$ROOT/scripts/fetch-plugins.sh"
fi
if [ ! -f "$ROOT/lib/libdeep_filter_ladspa.so" ]; then
    "$ROOT/scripts/fetch-deepfilter.sh"
fi

install -d "$HOME/.local/bin" "$HOME/.config/systemd/user" "$HOME/.local/share/applications"
ln -sfn "$ROOT/voicechain" "$HOME/.local/bin/voicechain"

sed "s|@ROOT@|$ROOT|g" "$ROOT/systemd/voicechain-ui.service.in" > "$HOME/.config/systemd/user/voicechain-ui.service"
install -m 644 "$ROOT/desktop/voicechain.desktop" "$HOME/.local/share/applications/voicechain.desktop"

systemctl --user daemon-reload
systemctl --user enable --now voicechain-ui.service

if ! systemctl --user is-active --quiet filter-chain.service; then
    echo "warning: the user filter-chain.service is not active. Start it with:" >&2
    echo "  systemctl --user enable --now filter-chain.service" >&2
fi

echo
echo "VoiceChain installed:"
echo "  CLI      voicechain list | voicechain use voice-studio"
echo "  Control  http://127.0.0.1:17820  (or 'VoiceChain Control' in your app menu)"
echo "  Profiles are stored in $ROOT/profiles/*.json; logs: journalctl --user -u voicechain-ui.service -f"
