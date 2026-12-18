# voicechain

A system-wide microphone processing chain for Linux (PipeWire) that replaces what
HyperX NGENUITY does on Windows for the QuadCast 2 / 2 S / DuoCast: noise
cancellation (DeepFilterNet3 or RNNoise), a voice EQ, compression and a safety
limiter, exposed as a virtual microphone called **VoiceChain Mic** with
switchable voice profiles — plus a local control panel (web GUI) to tune it,
LED lighting presets for the QuadCast 2 S (default: **Original**, the
microphone's own built-in lighting), and a live readout of the microphone's
hardware state (polar pattern, mic gain, headphone volume, monitor mix, mute)
with desktop notifications whenever the front knob or mute sensor changes
something.

It is fully rootless: everything lives in this folder, `~/.local/bin`, and
`~/.config/`. No apt packages and no systemd system units; the optional QuadCast
2 S lighting needs one udev rule (the installer prints the single root command).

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

`install.sh` downloads the third-party LADSPA plugins into `lib/` and the
optional QuadCast 2 S LED controller (`quadcast2srgb`) into `led/` (neither is
committed — see `THIRD_PARTY_NOTICES.md`), symlinks `voicechain` (and `qc2srgb`)
into `~/.local/bin`, installs and starts the `voicechain-ui.service` user unit,
installs `voicechain-led.service` (left disabled: lighting defaults to
**Original**, the mic's own built-in effects), and installs the **VoiceChain
Control** desktop launcher. If the udev rule is missing it prints the one
`sudo` command to install it. Then open **http://127.0.0.1:17820** and pick a
profile; `voicechain use voice-studio` and `voicechain led use aurora` do the
same from a terminal (`voicechain led use original` returns to the built-in
lighting).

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
| `voicechain_led.py`, `led/` | QuadCast 2 S LED preset manager + the `led/qc2srgb` wrapper; presets in `led/presets/*.toml` |
| `voicechain_mic.py` | QuadCast 2 S HID client + `MicMonitor` thread (state polling, knob events, notifications) inside the UI server |
| `profiles/*.json` | profiles as JSON parameters (presets are read-only from the GUI; custom ones are saved here) |
| `install.sh`, `scripts/` | rootless installer + plugin/LED fetchers |
| `systemd/voicechain-ui.service.in`, `systemd/voicechain-led.service` | user units (control panel on port 17820, LED driver) |
| `udev/70-voicechain.rules`, `desktop/voicechain.desktop` | user access to the QuadCast 2 S HID interfaces (03f0:02b5 + 03f0:0d84) + "VoiceChain Control" launcher |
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
voicechain led list             # QuadCast 2 S lighting presets (original first, the default)
voicechain led use aurora       # switch LED preset (original, synthwave, pulse, aurora, ember, ice, indigo, off)
voicechain led use original     # release the LEDs back to the mic's built-in lighting (stops the LED service)
voicechain led status           # LED preset / service / controller / udev state
voicechain mic status           # QuadCast 2 S: polar pattern, gain, headphone volume, monitor mix, mute
voicechain mic pattern cardioid # set the hardware polar pattern (cardioid|omnidirectional|stereo|bidirectional)
voicechain mic gain 70          # set the hardware mic gain (0-100); the front knob works too
voicechain mic mute on          # mute / unmute at the hardware level (same as tapping the mic top)
voicechain mic sleep on         # soft sleep: mute + dark ring; 'sleep off' wakes and restores lighting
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
- **Input source**: pick the physical input source; toggle **Use VoiceChain as
  system default input**.
- **Meters**: live input (physical mic) and output (VoiceChain Mic) dBFS bars.
  The meter uses short-lived `pw-record --raw` streams that start when the page
  is open and stop 5 s after it closes.
- **Microphone** (QuadCast 2 S): four polar-pattern buttons — clicking one sends
  the hardware command and the active one highlights — a **Mic gain slider**
  (0–100 %, same HID gain the front knob's gain mode adjusts), live readouts for
  headphone volume, monitor mix and the high-pass filter, and the control the
  front knob adjusted last, plus **Mute** and **Sleep** buttons. GNOME
  notifications announce polar pattern, mute, gain, headphone-volume,
  monitor-mix and high-pass changes, so knob use is visible even while a
  VoiceChain lighting preset drives the LED ring. The status pill shows
  `Connected` / `Muted` / `Sleeping` / `Not connected`.
- **Lighting** (QuadCast 2 S): eight tiles — **Original** first and active by
  default, then the software presets (`synthwave`, `pulse`, `aurora`, `ember`,
  `ice`, `indigo`, `off`) with colour-swatch tiles. **Original** stops and
  disables `voicechain-led.service` and removes `led-active.toml`, releasing the
  controller so the microphone's firmware runs its own lighting, VU meter,
  mute-dark ring and 3 s polar-pattern display. Clicking a software preset
  writes `~/.config/voicechain/led-active.toml`, enables and restarts the
  service. The status pill shows `Original` / `Connected` / `Waiting for mic` /
  `Not installed`.

The UI was exercised end-to-end in a browser (profile switch, slider edit, Apply
as custom profile, delete, default toggle, meters, lighting preset switch,
polar-pattern switch) and checked at 1240 px and 800 px viewport widths with no
overflow. The Lighting card now starts with **Original** active; clicking
Synthwave switches the service on and clicking Original switches it off again.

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

Optional metadata beyond the DSP parameters:

- `label` — display name shown in the panel and `voicechain list`; the file
  stem remains the id used on the command line (e.g. `hannus-voice` shows as
  **Hannu's Voice**).
- `hardware` — `{"gain": 70, "pattern": "cardioid"}`; when the profile is
  activated with `voicechain use`, those QuadCast 2 S settings are applied
  over HID (best-effort; ignored if the mic is absent).

Both are kept when a profile is re-saved from the UI. Switching to a profile
whose rendered graph is identical to the running one does not restart
`filter-chain.service`, so PipeWire clients (OBS) keep their capture stream.

### Lighting presets (QuadCast 2 S)

LED control uses [quadcast2srgb](https://github.com/MuffinMario/quadcast2Srgb)
(MIT, fetched by the installer) and talks to the microphone's separate LED
controller (`03f0:02b5`, distinct from the `03f0:0d84` audio device). Presets
live in `led/presets/*.toml`, and **Original** is the default: the LED service
is installed but disabled and `led-active.toml` is absent, so the firmware
controls the ring on its own (default effects, VU meter, dark ring on mute,
polar-pattern display for 3 s, and the mode-indicator icons). Because
`quadcast2srgb` resends frames continuously and nothing is stored in firmware,
stopping the service makes the mic fall back to this built-in behaviour.

| preset | look |
| --- | --- |
| **`original` (default)** | Microphone's built-in lighting, VU meter and mute/pattern display — software LED service off |
| `synthwave` | Colorful neon drift: violet → magenta → hot pink → electric blue (~17 s loop, full brightness) |
| `pulse` | Vivid magenta-violet hue breathing fully bright ↔ dim (~5 s cycle) |
| `aurora` | Teal → cyan → violet → green drift (~17 s loop, full brightness) |
| `ember` | Orange → amber → gold → crimson drift (~17 s loop, full brightness) |
| `ice` | Cyan → ice blue → electric blue drift (~17 s loop, full brightness) |
| `indigo` | Indigo → electric blue → violet drift (~15 s loop, full brightness) |
| `off` | All LEDs dark |

`voicechain-led.service` runs `qc2srgb --config ~/.config/voicechain/led-active.toml`
and polls for the controller every 2 s, so the queued preset applies as soon as
the microphone is plugged in. Choosing a software preset copies it to
`led-active.toml`, enables the service and restarts it. Choosing **Original**
deletes `led-active.toml` and runs `systemctl --user disable --now
voicechain-led.service`, so it stays off across reboots until a software preset
is picked again (CLI, panel, or `voicechain led use <preset>`).

The one root step for HID access (lets your user open both QuadCast 2 S hidraw
devices via `uaccess` + `plugdev`; skip if the rule is already installed). The
rule is numbered `70-*` on purpose: systemd runs the `uaccess` builtin in
`73-seat-late.rules`, so a `99-*` rule is too late and never gets an ACL:

```bash
sudo install -m 644 ~/Documents/voicechain/udev/70-voicechain.rules /etc/udev/rules.d/
sudo rm -f /etc/udev/rules.d/99-quadcast2srgb.rules
sudo udevadm control --reload-rules && sudo udevadm trigger --subsystem-match=hidraw
```

### Microphone state, polar pattern & knob feedback (QuadCast 2 S)

The QuadCast 2 S has **two** on-device "mode" concepts, and with a lighting
preset driving the LED ring neither is obvious:

- **Front knob**: a **press** cycles the knob's adjustment mode
  (mic gain → headphone volume → monitor mix; the two tiny icons above the knob
  show mic-only / headset-only / both), a **turn** changes the level.
  Headphone volume and monitor mix do nothing unless headphones are plugged
  into the mic's 3.5 mm jack — without them only mic gain is active.
- **Polar pattern**: **hold** the knob ~2 s to cycle cardioid → omnidirectional
  → stereo → bidirectional. The ring normally shows the pattern for 3 s, then
  returns to the lighting effect — which a 30 Hz LED preset overwrites.

VoiceChain talks to the microphone's vendor HID interface (`03f0:0d84`,
report ID `0x77`, 63-byte payload) using the command set reverse-engineered by
[OpenHyperX](https://github.com/chase-irql/OpenHyperX). It reads, every 0.4 s:

| quantity | get cmd | set cmd | notes |
| --- | --- | --- | --- |
| polar pattern | `0x85` | `0x05` | raw 0 bidirectional, 1 cardioid, 2 omnidirectional, 3 stereo |
| mute | `0x86` | `0x06` | tap-to-mute sensor on top of the mic |
| high-pass filter | `0x87` | `0x07` | |
| mic gain | `0x88` | `0x08` | 0–100 %, the knob's gain mode |
| headphone volume | `0x89` | — | 0–100 %, USB playback volume, the knob's headphone mode |
| monitor mix | `0x8A` | `0x0A` | 0–6, the knob's monitor-mix mode |

The Mic gain slider (and `voicechain mic gain <0-100>`) writes the same `0x08`
command the front knob uses. **Mute** (`voicechain mic mute on|off`, HID
`0x06`) is the tap-to-mute sensor's command: the firmware gates the audio
internally and, in Original lighting, the ring goes dark. **Sleep**
(`voicechain mic sleep on|off`) is a soft sleep: it mutes the mic over HID,
remembers the active software LED preset, and temporarily switches a software
preset (`pulse`, `synthwave`, …) to `off` so the ring is dark; **Wake** unmutes
and restores that preset. In Original mode nothing is changed on the LED side
because muting already darkens the ring. Sleep state is kept in
`~/.config/voicechain/mic-sleep.json`. The QuadCast 2 S has no vendor
power-off/USB-suspend command, so USB power stays on; cutting power needs an
unplugged/switchable port. Knob and button changes arrive as
`0x77 <set-id> <value>` reports. `MicMonitor`
(in `voicechain_ui.py`) owns the hidraw handle, polls the state, keeps
`~/.config/voicechain/mic-state.json` fresh, infers which control the knob last
changed (`knob_mode`) and raises a GNOME notification
(`notify-send`, same-key so it replaces itself) on every change. The control
panel's **Microphone** card and `voicechain mic status` show the same data.

HID access needs both QuadCast 2 S interfaces (the `02b5` LED controller **and**
the `0d84` audio device HID). The udev rule must be numbered **before** 73 —
systemd applies `uaccess` in `73-seat-late.rules`, so a `99-*` rule sets the
tag in the udev database but never gets an ACL. `udev/70-voicechain.rules` sets
`uaccess` and a `plugdev` fallback for both IDs.

### After plugging in the QuadCast

```bash
voicechain devices                 # find the new source, confirm it is the default (*)
voicechain use voice-studio        # binds to the current default source
voicechain default on              # optional: system-wide default
voicechain led status              # LED preset / controller state (03f0:02b5)
voicechain mic status              # polar pattern, gain, headphone volume, monitor mix, mute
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
`/api/default`, `/api/meter`, `/api/led`, `/api/led/use`, `/api/mic`,
`/api/mic/pattern`, `/api/mic/gain`, `/api/mic/mute` and `/api/mic/sleep` were
called directly and through the page; mute toggles HID `0x06` (read back), and
sleep muted + darkened software LEDs and wake restored the preset;
`voicechain-ui.service` is enabled and running; `ui/app.js` passes `node --check`.
Lighting preset switching updates `led-active.toml` and restarts
`voicechain-led.service`; the presets were validated as TOML against the
quadcast2srgb display schema. With the QuadCast 2 S attached, selecting a
software preset (e.g. Pulse) enabled and started `voicechain-led.service` and
`qc2srgb` opened the controller; selecting **Original** deleted
`led-active.toml`, stopped `qc2srgb`, disabled the unit (`disabled`/`inactive`)
and the panel showed `Original` active. The colours on the ring were not judged
by eye here.

**QuadCast 2 S HID (measured on hardware):** queries returned cardioid /
omnidirectional, unmuted, high-pass off, gain 80→94, headphone volume 36 %,
mix 3. Switching to Stereo through `POST /api/mic/pattern` and to
Omnidirectional through `voicechain mic pattern omnidirectional` both took
effect and read back correctly; page clicks matched. Turning the front knob in
gain mode changed gain 80→94 and the monitor recorded `knob_mode: "gain"`; the
hold-for-pattern action emitted `77 05 02` and updated the state to
Omnidirectional. `notify-send` is present and exits 0. With no headphones in
the 3.5 mm jack (`Headphone - Output Jack = off`), pressing the knob three times
produced no HID report or state change — the headphone/mix modes are inactive
without headphones, so the UI labels `knob_mode` as "last adjusted" rather than
claiming the current mode.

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
- Lighting control targets the **QuadCast 2 S** only (LED controller
  `03f0:02b5`). Do not run two LED tools at once (NGENUITY in a VM, QuadcastRGB,
  OpenRGB, the standalone `quadcast2srgb.service`); the installer retires an old
  `quadcast2srgb.service` if it finds one. Without the udev rule the service runs
  but cannot open the controller, and the UI shows the warning.
- Default LED mode is **Original**: `voicechain-led.service` is disabled and
  `led-active.toml` does not exist; the mic firmware shows its own lighting and
  indicators. The udev rule is still required for the Microphone card (polar
  pattern etc.) and for any software preset you select later.
- The microphone state card and notifications need the `70-voicechain.rules`
  udev rule for both `03f0:02b5` (LED controller) and `03f0:0d84` (audio device
  HID). Without it the card shows `Not connected` even though the mic captures
  audio fine.
- The front knob's *adjustment mode* (mic gain / headphone / monitor mix) is not
  reported over HID — the device exposes the resulting values, not the selected
  mode. VoiceChain therefore shows all three live values and marks which one the
  knob changed last; pressing the knob without headphones changes nothing (the
  headphone and mix modes need a 3.5 mm headphone plugged into the mic). Polar
  pattern, mute and high-pass are reported explicitly and arrive as events.
- `0x89` (headphone volume) is the microphone's own 0–100 scale, not the raw USB
  PCM value; `0x8A` (monitor mix) is a small 0–6 scale (displayed as %).
- Sleep is a **soft sleep** (HID mute + dark ring): the QuadCast 2 S has no
  documented sleep or USB-power-off command and its USB interface stays
  powered. Unplugging it, or using a switchable USB port, is the only way to
  remove USB power.

## Files

```
voicechain/
├── install.sh              # rootless installer (plugins, LED controller, CLI links, units, launcher)
├── voicechain              # CLI (symlinked to ~/.local/bin/voicechain)
├── voicechain_lib.py       # JSON schema, profile store, config renderer
├── voicechain_led.py       # QuadCast 2 S LED preset manager
├── voicechain_mic.py       # QuadCast 2 S HID client + MicMonitor (state, events, notifications)
├── voicechain_ui.py        # control-panel server (stdlib http.server, :17820)
├── ui/                     # index.html, style.css, app.js, favicon.svg, favicon-32/180/512.png, favicon.ico
├── led/                    # qc2srgb wrapper + presets/*.toml (bin/, lib/ fetched by installer)
├── systemd/voicechain-ui.service.in
├── systemd/voicechain-led.service
├── udev/70-voicechain.rules      # uaccess/plugdev rule for 03f0:02b5 + 03f0:0d84 hidraw
├── desktop/voicechain.desktop
├── deploy/nginx-voicechain.conf   # optional http://voicechain vhost
├── lib/                    # third-party LADSPA plugins, fetched by the installer (not committed)
├── scripts/fetch-plugins.sh      # werman RNNoise v1.22 + SWH compressor/limiter/gate (sha256 pinned)
├── scripts/fetch-deepfilter.sh   # DeepFilterNet LADSPA v0.5.6 (sha256 pinned)
├── scripts/fetch-led.sh          # quadcast2srgb v0.4.0 + libhidapi/libportaudio (sha256 pinned)
├── scripts/build_favicon.py      # rasterises favicon.svg -> PNGs + 4-size ICO (Pillow)
├── profiles/               # *.json: voice-studio, voice-clean, voice-broadcast, voice-bypass (+ custom)
├── docs/voicechain-ui.png  # control panel screenshot
├── LICENSE                 # MIT
├── THIRD_PARTY_NOTICES.md  # licenses of the fetched plugins and LED controller
├── .state.json             # last profile/mic/default (git-ignored)
└── README.md
```

Active configs: `~/.config/pipewire/filter-chain.conf.d/90-voicechain.conf`
(audio, regenerated on every apply) and `~/.config/voicechain/led-active.toml`
(LED preset). `~/.config/voicechain/mic-state.json` caches the last QuadCast 2 S
state for `voicechain mic status`.
Logs: `journalctl --user -u filter-chain.service -f`,
`journalctl --user -u voicechain-ui.service -f` and
`journalctl --user -u voicechain-led.service -f`.

## License

MIT — see [LICENSE](LICENSE). The DSP plugins fetched into `lib/` and the LED
controller (`quadcast2srgb`, MIT) fetched into `led/` are third-party components
under their own licenses (GPL-3.0-or-later for the RNNoise LADSPA plugin,
GPL-2.0-or-later for the SWH compressor/limiter/gate, MIT OR Apache-2.0 for
DeepFilterNet); they are not stored in this repository. See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Uninstall

```bash
systemctl --user disable --now voicechain-ui.service voicechain-led.service 2>/dev/null || true
rm -f ~/.config/systemd/user/voicechain-ui.service ~/.config/systemd/user/voicechain-led.service \
      ~/.local/share/applications/voicechain.desktop
systemctl --user daemon-reload
voicechain default off 2>/dev/null || true
voicechain off
rm -f ~/.local/bin/voicechain ~/.local/bin/qc2srgb
rm -rf ~/.config/voicechain ~/Documents/voicechain
sudo rm -f /etc/udev/rules.d/70-voicechain.rules /etc/udev/rules.d/99-quadcast2srgb.rules  # if installed
sudo udevadm control --reload-rules
```
