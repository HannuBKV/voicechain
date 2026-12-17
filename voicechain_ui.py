#!/usr/bin/env python3
"""voicechain-ui - local control panel for the VoiceChain microphone.

Serves a small web UI on 127.0.0.1:17820 and a JSON API that reads/edits the
profiles in profiles/*.json, applies them through the `voicechain` CLI, and
provides input/output level meters via short-lived `pw-record --raw` streams.

Stdlib only; runs as a systemd user service (voicechain-ui.service).
"""

from __future__ import annotations

import json
import math
import os
import re
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import voicechain_lib as vcl  # noqa: E402
import voicechain_led as vled  # noqa: E402
import voicechain_mic as vmic  # noqa: E402

HOST = os.environ.get("VOICECHAIN_UI_HOST", "127.0.0.1")
PORT = int(os.environ.get("VOICECHAIN_UI_PORT", "17820"))

SLEEP_FILE = Path.home() / ".config" / "voicechain" / "mic-sleep.json"
_SLEEP_LOCK = threading.Lock()


def _sleep_info() -> dict:
    try:
        data = json.loads(SLEEP_FILE.read_text())
    except (OSError, json.JSONDecodeError):
        return {"sleeping": False, "led_prev": None}
    return data if isinstance(data, dict) else {"sleeping": False, "led_prev": None}


def sleep_is_on() -> bool:
    return bool(_sleep_info().get("sleeping"))


def mic_view(snapshot: dict | None = None) -> dict:
    data = MIC.snapshot() if snapshot is None else dict(snapshot)
    data["sleeping"] = sleep_is_on()
    return data


def sleep_enter() -> dict:
    """Mute the microphone at the hardware level and darken the ring."""
    with _SLEEP_LOCK:
        led_prev = vled.active_preset_id()
        led_switched = False
        if led_prev and led_prev not in ("original", "off"):
            try:
                vled.apply("off")
                led_switched = True
            except Exception:  # noqa: BLE001 - LED failure must not block muting
                pass
        try:
            MIC.set_mute(True)
        except Exception:
            if led_switched and isinstance(led_prev, str):
                try:
                    vled.apply(led_prev)
                except Exception:  # noqa: BLE001
                    pass
            raise
        SLEEP_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = SLEEP_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps({"sleeping": True, "led_prev": led_prev}))
        tmp.replace(SLEEP_FILE)
        return mic_view()


def sleep_wake() -> dict:
    """Unmute the microphone and restore the lighting preset changed by sleep."""
    with _SLEEP_LOCK:
        MIC.set_mute(False)
        info = _sleep_info()
        prev = info.get("led_prev")
        if isinstance(prev, str) and prev not in ("original", "off"):
            try:
                vled.apply(prev)
            except Exception:  # noqa: BLE001
                pass
        try:
            SLEEP_FILE.unlink()
        except OSError:
            pass
        return mic_view()
UI_DIR = ROOT / "ui"
CLI = [sys.executable, str(ROOT / "voicechain")]
SOURCE_NAME = "voicechain_source"
STATE_FILE = ROOT / ".state.json"


def pw_env() -> dict:
    env = os.environ.copy()
    if not env.get("XDG_RUNTIME_DIR"):
        candidate = f"/run/user/{os.getuid()}"
        if os.path.isdir(candidate):
            env["XDG_RUNTIME_DIR"] = candidate
    return env


def run(cmd: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, env=pw_env(), timeout=timeout)


def run_cli(*args: str) -> None:
    result = run(CLI + list(args), timeout=40)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "voicechain failed").strip()
        raise RuntimeError(detail)


def read_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def nodes() -> list[dict]:
    try:
        data = json.loads(run(["pw-dump"], timeout=10).stdout)
    except (json.JSONDecodeError, subprocess.SubprocessError):
        return []
    out = []
    for obj in data:
        if obj.get("type") != "PipeWire:Interface:Node":
            continue
        props = obj.get("info", {}).get("props", {})
        virtual = props.get("node.virtual", False)
        out.append(
            {
                "id": obj.get("id"),
                "name": props.get("node.name", ""),
                "desc": props.get("node.description", ""),
                "class": props.get("media.class", ""),
                "virtual": virtual in (True, "true"),
                "state": obj.get("info", {}).get("state", ""),
            }
        )
    return out


def default_source() -> str | None:
    try:
        out = run(["pw-metadata", "-n", "default", "0"], timeout=10).stdout
    except subprocess.SubprocessError:
        return None
    for line in out.splitlines():
        if "key:'default.audio.source'" not in line:
            continue
        match = re.search(r"value:'(\{.*?\})'", line)
        if match:
            try:
                return json.loads(match.group(1)).get("name")
            except json.JSONDecodeError:
                pass
    return None


def physical_sources() -> list[dict]:
    return sorted(
        (
            n
            for n in nodes()
            if n["class"] == "Audio/Source"
            and not n["virtual"]
            and n["name"] != SOURCE_NAME
        ),
        key=lambda n: n["name"],
    )


def build_state() -> dict:
    state = read_state()
    all_nodes = nodes()
    source = next((n for n in all_nodes if n["name"] == SOURCE_NAME), None)
    sources = [n for n in all_nodes if n["class"] == "Audio/Source"]
    default = default_source()
    active_profile = state.get("profile")
    params = None
    if active_profile:
        try:
            params = vcl.load_profile(active_profile)
        except (FileNotFoundError, ValueError, json.JSONDecodeError):
            params = None
    return {
        "profiles": vcl.list_profiles(),
        "active": {
            "profile": active_profile,
            "mic": state.get("mic"),
            "source_present": source is not None,
            "source_id": source["id"] if source else None,
            "source_state": source["state"] if source else None,
            "default_input": default,
            "using_voicechain_default": default == SOURCE_NAME,
        },
        "params": params or vcl.default_params(),
        "devices": [
            {
                "id": n["id"],
                "name": n["name"],
                "desc": n["desc"],
                "state": n["state"],
                "is_default": n["name"] == default,
            }
            for n in sorted(
                (n for n in sources if not n["virtual"] and n["name"] != SOURCE_NAME),
                key=lambda n: n["name"],
            )
        ],
        "engines": [
            {"id": "deepfilter", "name": "DeepFilterNet3"},
            {"id": "rnnoise", "name": "RNNoise"},
            {"id": "bypass", "name": "Off"},
        ],
        "mic": mic_view(),
    }


# --------------------------------------------------------------------------- meters


class MeterProcess:
    """Runs `pw-record --raw` on a source and keeps an RMS dBFS reading."""

    CHUNK_BYTES = 4800 * 4  # 100 ms of mono f32 at 48 kHz

    def __init__(self, target: str):
        self.target = target
        self.value: float | None = None
        self.ts = 0.0
        self.proc: subprocess.Popen | None = None
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        if self.proc and self.proc.poll() is None:
            return
        self.proc = subprocess.Popen(
            [
                "pw-record",
                "--raw",
                "--format",
                "f32",
                "--rate",
                "48000",
                "--channels",
                "1",
                "--target",
                self.target,
                "-",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=pw_env(),
        )
        self.thread = threading.Thread(target=self._reader, daemon=True)
        self.thread.start()

    def _reader(self) -> None:
        proc = self.proc
        if not proc or not proc.stdout:
            return
        stream = proc.stdout
        try:
            while True:
                buf = b""
                while len(buf) < self.CHUNK_BYTES:
                    part = stream.read(self.CHUNK_BYTES - len(buf))
                    if not part:
                        return
                    buf += part
                count = len(buf) // 4
                if count == 0:
                    continue
                samples = struct.unpack(f"<{count}f", buf[: count * 4])
                mean_sq = sum(s * s for s in samples) / count
                rms = math.sqrt(mean_sq) if mean_sq > 0 else 0.0
                db = 20.0 * math.log10(rms + 1e-9)
                self.value = max(-90.0, min(0.0, db))
                self.ts = time.time()
        finally:
            try:
                proc.terminate()
            except OSError:
                pass

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.terminate()
            except OSError:
                pass
        self.proc = None

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None


class MeterManager:
    IDLE_STOP_SECONDS = 5.0

    def __init__(self):
        self.lock = threading.Lock()
        self.in_meter: MeterProcess | None = None
        self.out_meter: MeterProcess | None = None
        self.last_poll = 0.0
        self.stop_thread: threading.Thread | None = None
        self.stop_thread_started = False

    def poll(self) -> dict:
        with self.lock:
            self.last_poll = time.time()
            if not self.stop_thread_started:
                self.stop_thread = threading.Thread(target=self._watchdog, daemon=True)
                self.stop_thread.start()
                self.stop_thread_started = True
            state = read_state()
            mic = state.get("mic")
            if not mic:
                sources = physical_sources()
                default = default_source()
                mic = default if default and default != SOURCE_NAME else (
                    sources[0]["name"] if sources else None
                )
            if mic:
                if self.in_meter is None or self.in_meter.target != mic:
                    if self.in_meter:
                        self.in_meter.stop()
                    self.in_meter = MeterProcess(mic)
                self.in_meter.start()
            out_active = any(n["name"] == SOURCE_NAME for n in nodes())
            if out_active:
                if self.out_meter is None:
                    self.out_meter = MeterProcess(SOURCE_NAME)
                self.out_meter.start()
            else:
                if self.out_meter:
                    self.out_meter.stop()

            now = time.time()
            return {
                "in_db": self.in_meter.value if self.in_meter and now - self.in_meter.ts < 1.0 else None,
                "out_db": self.out_meter.value if self.out_meter and now - self.out_meter.ts < 1.0 else None,
                "ts": now,
            }

    def _watchdog(self) -> None:
        while True:
            time.sleep(1.0)
            with self.lock:
                if time.time() - self.last_poll < self.IDLE_STOP_SECONDS:
                    continue
                if self.in_meter:
                    self.in_meter.stop()
                    self.in_meter = None
                if self.out_meter:
                    self.out_meter.stop()
                    self.out_meter = None
                self.stop_thread_started = False
                return


METERS = MeterManager()
MIC = vmic.MicMonitor()


# --------------------------------------------------------------------------- HTTP


class Handler(BaseHTTPRequestHandler):
    server_version = "VoiceChainUI/1.0"

    def log_message(self, format, *args):  # noqa: A002 - quiet unless debugging
        if os.environ.get("VOICECHAIN_UI_DEBUG"):
            super().log_message(format, *args)

    # ---- helpers

    def send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > 1_000_000:
            raise ValueError("request body too large")
        try:
            data = json.loads(self.rfile.read(length))
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data

    def serve_static(self, path: str, cache: str = "no-store") -> None:
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        candidate = (UI_DIR / rel).resolve()
        if UI_DIR.resolve() not in candidate.parents and candidate != UI_DIR.resolve():
            self.send_error(403)
            return
        if not candidate.is_file():
            self.send_error(404)
            return
        data = candidate.read_bytes()
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".svg": "image/svg+xml",
            ".png": "image/png",
            ".ico": "image/x-icon",
        }.get(candidate.suffix, "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(data)

    # ---- verbs

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        try:
            if parsed.path == "/api/state":
                self.send_json({"ok": True, "state": build_state()})
            elif parsed.path == "/api/meter":
                self.send_json({"ok": True, "meter": METERS.poll()})
            elif parsed.path == "/api/led":
                self.send_json({"ok": True, "led": vled.status()})
            elif parsed.path == "/api/mic":
                self.send_json({"ok": True, "mic": mic_view()})
            elif parsed.path.startswith("/api/"):
                self.send_json({"ok": False, "error": "unknown endpoint"}, 404)
            elif parsed.path in ("/favicon.ico", "/favicon.svg", "/apple-touch-icon.png"):
                files = {
                    "/favicon.ico": "/favicon.ico",
                    "/favicon.svg": "/favicon.svg",
                    "/apple-touch-icon.png": "/favicon-180.png",
                }
                self.serve_static(files[parsed.path], cache="public, max-age=86400")
            else:
                self.serve_static(parsed.path)
        except Exception as exc:  # noqa: BLE001
            self.send_json({"ok": False, "error": str(exc)}, 500)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        try:
            body = self.read_json()
            if parsed.path == "/api/use":
                profile = str(body.get("profile", ""))
                args = ["use", profile]
                mic = body.get("mic")
                if mic:
                    args += ["--mic", str(mic)]
                run_cli(*args)
                self.send_json({"ok": True, "state": build_state()})
            elif parsed.path == "/api/apply":
                name = str(body.get("name") or "voice-custom").strip().lower()
                if name in vcl.BUILTIN_PROFILES:
                    raise ValueError("built-in profiles are read-only; choose a new name like voice-custom")
                params = body.get("params")
                if not isinstance(params, dict):
                    raise ValueError("params must be an object")
                saved = vcl.save_profile(name, params)
                run_cli("use", name)
                self.send_json({"ok": True, "state": build_state(), "saved": saved})
            elif parsed.path == "/api/default":
                action = "on" if body.get("on") else "off"
                run_cli("default", action)
                self.send_json({"ok": True, "state": build_state()})
            elif parsed.path == "/api/delete":
                name = str(body.get("name", "")).strip().lower()
                vcl.delete_profile(name)
                state = read_state()
                if state.get("profile") == name:
                    run_cli("use", "voice-studio")
                self.send_json({"ok": True, "state": build_state()})
            elif parsed.path == "/api/led/use":
                preset = str(body.get("preset", "")).strip().lower()
                self.send_json({"ok": True, "led": vled.apply(preset)})
            elif parsed.path == "/api/mic/pattern":
                pattern = str(body.get("pattern", "")).strip().lower()
                self.send_json({"ok": True, "mic": mic_view(MIC.set_pattern(pattern))})
            elif parsed.path == "/api/mic/gain":
                raw_gain = body.get("gain")
                if isinstance(raw_gain, bool) or raw_gain is None:
                    raise ValueError("gain must be an integer from 0 to 100")
                try:
                    gain = int(raw_gain)
                except (TypeError, ValueError):
                    raise ValueError("gain must be an integer from 0 to 100") from None
                self.send_json({"ok": True, "mic": mic_view(MIC.set_gain(gain))})
            elif parsed.path == "/api/mic/mute":
                raw_muted = body.get("muted")
                if not isinstance(raw_muted, bool):
                    raise ValueError("muted must be true or false")
                if not raw_muted and sleep_is_on():
                    mic = sleep_wake()
                else:
                    mic = mic_view(MIC.set_mute(raw_muted))
                self.send_json({"ok": True, "mic": mic, "led": vled.status()})
            elif parsed.path == "/api/mic/sleep":
                raw_sleep = body.get("sleep")
                if not isinstance(raw_sleep, bool):
                    raise ValueError("sleep must be true or false")
                mic = sleep_enter() if raw_sleep else sleep_wake()
                self.send_json({"ok": True, "mic": mic, "led": vled.status()})
            else:
                self.send_json({"ok": False, "error": "unknown endpoint"}, 404)
        except Exception as exc:  # noqa: BLE001
            self.send_json({"ok": False, "error": str(exc)}, 400)


def main() -> int:
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    MIC.start()
    print(f"voicechain-ui listening on http://{HOST}:{PORT}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
