"""VoiceChain profile model + PipeWire filter-chain renderer (stdlib only).

A profile is a JSON document with the processing parameters.  `render_config`
turns one into the PipeWire filter-chain drop-in for the user filter-chain
service.  Used by the `voicechain` CLI and the `voicechain-ui` web server.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROFILE_DIR = ROOT / "profiles"
LIB_DIR = ROOT / "lib"
STATE_FILE = ROOT / ".state.json"

BUILTIN_PROFILES = ("voice-studio", "voice-clean", "voice-broadcast", "voice-bypass")
DEFAULT_BANDS = [
    {"type": "bq_peaking", "freq": 250.0, "gain": -2.0, "q": 0.9},
    {"type": "bq_peaking", "freq": 3500.0, "gain": 2.5, "q": 1.0},
    {"type": "bq_highshelf", "freq": 9000.0, "gain": 1.5, "q": 0.707},
]
DEFAULT_COMPRESSOR = {
    "enabled": True,
    "attack_ms": 8,
    "release_ms": 140,
    "threshold_db": -20,
    "ratio": 3,
    "knee_db": 4,
    "makeup_db": 6.0,
}
DEFAULT_LIMITER = {"enabled": True, "limit_db": -1, "release_s": 0.15}
DEFAULT_DEEPFILTER = {
    "attenuation_limit_db": 100,
    "min_threshold_db": -15,
    "max_erb_threshold_db": 35,
    "max_df_threshold_db": 35,
}
DEFAULT_RNNOISE = {"vad_threshold_pct": 60, "vad_grace_ms": 300, "vad_retro_ms": 50}


def default_params() -> dict:
    return {
        "desc": "Custom voice profile",
        "engine": "deepfilter",
        "deepfilter": dict(DEFAULT_DEEPFILTER),
        "rnnoise": dict(DEFAULT_RNNOISE),
        "eq": {"enabled": True, "highpass_hz": 80.0, "bands": [dict(b) for b in DEFAULT_BANDS]},
        "compressor": dict(DEFAULT_COMPRESSOR),
        "limiter": dict(DEFAULT_LIMITER),
    }


def normalize(params: dict) -> dict:
    """Fill in missing sections with defaults and coerce numeric types."""
    base = default_params()
    if not isinstance(params, dict):
        raise ValueError("profile must be a JSON object")
    engine = params.get("engine", base["engine"])
    if engine not in ("deepfilter", "rnnoise", "bypass"):
        raise ValueError("engine must be deepfilter, rnnoise or bypass")
    base["engine"] = engine
    base["desc"] = str(params.get("desc") or base["desc"])[:200]

    for section in ("deepfilter", "rnnoise"):
        for key, value in base[section].items():
            base[section][key] = float((params.get(section) or {}).get(key, value))

    eq_in = params.get("eq") or {}
    base["eq"]["enabled"] = bool(eq_in.get("enabled", True))
    base["eq"]["highpass_hz"] = float(eq_in.get("highpass_hz", 80.0))
    bands = eq_in.get("bands")
    if isinstance(bands, list):
        cleaned = []
        for band_in in bands[:8]:
            if not isinstance(band_in, dict):
                continue
            btype = band_in.get("type", "bq_peaking")
            if btype not in ("bq_peaking", "bq_lowshelf", "bq_highshelf"):
                btype = "bq_peaking"
            cleaned.append(
                {
                    "type": btype,
                    "freq": float(band_in.get("freq", 1000.0)),
                    "gain": float(band_in.get("gain", 0.0)),
                    "q": float(band_in.get("q", 1.0)),
                }
            )
        base["eq"]["bands"] = cleaned

    comp_in = params.get("compressor") or {}
    for key, value in base["compressor"].items():
        if key == "enabled":
            base["compressor"][key] = bool(comp_in.get(key, value))
        else:
            base["compressor"][key] = float(comp_in.get(key, value))
    lim_in = params.get("limiter") or {}
    for key, value in base["limiter"].items():
        if key == "enabled":
            base["limiter"][key] = bool(lim_in.get(key, value))
        else:
            base["limiter"][key] = float(lim_in.get(key, value))
    return base


def _num(value: float) -> str:
    text = f"{float(value):.6g}"
    return text


def _profile_name_ok(name: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,31}", name))


def list_profiles() -> list[dict]:
    out = []
    for path in sorted(PROFILE_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text())
            label = data.get("label")
            out.append(
                {
                    "id": path.stem,
                    "name": str(label) if isinstance(label, str) and label.strip() else path.stem,
                    "desc": str(data.get("desc", "")),
                    "builtin": path.stem in BUILTIN_PROFILES,
                }
            )
        except (json.JSONDecodeError, OSError):
            continue
    return out


def profile_extras(name: str) -> dict:
    """Raw profile JSON extras that are not DSP parameters (label, hardware defaults)."""
    path = PROFILE_DIR / f"{name}.json"
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def load_profile(name: str) -> dict:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,31}", name):
        raise ValueError(f"invalid profile name: {name!r}")
    path = PROFILE_DIR / f"{name}.json"
    if not path.is_file():
        raise FileNotFoundError(f"unknown profile: {name}")
    return normalize(json.loads(path.read_text()))


def save_profile(name: str, params: dict) -> dict:
    if not _profile_name_ok(name):
        raise ValueError("profile name must be 2-32 chars: lowercase letters, digits, - or _")
    path = PROFILE_DIR / f"{name}.json"
    data = normalize(params)
    # Keep metadata that is not part of the DSP parameter schema when a
    # profile is re-saved from the UI (display label, hardware defaults).
    existing = profile_extras(name)
    label = existing.get("label")
    if isinstance(label, str) and label.strip():
        data["label"] = label.strip()[:60]
    hardware = existing.get("hardware")
    if isinstance(hardware, dict):
        data["hardware"] = hardware
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    tmp.replace(path)
    return data


def delete_profile(name: str) -> None:
    if name in BUILTIN_PROFILES:
        raise ValueError("built-in profiles cannot be deleted")
    path = PROFILE_DIR / f"{name}.json"
    if path.exists():
        path.unlink()


def _indent(text: str, spaces: int) -> str:
    pad = " " * spaces
    return "\n".join(pad + line if line else line for line in text.splitlines())


def render_config(params: dict, lib_dir: Path | str = LIB_DIR, target: str = "@TARGET@") -> str:
    """Render one profile into the PipeWire filter-chain drop-in text."""
    p = normalize(params)
    lib = str(lib_dir)

    node_blocks: list[str] = []  # each: (name, in_port_name, out_port_name, text)
    chain: list[tuple[str, str, str]] = []

    def add_node(name: str, in_port: str, out_port: str, body: str) -> None:
        node_blocks.append(body)
        chain.append((name, in_port, out_port))

    if p["engine"] == "deepfilter":
        df = p["deepfilter"]
        add_node(
            "dfn",
            "Audio In",
            "Audio Out",
            "\n".join(
                [
                    "{",
                    "    type   = ladspa",
                    "    name   = dfn",
                    f'    plugin = "{lib}/libdeep_filter_ladspa.so"',
                    "    label  = deep_filter_mono",
                    "    control = {",
                    f'        "Attenuation Limit (dB)"           = {_num(df["attenuation_limit_db"])}',
                    f'        "Min processing threshold (dB)"    = {_num(df["min_threshold_db"])}',
                    f'        "Max ERB processing threshold (dB)" = {_num(df["max_erb_threshold_db"])}',
                    f'        "Max DF processing threshold (dB)"  = {_num(df["max_df_threshold_db"])}',
                    "    }",
                    "}",
                ]
            ),
        )
    elif p["engine"] == "rnnoise":
        rn = p["rnnoise"]
        add_node(
            "rnnoise",
            "Input",
            "Output",
            "\n".join(
                [
                    "{",
                    "    type   = ladspa",
                    "    name   = rnnoise",
                    f'    plugin = "{lib}/librnnoise_ladspa.so"',
                    "    label  = noise_suppressor_mono",
                    "    control = {",
                    f'        "VAD Threshold (%)"          = {_num(rn["vad_threshold_pct"])}',
                    f'        "VAD Grace Period (ms)"      = {_num(rn["vad_grace_ms"])}',
                    f'        "Retroactive VAD Grace (ms)" = {_num(rn["vad_retro_ms"])}',
                    '        "Dry Mix"                    = 0.0',
                    "    }",
                    "}",
                ]
            ),
        )

    if p["eq"]["enabled"] and (p["eq"]["bands"] or p["eq"]["highpass_hz"] > 0):
        filters = []
        if p["eq"]["highpass_hz"] > 0:
            filters.append(
                f'{{ type = bq_highpass freq = {_num(p["eq"]["highpass_hz"])} q = 0.707 }}'
            )
        for band in p["eq"]["bands"]:
            filters.append(
                "{ type = %s freq = %s gain = %s q = %s }"
                % (band["type"], _num(band["freq"]), _num(band["gain"]), _num(band["q"]))
            )
        filter_lines = "\n".join(f"            {line}" for line in filters)
        add_node(
            "eq",
            "In 1",
            "Out 1",
            "\n".join(
                [
                    "{",
                    "    type   = builtin",
                    "    name   = eq",
                    "    label  = param_eq",
                    "    config = {",
                    "        filters = [",
                    filter_lines,
                    "        ]",
                    "    }",
                    "}",
                ]
            ),
        )

    if p["compressor"]["enabled"]:
        c = p["compressor"]
        add_node(
            "comp",
            "Input",
            "Output",
            "\n".join(
                [
                    "{",
                    "    type   = ladspa",
                    "    name   = comp",
                    f'    plugin = "{lib}/sc4m_1916.so"',
                    "    label  = sc4m",
                    "    control = {",
                    f'        "Attack time (ms)"     = {_num(c["attack_ms"])}',
                    f'        "Release time (ms)"    = {_num(c["release_ms"])}',
                    f'        "Threshold level (dB)" = {_num(c["threshold_db"])}',
                    f'        "Ratio (1:n)"          = {_num(c["ratio"])}',
                    f'        "Knee radius (dB)"     = {_num(c["knee_db"])}',
                    f'        "Makeup gain (dB)"     = {_num(c["makeup_db"])}',
                    "    }",
                    "}",
                ]
            ),
        )

    if p["limiter"]["enabled"]:
        lim = p["limiter"]
        add_node(
            "limiter",
            "Input 1",
            "Output 1",
            "\n".join(
                [
                    "{",
                    "    type   = ladspa",
                    "    name   = limiter",
                    f'    plugin = "{lib}/fast_lookahead_limiter_1913.so"',
                    "    label  = fastLookaheadLimiter",
                    "    control = {",
                    '        "Input gain (dB)"  = 0',
                    f'        "Limit (dB)"       = {_num(lim["limit_db"])}',
                    f'        "Release time (s)" = {_num(lim["release_s"])}',
                    "    }",
                    "}",
                ]
            ),
        )

    if not chain:
        add_node(
            "passthrough",
            "In",
            "Out",
            "\n".join(["{", "    type  = builtin", "    name  = passthrough", "    label = copy", "}"]),
        )

    links = []
    for i in range(len(chain) - 1):
        out_node, _, out_port = chain[i]
        in_node, in_port, _ = chain[i + 1]
        links.append(f'{{ output = "{out_node}:{out_port}" input = "{in_node}:{in_port}" }}')
    links_block = "\n".join(f"                    {line}" for line in links)
    inputs_block = f'                inputs  = [ "{chain[0][0]}:{chain[0][1]}" ]'
    outputs_block = f'                outputs = [ "{chain[-1][0]}:{chain[-1][2]}" ]'

    nodes_text = "\n".join(_indent(block, 20) for block in node_blocks)

    return f"""# VoiceChain generated config - profile: {p['desc']}
context.modules = [
    {{ name = libpipewire-module-filter-chain
        flags = [ nofail ]
        args = {{
            node.description = "VoiceChain Mic"
            media.name       = "VoiceChain Mic"
            audio.rate       = 48000
            filter.graph = {{
                nodes = [
{nodes_text}
                ]
                links = [
{links_block}
                ]
{inputs_block}
{outputs_block}
            }}
            capture.props = {{
                node.name      = "capture.voicechain"
                node.passive   = true
                audio.channels = 1
                audio.position = [ MONO ]
                target.object  = "{target}"
            }}
            playback.props = {{
                node.name        = "voicechain_source"
                node.description = "VoiceChain Mic"
                media.class      = Audio/Source
                audio.channels   = 1
                audio.position   = [ MONO ]
            }}
        }}
    }}
]
"""
