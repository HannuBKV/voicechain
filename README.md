# voicechain

A system-wide microphone processing chain for Linux (PipeWire) that replaces what
HyperX NGENUITY does on Windows for the QuadCast 2 / 2 S / DuoCast: noise
cancellation (DeepFilterNet3 or RNNoise), a voice EQ, compression and a safety
limiter, exposed as a virtual microphone called **VoiceChain Mic** with
switchable voice profiles — plus a local control panel (web GUI) to tune it.

It is fully rootless: everything lives in this folder, `~/.local/bin`, and
`~/.config/pipewire/filter-chain.conf.d/90-voicechain.conf`. No apt packages, no
systemd system units, no udev rules.

```
physical mic ──► DeepFilterNet3 / RNNoise ──► param EQ (high-pass + voice curve) ──► SC4 compressor ──► look-ahead limiter ──► VoiceChain Mic
                                                                                                                     (Audio/Source)
```

## Install

Tested on Ubuntu 26.04 with PipeWire 1.6.2; needs `python3` ≥ 3.11, `curl`,
`unzip`, and (for the SWH plugin package) `apt-get`/`dpkg-deb`. Clone anywhere and
run the installer as your user (no root):

```bash
git clone https://github.com/HannuBKV/voicechain.git ~/Documents/voicechain
cd ~/Documents/voicechain
./install.sh
```

`install.sh` downloads the third-party LADSPA plugins into `lib/` (they are not
committed — see `THIRD_PARTY_NOTICES.md`), symlinks `voicechain` into
`~/.local/bin`, installs and starts the `voicechain-ui.service` user unit and the
**VoiceChain Control** desktop launcher. Then open **http://127.0.0.1:17820** and
pick a profile; `voicechain use voice-studio` does the same from a terminal.

## What is in the box

| piece | source |
| --- | --- |
| `lib/libdeep_filter_ladspa.so` | [Rikorose/DeepFilterNet](https://github.com/Rikorose/DeepFilterNet) v0.5.6 LADSPA plugin, fetched to `lib/` by `scripts/fetch-deepfilter.sh` (not committed) |
| `lib/librnnoise_ladspa.so` | [werman/noise-suppression-for-voice](https://github.com/werman/noise-suppression-for-voice) v1.22 (RNNoise), fetched by `scripts/fetch-plugins.sh` (not committed) |
| `lib/sc4m_1916.so`, `lib/fast_lookahead_limiter_1913.so`, `lib/gate_1410.so` | Ubuntu 26.04 `swh-plugins` 0.4.17 (LADSPA compressor / limiter / gate), extracted by `scripts/fetch-plugins.sh` (not committed) |
| EQ | PipeWire's built-in `param_eq` (no extra plugin) |
| `voicechain` | CLI that renders a profile and restarts `filter-chain.service` |
| `voicechain_lib.py` | profile model + JSON → PipeWire config renderer |
| `voicechain_ui.py`, `ui/` | local control panel server + single-page web UI |
| `profiles/*.json` | profiles as JSON parameters (presets are read-only from the GUI; custom ones are saved here) |
| `install.sh`, `scripts/` | rootless installer + plugin fetchers |
| `systemd/voicechain-ui.service.in`, `desktop/voicechain.desktop` | user unit template (port 17820) + "VoiceChain Control" launcher |
| `LICENSE`, `THIRD_PARTY_NOTICES.md` | MIT license + third-party plugin licenses |

Requires PipeWire with the user `filter-chain.service` (tested on PipeWire 1.6.2,
Ubuntu 26.04, where the service is enabled by default and already running).

## Usage

```bash
voicechain list                 # show profiles
voicechain devices              # show physical microphones
voicechain use voice-studio     # activate a profile (auto-picks default mic)
voicechain use voice-clean --mic "QuadCast"   # or bind explicitly (name/id/substring)
voicechain status               # active profile, mic, virtual source
voicechain default on           # make VoiceChain Mic the GNOME/PipeWire default input
voicechain default off          # restore the previous default input
voicechain off                  # disable the virtual microphone
voicechain                      # same as status
```

Pick **VoiceChain Mic** in apps that have their own microphone setting (Discord,
OBS, Zoom, browser tabs) or use `voicechain default on` to make it the system
default so every app gets it.

### GUI control panel

Open **http://127.0.0.1:17820** (or launch **VoiceChain Control** from GNOME
Activities). It is served by the user unit `voicechain-ui.service` (enabled at
login), and has:

- **Profiles**: one click activates a preset. Editing any control marks the
  profile as modified; **Apply** saves the edits as a custom profile (default
  name `voice-custom`, editable) and applies it immediately. Custom profiles can
  be deleted; presets are read-only from the UI.
- **Noise cancellation**: switch engines (DeepFilterNet3 / RNNoise / Off) and
  tune the engine's controls (attenuation limit + min threshold for
  DeepFilterNet; VAD threshold, grace and retroactive grace for RNNoise).
- **EQ**: enable/disable, high-pass frequency, and any number of bands (type,
  frequency, gain, Q; add/remove).
- **Compressor** and **Limiter**: enable/disable and all parameters.
- **Microphone**: pick the physical input source; toggle **Use VoiceChain as
  system default input**.
- **Meters**: live input (physical mic) and output (VoiceChain Mic) dBFS bars.
  The meter uses short-lived `pw-record --raw` streams that start when the page
  is open and stop 5 s after it closes.

The UI was exercised end-to-end in a browser (profile switch, slider edit, Apply
as custom profile, delete, default toggle, meters) and checked at 1240 px and
800 px viewport widths with no overflow.

Optional friendly URL `http://voicechain` (needs root, mirrors the vox/tune setup):

```bash
sudo install -m 644 ~/Documents/voicechain/deploy/nginx-voicechain.conf /etc/nginx/sites-available/voicechain
sudo ln -sfn /etc/nginx/sites-available/voicechain /etc/nginx/sites-enabled/voicechain
echo '127.0.0.1 voicechain voicechain.local' | sudo tee -a /etc/hosts
sudo nginx -t && sudo systemctl reload nginx
```

### Profiles

| profile | what it does |
| --- | --- |
| `voice-studio` **(default, strongest NC)** | DeepFilterNet3 (`deep_filter_mono`, attenuation limit 100 dB) + the voice EQ below (80 Hz HP; −2 dB @ 250 Hz, +2.5 dB @ 3.5 kHz, +1.5 dB shelf @ 9 kHz) + 3:1 compressor (8 ms/140 ms) + −1 dB limiter. Better at keyboard/room chatter and less gating artefacts than RNNoise; ~20–40 ms extra latency. |
| `voice-clean` | RNNoise; 80 Hz high-pass; −2 dB @ 250 Hz, +2.5 dB @ 3.5 kHz, +1.5 dB shelf @ 9 kHz; 3:1 compressor (8 ms attack, 140 ms release); −1 dB limiter. Lighter/faster; silences noise-only stretches to digital zero. |
| `voice-broadcast` | RNNoise; 75 Hz high-pass; +1.5 dB @ 180 Hz, −2.5 dB @ 330 Hz, +3 dB @ 3 kHz, −2 dB @ 6.5 kHz, +2 dB shelf @ 10 kHz; 4:1 compressor (5 ms attack, 120 ms release); −1 dB limiter. Warmer, more forward podcast tone. |
| `voice-bypass` | Passthrough only — A/B reference to hear what the processing is doing. |

Profiles are JSON parameter files in `profiles/<name>.json`; `voicechain_lib.py`
renders them into the PipeWire graph on every `voicechain use`. Add a profile by
copying an existing JSON file or saving one from the GUI.

### After plugging in the QuadCast

```bash
voicechain devices                 # find the new source, confirm it is the default (*)
voicechain use voice-studio        # binds to the current default source
voicechain default on              # optional: system-wide default
```

If the mic is not the default yet, set it in GNOME Settings → Sound → Input, or
pass `--mic "QuadCast"`. Set the mic's own gain so normal speech peaks around
−6 to −12 dBFS; the compressor/limiter in the chain keep the output around
−28 dBFS RMS without clipping.

## Verification (measured, not assumed)

Fed a digitally generated test signal (Kokoro TTS speech + pink noise at −48 dBFS
noise floor) through the chain via a null sink and recorded `VoiceChain Mic`:

| profile | noise-only segments | speech RMS | peak | clipped samples |
| --- | --- | --- | --- | --- |
| input reference | −48.4 dBFS | −28.1 dBFS | −6.4 dBFS | 0 |
| `voice-studio` | −73.8 dBFS | −29.0 dBFS | −8.3 dBFS | 0 |
| `voice-clean` | −240 dBFS (digital silence) | −29.0 dBFS | −7.8 dBFS | 0 |
| `voice-broadcast` | −240 dBFS | −28.3 dBFS | −7.8 dBFS | 0 |
| `voice-bypass` | passes input through at −6 dB | −34.1 dBFS | −12.5 dBFS | 0 |

(The bypass −6 dB is the stereo→mono downmix of the test sink; the makeup gain in
the processed profiles compensates it.) RNNoise gates non-speech to digital zero;
DeepFilterNet leaves an inaudible −74 dBFS residue 45 dB below the speech. Profile
switching, `default on/off`, and `off` were exercised via the CLI.

**EQ stage transfer function:** white noise through the `param_eq` stage, measured
against the designed biquad curve (HPF 80 Hz + −2 dB @ 250 Hz + +2.5 dB @ 3.5 kHz
+ 1.5 dB shelf @ 9 kHz): measured response matches the design within **0.13 dB**
from 60 Hz to 16 kHz (RMS deviation 0.00 dB).

**GUI/API:** `/api/state`, `/api/use`, `/api/apply`, `/api/delete`,
`/api/default` and `/api/meter` were called directly and through the page;
`voicechain-ui.service` is enabled and running; `ui/app.js` passes `node --check`.

## Notes / limitations

- **Latency** is roughly a few tens of milliseconds (RNNoise frame buffering,
  DeepFilterNet STFT, limiter look-ahead, PipeWire graph). Perfect for calls and
  streams; if you monitor your own voice, use the microphone's hardware
  zero-latency headphone output rather than a software monitor through the chain.
- This chain is host-side processing, exactly like NGENUITY's EQ/AI-NR/limiter on
  Windows. The microphone itself is a plain USB audio device on Linux.
- `voicechain use` binds the chain to a physical source node. If you unplug /
  replug the mic and it comes back with the same node name, it reconnects
  automatically; if its name changes, run `voicechain use <profile>` again.
- If `VoiceChain Mic` is the system default and you run `voicechain use`, the CLI
  falls back to the last saved physical mic instead of the virtual source (no
  feedback loop). Otherwise it follows the current system default input.
- `voice-studio` uses DeepFilterNet3's LADSPA plugin (bundled, 52 MB). It needs
  48 kHz; the renderer pins `audio.rate = 48000` and PipeWire resamples the mic if
  it is set to 96/192 kHz. It is the best noise suppression in the chain at the
  cost of ~20–40 ms extra latency — still fine for calls/streams, and the mic's
  hardware zero-latency monitoring is unaffected.
- The UI server listens on 127.0.0.1:17820 only. It trusts the local user (no auth)
  and shells out to the `voicechain` CLI to apply profiles.

## Files

```
voicechain/
├── install.sh              # rootless installer (plugins, CLI link, UI unit, launcher)
├── voicechain              # CLI (symlinked to ~/.local/bin/voicechain)
├── voicechain_lib.py       # JSON schema, profile store, config renderer
├── voicechain_ui.py        # control-panel server (stdlib http.server, :17820)
├── ui/                     # index.html, style.css, app.js, favicon.svg, favicon-32/180/512.png, favicon.ico
├── systemd/voicechain-ui.service.in
├── desktop/voicechain.desktop
├── deploy/nginx-voicechain.conf   # optional http://voicechain vhost
├── lib/                    # third-party LADSPA plugins, fetched by the installer (not committed)
├── scripts/fetch-plugins.sh      # werman RNNoise v1.22 + SWH compressor/limiter/gate (sha256 pinned)
├── scripts/fetch-deepfilter.sh   # DeepFilterNet LADSPA v0.5.6 (sha256 pinned)
├── scripts/build_favicon.py      # rasterises favicon.svg -> PNGs + 4-size ICO (Pillow)
├── profiles/               # *.json: voice-studio, voice-clean, voice-broadcast, voice-bypass (+ custom)
├── docs/voicechain-ui.png  # control panel screenshot
├── LICENSE                 # MIT
├── THIRD_PARTY_NOTICES.md  # licenses of the fetched DSP plugins
├── .state.json             # last profile/mic/default (git-ignored)
└── README.md
```

Active config: `~/.config/pipewire/filter-chain.conf.d/90-voicechain.conf`
(rendered from the chosen profile, regenerated on every apply).
Logs: `journalctl --user -u filter-chain.service -f` and
`journalctl --user -u voicechain-ui.service -f`.

## License

MIT — see [LICENSE](LICENSE). The DSP plugins fetched into `lib/` are third-party
components under their own licenses (GPL-3.0-or-later for the RNNoise LADSPA
plugin, GPL-2.0-or-later for the SWH compressor/limiter/gate, MIT OR Apache-2.0
for DeepFilterNet); they are not stored in this repository. See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Uninstall

```bash
systemctl --user disable --now voicechain-ui.service 2>/dev/null || true
rm -f ~/.config/systemd/user/voicechain-ui.service ~/.local/share/applications/voicechain.desktop
systemctl --user daemon-reload
voicechain default off 2>/dev/null || true
voicechain off
rm -f ~/.local/bin/voicechain
rm -rf ~/Documents/voicechain
```
