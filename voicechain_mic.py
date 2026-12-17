"""VoiceChain microphone module - HyperX QuadCast 2 S status & control.

The microphone's configuration HID interface is the vendor report collection on
the audio device 03f0:0d84 (report ID 0x77, 63-byte payload).  The command set
was reverse-engineered by the OpenHyperX project (ngenuity2 analysis) and is
validated against the QuadCast 2 S:

  get  0x81 device info        0x85 polar pattern     0x86 mute
       0x87 high-pass filter   0x88 microphone gain   0x89 headphone volume
       0x8A monitor mix
  set  0x05 polar pattern (0 bidirectional, 1 cardioid, 2 omnidirectional, 3 stereo)
       0x06 mute (0/1)         0x07 high-pass (0/1)   0x08 mic gain (0-100)
       0x0A monitor mix (0-6)

Knob-driven changes arrive as 0x77 <set-id> <value> reports; get replies use
the 0x8x ids.  `MicMonitor` owns the hidraw handle, polls the state, records
the last knob-adjusted control (mic gain / headphone volume / monitor mix) and
raises a GNOME notification when something changes.
"""

from __future__ import annotations

import glob
import json
import os
import re
import select
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

CONFIG_DIR = Path.home() / ".config" / "voicechain"
STATE_FILE = CONFIG_DIR / "mic-state.json"

VENDOR_ID = 0x03F0
PRODUCT_AUDIO = 0x0D84
REPORT_ID = 0x77

GET_INFO = 0x81
GET_PATTERN = 0x85
GET_MUTE = 0x86
GET_HIGHPASS = 0x87
GET_GAIN = 0x88
GET_PLAYBACK_VOLUME = 0x89
GET_MIX = 0x8A

SET_PATTERN = 0x05
SET_MUTE = 0x06
SET_HIGHPASS = 0x07
SET_GAIN = 0x08
SET_MIX = 0x0A

PATTERNS: list[dict[str, Any]] = [
    {"id": "cardioid", "name": "Cardioid", "raw": 1, "desc": "Front only — solo voice, streaming"},
    {"id": "omnidirectional", "name": "Omnidirectional", "raw": 2, "desc": "Every direction — group recordings"},
    {"id": "stereo", "name": "Stereo", "raw": 3, "desc": "Wide stereo — ASMR, instruments"},
    {"id": "bidirectional", "name": "Bidirectional", "raw": 0, "desc": "Front and back — interviews"},
]
PATTERN_BY_ID: dict[str, dict[str, Any]] = {p["id"]: p for p in PATTERNS}
PATTERN_BY_RAW: dict[int, dict[str, Any]] = {p["raw"]: p for p in PATTERNS}

KNOB_MODES = {"gain": "Mic gain", "playback": "Headphone volume", "mix": "Monitor mix"}
MIX_MAX = 6

_FIELD_KEYS = ("pattern", "pattern_name", "pattern_raw", "muted", "high_pass", "gain", "playback_volume", "mix")


class MicError(RuntimeError):
    """Raised when the QuadCast 2 S is absent or does not answer."""


def blank_state() -> dict:
    return {
        "present": False,
        "pattern": None,
        "pattern_name": None,
        "pattern_raw": None,
        "muted": None,
        "high_pass": None,
        "gain": None,
        "playback_volume": None,
        "mix": None,
        "knob_mode": None,
        "updated": None,
    }


def public_state(state: dict) -> dict:
    """State plus the static metadata the control panel renders."""
    out = dict(state)
    out["patterns"] = PATTERNS
    out["knob_modes"] = KNOB_MODES
    return out


def _pattern_fields(raw: int) -> dict | None:
    p = PATTERN_BY_RAW.get(raw)
    if p is None:
        return None
    return {"pattern": p["id"], "pattern_name": p["name"], "pattern_raw": raw}


def find_hidraw() -> str | None:
    """Return the hidraw node of the 03f0:0d84 vendor collection (report 0x77)."""
    paths = glob.glob("/dev/hidraw*")
    paths.sort(key=lambda p: int(p.rsplit("hidraw", 1)[1]) if p.rsplit("hidraw", 1)[1].isdigit() else 9999)
    for path in paths:
        sysdir = Path("/sys/class/hidraw") / Path(path).name / "device"
        try:
            uevent = (sysdir / "uevent").read_text()
        except OSError:
            continue
        m = re.search(r"HID_ID=[0-9A-Fa-f]+:([0-9A-Fa-f]{8}):([0-9A-Fa-f]{8})", uevent)
        if not m or int(m.group(1), 16) != VENDOR_ID or int(m.group(2), 16) != PRODUCT_AUDIO:
            continue
        try:
            desc = (sysdir / "report_descriptor").read_bytes()
        except OSError:
            continue
        if not any(desc[i] == 0x85 and desc[i + 1] == REPORT_ID for i in range(len(desc) - 1)):
            continue
        return path
    return None


class MicDevice:
    """Thin blocking HID client for the QuadCast 2 S command protocol."""

    def __init__(self, path: str):
        self.path = str(path)
        self.fd = -1
        self.events: list[tuple[int, int]] = []

    # -- lifecycle ---------------------------------------------------------
    def open(self) -> None:
        self.fd = os.open(self.path, os.O_RDWR | os.O_NONBLOCK)
        self.events.clear()

    def close(self) -> None:
        if self.fd >= 0:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = -1

    # -- raw I/O -----------------------------------------------------------
    def _send(self, cmd: int, value: int | None = None) -> None:
        buf = bytearray(64)
        buf[0] = REPORT_ID
        buf[1] = cmd
        if value is not None:
            buf[2] = value & 0xFF
        try:
            os.write(self.fd, bytes(buf))
        except OSError as exc:
            raise MicError(f"HID write failed: {exc}") from exc

    def _read_once(self, timeout: float):
        ready, _, _ = select.select([self.fd], [], [], timeout)
        if not ready:
            return None
        try:
            data = os.read(self.fd, 4096)
        except BlockingIOError:
            return None
        except OSError as exc:
            raise MicError(f"HID read failed: {exc}") from exc
        if not data or len(data) < 3 or data[0] != REPORT_ID:
            return None
        return data[1], data[2]

    def drain(self) -> None:
        """Move queued reports into self.events without blocking."""
        while True:
            item = self._read_once(0.0)
            if item is None:
                return
            self.events.append(item)

    def _wait_for(self, cmd: int, timeout: float) -> int | None:
        end = time.monotonic() + timeout
        while True:
            remaining = end - time.monotonic()
            if remaining <= 0:
                return None
            item = self._read_once(min(remaining, 0.05))
            if item is None:
                continue
            rcmd, val = item
            if rcmd == cmd:
                return val
            self.events.append((rcmd, val))

    # -- commands ----------------------------------------------------------
    def query(self, cmd: int, timeout: float = 0.5) -> int:
        self.drain()
        self._send(cmd)
        val = self._wait_for(cmd, timeout)
        if val is None:
            raise MicError(f"no response to 0x{cmd:02x}")
        return val

    def set_value(self, cmd: int, value: int, ack_cmd: int | None = None, timeout: float = 0.45) -> int | None:
        self.drain()
        self._send(cmd, value)
        return self._wait_for(ack_cmd if ack_cmd is not None else cmd, timeout)

    def read_state(self) -> dict:
        raw = self.query(GET_PATTERN)
        fields = _pattern_fields(raw)
        if fields is None:
            raise MicError(f"unknown polar pattern value {raw}")
        return {
            "present": True,
            **fields,
            "muted": bool(self.query(GET_MUTE)),
            "high_pass": bool(self.query(GET_HIGHPASS)),
            "gain": self.query(GET_GAIN),
            "playback_volume": self.query(GET_PLAYBACK_VOLUME),
            "mix": self.query(GET_MIX),
        }

    def set_pattern(self, pattern_id: str) -> dict:
        p = PATTERN_BY_ID.get(pattern_id)
        if p is None:
            raise ValueError("pattern must be one of: " + ", ".join(PATTERN_BY_ID))
        self.set_value(SET_PATTERN, p["raw"], ack_cmd=SET_PATTERN)
        state = self.read_state()
        if state["pattern"] != pattern_id:
            raise MicError(f"device answered {state['pattern_name']} instead of {p['name']}")
        return state


# ---------------------------------------------------------------------------
# direct helpers (CLI fallback / scripts; MicMonitor normally owns the device)
# ---------------------------------------------------------------------------

def read_state_direct() -> dict:
    path = find_hidraw()
    if path is None:
        return public_state(blank_state())
    dev = MicDevice(path)
    dev.open()
    try:
        return public_state({**blank_state(), **dev.read_state(), "updated": time.time()})
    finally:
        dev.close()


def set_pattern_direct(pattern_id: str) -> dict:
    path = find_hidraw()
    if path is None:
        raise MicError("QuadCast 2 S is not connected")
    dev = MicDevice(path)
    dev.open()
    try:
        state = dev.set_pattern(pattern_id)
        cached = load_cached_state() or blank_state()
        cached.update(state)
        cached["present"] = True
        cached["updated"] = time.time()
        _write_state_file(cached)
        return public_state(cached)
    finally:
        dev.close()


def set_gain_direct(gain: int) -> dict:
    value = int(gain)
    if not 0 <= value <= 100:
        raise ValueError("gain must be between 0 and 100")
    path = find_hidraw()
    if path is None:
        raise MicError("QuadCast 2 S is not connected")
    dev = MicDevice(path)
    dev.open()
    try:
        dev.set_value(SET_GAIN, value, ack_cmd=SET_GAIN)
        state = dev.read_state()
        if state["gain"] != value:
            raise MicError(f"device answered gain {state['gain']} instead of {value}")
        cached = load_cached_state() or blank_state()
        cached.update(state)
        cached["present"] = True
        cached["updated"] = time.time()
        _write_state_file(cached)
        return public_state(cached)
    finally:
        dev.close()


def apply_hardware(gain: int | None = None, pattern: str | None = None) -> dict | None:
    """Best-effort apply of a profile's hardware defaults (mic gain, polar pattern)."""
    path = find_hidraw()
    if path is None:
        return None
    dev = MicDevice(path)
    dev.open()
    try:
        if isinstance(pattern, str) and pattern in PATTERN_BY_ID:
            dev.set_value(SET_PATTERN, PATTERN_BY_ID[pattern]["raw"], ack_cmd=SET_PATTERN)
        if gain is not None:
            value = int(gain)
            if 0 <= value <= 100:
                dev.set_value(SET_GAIN, value, ack_cmd=SET_GAIN)
        return dev.read_state()
    finally:
        dev.close()


def set_mute_direct(muted: bool) -> dict:
    path = find_hidraw()
    if path is None:
        raise MicError("QuadCast 2 S is not connected")
    dev = MicDevice(path)
    dev.open()
    try:
        dev.set_value(SET_MUTE, 1 if muted else 0, ack_cmd=SET_MUTE)
        state = dev.read_state()
        if state["muted"] != bool(muted):
            raise MicError("microphone did not change its mute state")
        cached = load_cached_state() or blank_state()
        cached.update(state)
        cached["present"] = True
        cached["updated"] = time.time()
        _write_state_file(cached)
        return public_state(cached)
    finally:
        dev.close()


def load_cached_state() -> dict | None:
    try:
        data = json.loads(STATE_FILE.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    out = blank_state()
    out.update({k: v for k, v in data.items() if k in out})
    return out


def _write_state_file(state: dict) -> None:
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(".tmp")
        payload = {k: state.get(k) for k in blank_state()}
        tmp.write_text(json.dumps(payload, indent=2) + "\n")
        tmp.replace(STATE_FILE)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# notifications
# ---------------------------------------------------------------------------

def notify(title: str, body: str = "", icon: str = "audio-input-microphone-symbolic", timeout_ms: int = 1600) -> None:
    exe = shutil.which("notify-send")
    if not exe:
        return
    try:
        subprocess.Popen(
            [exe, "-a", "VoiceChain", "-i", icon, "-t", str(timeout_ms),
             "-h", "string:x-canonical-private-synchronous:voicechain-mic", title, body],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
        )
    except OSError:
        pass


def _describe_change(key: str, value: Any, state: dict) -> tuple[str, str, str] | None:
    if key == "pattern":
        p = PATTERN_BY_ID.get(value)
        if not p:
            return None
        return f"Polar pattern: {p['name']}", p["desc"], "audio-input-microphone-symbolic"
    if key == "muted":
        if value:
            return "Microphone muted", "Tap the top of the microphone to unmute", "microphone-disabled-symbolic"
        return "Microphone live", "", "audio-input-microphone-symbolic"
    if key == "high_pass":
        return ("High-pass filter on" if value else "High-pass filter off"), "", "audio-input-microphone-symbolic"
    if key == "gain":
        return f"Mic gain: {value}%", "Front knob · mic gain mode", "audio-input-microphone-symbolic"
    if key == "playback_volume":
        return f"Headphone volume: {value}%", "Front knob · playback volume mode", "audio-volume-high-symbolic"
    if key == "mix":
        pct = round(value * 100 / MIX_MAX)
        return f"Monitor mix: {pct}%", "Front knob · monitor mix mode", "audio-speakers-symbolic"
    return None


class MicMonitor(threading.Thread):
    """Owns the QuadCast 2 S hidraw handle: poll state, handle knob events, notify."""

    POLL = 0.4

    def __init__(self, enable_notifications: bool = True):
        super().__init__(name="voicechain-mic", daemon=True)
        self._lock = threading.Lock()
        self._state = blank_state()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._pending: list[tuple[str, Any, threading.Event, dict]] = []
        self._device: MicDevice | None = None
        self._first = True
        self._enable_notifications = enable_notifications

    # -- public API --------------------------------------------------------
    def snapshot(self) -> dict:
        with self._lock:
            return public_state(self._state)

    def set_pattern(self, pattern_id: str) -> dict:
        pid = str(pattern_id).strip().lower()
        if pid not in PATTERN_BY_ID:
            raise ValueError("pattern must be one of: " + ", ".join(PATTERN_BY_ID))
        return self._submit("pattern", pid)

    def set_gain(self, gain: int) -> dict:
        value = int(gain)
        if not 0 <= value <= 100:
            raise ValueError("gain must be between 0 and 100")
        return self._submit("gain", value)

    def set_mute(self, muted: bool) -> dict:
        return self._submit("mute", bool(muted))

    def _submit(self, action: str, arg: Any) -> dict:
        ev = threading.Event()
        box: dict = {}
        self._pending.append((action, arg, ev, box))
        self._wake.set()
        if not ev.wait(5.0):
            raise MicError("timed out waiting for the QuadCast 2 S")
        if "error" in box:
            raise box["error"]
        return box["state"]

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    # -- thread loop -------------------------------------------------------
    def run(self) -> None:  # noqa: C901 - small state machine
        while not self._stop.is_set():
            try:
                if self._device is None:
                    path = find_hidraw()
                    if path is None:
                        self._fail_pending(MicError("QuadCast 2 S is not connected"))
                        self._mark_absent()
                        self._wake.wait(0.6)
                        self._wake.clear()
                        continue
                    dev = MicDevice(path)
                    dev.open()
                    self._device = dev
                    self._first = True

                dev = self._device
                assert dev is not None
                self._process_pending(dev)
                self._pump_events(dev)
                fresh = dev.read_state()
                self._merge(fresh)
                self._pump_events(dev)
                self._process_pending(dev)
                self._wake.wait(self.POLL)
                self._wake.clear()
            except (OSError, MicError) as exc:
                self._fail_pending(MicError(f"microphone error: {exc}"))
                if self._device is not None:
                    self._device.close()
                    self._device = None
                self._mark_absent()
                self._wake.wait(0.8)
                self._wake.clear()

    # -- internals ---------------------------------------------------------
    def _fail_pending(self, exc: Exception) -> None:
        while self._pending:
            _, _, ev, box = self._pending.pop(0)
            box["error"] = exc
            ev.set()

    def _process_pending(self, dev: MicDevice) -> None:
        while self._pending:
            action, arg, ev, box = self._pending.pop(0)
            try:
                if action == "pattern":
                    state = dev.set_pattern(str(arg))
                elif action == "gain":
                    value = int(arg)
                    dev.set_value(SET_GAIN, value, ack_cmd=SET_GAIN)
                    state = dev.read_state()
                    if state["gain"] != value:
                        raise MicError(f"device answered gain {state['gain']} instead of {value}")
                elif action == "mute":
                    want = bool(arg)
                    dev.set_value(SET_MUTE, 1 if want else 0, ack_cmd=SET_MUTE)
                    state = dev.read_state()
                    if state["muted"] != want:
                        raise MicError("microphone did not change its mute state")
                else:
                    raise MicError(f"unknown microphone action: {action}")
                merged = dict(self._state)
                merged.update(state)
                merged["present"] = True
                self._merge(merged)
                with self._lock:
                    box["state"] = public_state(self._state)
            except Exception as exc:  # noqa: BLE001
                box["error"] = MicError(str(exc))
            finally:
                ev.set()

    def _pump_events(self, dev: MicDevice) -> None:
        dev.drain()
        if not dev.events:
            return
        events, dev.events = dev.events, []
        for cmd, val in events:
            if cmd in (SET_PATTERN, GET_PATTERN):
                self._apply_raw_pattern(val)
            elif cmd in (SET_MUTE, GET_MUTE):
                self._apply_fields({"muted": bool(val)})
            elif cmd in (SET_HIGHPASS, GET_HIGHPASS):
                self._apply_fields({"high_pass": bool(val)})
            elif cmd in (SET_GAIN, GET_GAIN):
                self._apply_fields({"gain": val}, knob="gain")
            elif cmd == GET_PLAYBACK_VOLUME:
                self._apply_fields({"playback_volume": val}, knob="playback")
            elif cmd in (SET_MIX, GET_MIX):
                self._apply_fields({"mix": val}, knob="mix")

    def _apply_raw_pattern(self, raw: int) -> None:
        fields = _pattern_fields(raw)
        if fields:
            self._apply_fields(fields)

    def _apply_fields(self, fields: dict, knob: str | None = None) -> None:
        with self._lock:
            if not self._state.get("present"):
                return
            diffs = {k: v for k, v in fields.items() if self._state.get(k) != v}
            if not diffs:
                return
            self._state.update(diffs)
            if knob:
                self._state["knob_mode"] = knob
            self._state["updated"] = time.time()
            snap = dict(self._state)
            _write_state_file(snap)
        self._emit_notifications(diffs, snap)

    def _merge(self, fresh: dict) -> None:
        with self._lock:
            was_present = bool(self._state.get("present"))
            if not was_present:
                self._state = {**blank_state(), **{k: v for k, v in fresh.items() if k in _FIELD_KEYS}}
                self._state.update({"present": True, "updated": time.time()})
                snap = dict(self._state)
                _write_state_file(snap)
                self._first = False
                return
            diffs = {k: fresh[k] for k in _FIELD_KEYS if k in fresh and fresh[k] is not None and self._state.get(k) != fresh[k]}
            if not diffs:
                return
            self._state.update(diffs)
            knob = None
            for key, mode in (("gain", "gain"), ("playback_volume", "playback"), ("mix", "mix")):
                if key in diffs:
                    knob = mode
            if knob:
                self._state["knob_mode"] = knob
            self._state["updated"] = time.time()
            snap = dict(self._state)
            _write_state_file(snap)
        self._emit_notifications(diffs, snap)

    def _emit_notifications(self, diffs: dict, snap: dict) -> None:
        if not self._enable_notifications:
            return
        # Don't fire a burst on the first snapshot after connecting.
        if self._first:
            return
        sent = False
        for key, value in diffs.items():
            if key in ("pattern_name", "pattern_raw"):
                continue
            desc = _describe_change(key, value, snap)
            if desc:
                title, body, icon = desc
                notify(title, body, icon)
                sent = True

    def _mark_absent(self) -> None:
        with self._lock:
            if not self._state.get("present"):
                return
            self._state = blank_state()
            _write_state_file(self._state)
            self._first = True
