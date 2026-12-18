"""VoiceChain LED module - HyperX QuadCast 2 S lighting presets.

Thin, stdlib-only manager around the quadcast2srgb binary
(https://github.com/MuffinMario/quadcast2Srgb, MIT), fetched by
scripts/fetch-led.sh into led/bin.  Presets live in led/presets/*.toml; the
chosen one is copied to ~/.config/voicechain/led-active.toml and served by the
voicechain-led.service user unit.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LED_DIR = ROOT / "led"
PRESET_DIR = LED_DIR / "presets"
CONFIG_DIR = Path.home() / ".config" / "voicechain"
ACTIVE = CONFIG_DIR / "led-active.toml"
UNIT_FILE = Path.home() / ".config" / "systemd" / "user" / "voicechain-led.service"
LOCAL_BIN = Path.home() / ".local" / "bin" / "qc2srgb"
SERVICE = "voicechain-led.service"
LEGACY_SERVICE = "quadcast2srgb.service"
UDEV_RULES = (
    Path("/etc/udev/rules.d/70-voicechain.rules"),
    Path("/usr/lib/udev/rules.d/70-voicechain.rules"),
    Path("/etc/udev/rules.d/99-quadcast2srgb.rules"),  # legacy rule name (installed before the rename)
    Path("/usr/lib/udev/rules.d/99-quadcast2srgb.rules"),
)

PRESETS: list[dict] = [
    {
        "id": "original",
        "name": "Original",
        "desc": "Microphone's built-in lighting, VU meter and mute/pattern display (no software control)",
        "colors": ["#1e5fd1", "#7a3fd6", "#e0469a", "#f2a541", "#2ec4b6"],
        "file": None,
    },
    {
        "id": "synthwave",
        "name": "Synthwave Drift",
        "desc": "Bright drift through neon violet, magenta, hot pink and electric blue",
        "colors": ["#7a2cff", "#ff2bd6", "#ff4f9a", "#3a6bff"],
        "file": "synthwave.toml",
    },
    {
        "id": "pulse",
        "name": "Slow Breath",
        "desc": "Vivid magenta-violet breathing in and out",
        "colors": ["#e02bff"],
        "file": "pulse.toml",
    },
    {
        "id": "aurora",
        "name": "Aurora",
        "desc": "Bright drift through teal, cyan, violet and green",
        "colors": ["#00e6b8", "#00b3ff", "#7c5cff", "#2effa8"],
        "file": "aurora.toml",
    },
    {
        "id": "ember",
        "name": "Ember",
        "desc": "Bright drift through orange, amber, gold and crimson",
        "colors": ["#ff3d1f", "#ff9a1f", "#ffc24a", "#d61f5c"],
        "file": "ember.toml",
    },
    {
        "id": "ice",
        "name": "Ice",
        "desc": "Bright drift through cyan, ice blue and electric blue",
        "colors": ["#00e5ff", "#4aa8ff", "#b3ecff", "#2f6bff"],
        "file": "ice.toml",
    },
    {
        "id": "indigo",
        "name": "Indigo",
        "desc": "Bright drift through indigo, electric blue and violet",
        "colors": ["#6a3cff", "#2f6bff", "#9d4dff"],
        "file": "indigo.toml",
    },
    {
        "id": "off",
        "name": "Off",
        "desc": "All LEDs dark",
        "colors": ["#000000"],
        "file": "off.toml",
    },
]


def _env() -> dict:
    env = os.environ.copy()
    if not env.get("XDG_RUNTIME_DIR"):
        candidate = f"/run/user/{os.getuid()}"
        if os.path.isdir(candidate):
            env["XDG_RUNTIME_DIR"] = candidate
    return env


def _run(cmd: list[str], timeout: int = 20) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, env=_env(), timeout=timeout)


def _preset(preset_id: str) -> dict:
    for preset in PRESETS:
        if preset["id"] == preset_id:
            return preset
    raise ValueError(f"unknown LED preset: {preset_id!r}")


def presets() -> list[dict]:
    return [
        {"id": p["id"], "name": p["name"], "desc": p["desc"], "colors": list(p["colors"])}
        for p in PRESETS
    ]


def device_present() -> bool:
    """True when the QuadCast 2 S LED controller (03f0:02b5) is on the USB bus."""
    base = Path("/sys/bus/usb/devices")
    try:
        entries = list(base.iterdir())
    except OSError:
        return False
    for dev in entries:
        try:
            vendor = (dev / "idVendor").read_text().strip()
            product = (dev / "idProduct").read_text().strip()
        except OSError:
            continue
        if vendor == "03f0" and product == "02b5":
            return True
    return False


def _installed() -> bool:
    return UNIT_FILE.is_file() and LOCAL_BIN.exists() and (LED_DIR / "bin" / "qc2srgb").is_file()


def _service_active(name: str) -> bool:
    try:
        result = _run(["systemctl", "--user", "is-active", name], timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    return result.stdout.strip() == "active"


def active_preset_id() -> str | None:
    # No active config = software LED control released -> the microphone runs
    # its own (Original) lighting.
    if not ACTIVE.is_file():
        return "original" if _installed() else None
    try:
        text = ACTIVE.read_text()
    except OSError:
        return None
    for preset in PRESETS:
        if not preset["file"]:
            continue
        path = PRESET_DIR / preset["file"]
        try:
            if path.read_text() == text:
                return preset["id"]
        except OSError:
            continue
    return "custom"


def udev_rule_installed() -> bool:
    return any(path.is_file() for path in UDEV_RULES)


def status() -> dict:
    installed = _installed()
    return {
        "available": installed,
        "installed": installed,
        "binary": str(LOCAL_BIN.resolve()) if LOCAL_BIN.exists() else None,
        "presets": presets(),
        "active": active_preset_id(),
        "service_active": _service_active(SERVICE) if installed else False,
        "device_present": device_present(),
        "udev_rule_installed": udev_rule_installed(),
        "legacy_service_active": _service_active(LEGACY_SERVICE),
    }


def apply(preset_id: str) -> dict:
    """Apply an LED preset: Original releases the controller, others restart the service."""
    preset = _preset(preset_id)
    if not _installed():
        raise RuntimeError(
            "LED controller is not installed; run ./install.sh (it fetches quadcast2srgb) "
            "or check that voicechain-led.service and ~/.local/bin/qc2srgb exist"
        )

    if preset["id"] == "original":
        # Release hidraw: qc2srgb resends frames continuously, so once it stops
        # the firmware falls back to its own lighting (rainbow, VU meter, mute
        # and polar-pattern display).  Disable so it stays released on reboot.
        if ACTIVE.exists() or ACTIVE.is_symlink():
            ACTIVE.unlink()
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        result = _run(["systemctl", "--user", "disable", "--now", SERVICE], timeout=20)
        if result.returncode != 0 and _service_active(SERVICE):
            detail = (result.stderr or result.stdout).strip()
            raise RuntimeError(f"could not stop {SERVICE}: {detail}")
        time.sleep(0.2)
        return status()

    source = PRESET_DIR / preset["file"]
    if not source.is_file():
        raise FileNotFoundError(f"preset file missing: {source}")

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = ACTIVE.with_suffix(".toml.tmp")
    tmp.write_text(source.read_text())
    os.replace(tmp, ACTIVE)

    enabled = _run(["systemctl", "--user", "enable", SERVICE])
    if enabled.returncode != 0:
        detail = (enabled.stderr or enabled.stdout).strip()
        raise RuntimeError(f"could not enable {SERVICE}: {detail}")
    restarted = _run(["systemctl", "--user", "restart", SERVICE])
    if restarted.returncode != 0:
        detail = (restarted.stderr or restarted.stdout).strip()
        raise RuntimeError(f"could not restart {SERVICE}: {detail}")
    time.sleep(0.3)
    return status()
