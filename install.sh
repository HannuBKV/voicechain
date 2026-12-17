#!/usr/bin/env bash
# VoiceChain installer (rootless): fetches the third-party DSP and LED binaries,
# links the CLIs, installs the control-panel and LED user services + the desktop
# launcher, and starts the UI on http://127.0.0.1:17820.
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"

for tool in curl unzip python3 systemctl; do
    command -v "$tool" >/dev/null 2>&1 || { echo "voicechain: missing required tool '$tool'" >&2; exit 1; }
done

chmod +x "$ROOT/voicechain" "$ROOT/led/qc2srgb" "$ROOT/scripts/"*.sh 2>/dev/null || true

# --- audio chain plugins (third-party, fetched into lib/) --------------------
if [ ! -f "$ROOT/lib/librnnoise_ladspa.so" ] || [ ! -f "$ROOT/lib/sc4m_1916.so" ] || [ ! -f "$ROOT/lib/fast_lookahead_limiter_1913.so" ]; then
    "$ROOT/scripts/fetch-plugins.sh"
fi
if [ ! -f "$ROOT/lib/libdeep_filter_ladspa.so" ]; then
    "$ROOT/scripts/fetch-deepfilter.sh"
fi

# --- LED controller (optional, fetched into led/) ----------------------------
if [ ! -x "$ROOT/led/bin/qc2srgb" ]; then
    if ! "$ROOT/scripts/fetch-led.sh"; then
        echo "warning: could not fetch the QuadCast 2 S LED controller (quadcast2srgb); continuing audio-only" >&2
    fi
fi

install -d "$HOME/.local/bin" "$HOME/.config/systemd/user" "$HOME/.local/share/applications"
ln -sfn "$ROOT/voicechain" "$HOME/.local/bin/voicechain"

sed "s|@ROOT@|$ROOT|g" "$ROOT/systemd/voicechain-ui.service.in" > "$HOME/.config/systemd/user/voicechain-ui.service"
install -m 644 "$ROOT/desktop/voicechain.desktop" "$HOME/.local/share/applications/voicechain.desktop"

LED_OK=0
if [ -x "$ROOT/led/bin/qc2srgb" ] && [ -x "$ROOT/led/qc2srgb" ]; then
    LED_OK=1
    ln -sfn "$ROOT/led/qc2srgb" "$HOME/.local/bin/qc2srgb"
    install -m 644 "$ROOT/systemd/voicechain-led.service" "$HOME/.config/systemd/user/voicechain-led.service"
    install -d "$HOME/.config/voicechain"
    # Default lighting is Original (the mic's own built-in effects): no
    # led-active.toml is seeded, and the LED daemon stays disabled until a
    # software preset is chosen (which writes led-active.toml).
    # Retire the standalone quadcast2srgb.service if present: two pollers would
    # fight over the controller when the microphone is plugged in.
    if [ -f "$HOME/.config/systemd/user/quadcast2srgb.service" ]; then
        systemctl --user disable --now quadcast2srgb.service >/dev/null 2>&1 || true
    fi
fi

systemctl --user daemon-reload
systemctl --user enable --now voicechain-ui.service
if [ "$LED_OK" = 1 ]; then
    if [ -f "$HOME/.config/voicechain/led-active.toml" ]; then
        systemctl --user enable voicechain-led.service >/dev/null 2>&1 || true
        systemctl --user restart voicechain-led.service || true
    else
        systemctl --user disable --now voicechain-led.service >/dev/null 2>&1 || true
    fi
fi

if ! systemctl --user is-active --quiet filter-chain.service; then
    echo "warning: the user filter-chain.service is not active. Start it with:" >&2
    echo "  systemctl --user enable --now filter-chain.service" >&2
fi

if [ "$LED_OK" = 1 ] && [ ! -f /etc/udev/rules.d/70-voicechain.rules ] && [ ! -f /usr/lib/udev/rules.d/70-voicechain.rules ]; then
    echo
    echo "One root step lets your user open the QuadCast 2 S HID interfaces (03f0:02b5 + 03f0:0d84):"
    echo "  sudo install -m 644 \"$ROOT/udev/70-voicechain.rules\" /etc/udev/rules.d/"
    echo "  sudo rm -f /etc/udev/rules.d/99-quadcast2srgb.rules"
    echo "  sudo udevadm control --reload-rules && sudo udevadm trigger --subsystem-match=hidraw"
fi

echo
echo "VoiceChain installed:"
echo "  CLI      voicechain list | voicechain use voice-studio | voicechain led use original"
echo "  Control  http://127.0.0.1:17820  (or 'VoiceChain Control' in your app menu)"
echo "  Lighting defaults to Original (the mic's own effects); pick a preset in the panel to override."
echo "  Profiles are stored in $ROOT/profiles/*.json; logs: journalctl --user -u voicechain-ui.service -f"
