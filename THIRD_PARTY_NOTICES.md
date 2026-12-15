# Third-party components

VoiceChain's own source (`voicechain`, `voicechain_lib.py`, `voicechain_ui.py`,
`ui/`, `profiles/`, `scripts/`, `systemd/`, `desktop/`, `docs/`) is MIT-licensed —
see [LICENSE](LICENSE).

The DSP plugins it loads are third-party and are **not redistributed** in this
repository. `scripts/fetch-plugins.sh` and `scripts/fetch-deepfilter.sh` download
them into `lib/` at install time; they remain under their own licenses:

| component | used for | license | upstream |
| --- | --- | --- | --- |
| DeepFilterNet LADSPA plugin v0.5.6 (`libdeep_filter_ladspa.so`) | DeepFilterNet3 noise suppression (`voice-studio`) | MIT OR Apache-2.0 (dual) | [Rikorose/DeepFilterNet](https://github.com/Rikorose/DeepFilterNet) |
| noise-suppression-for-voice v1.22 LADSPA plugin (`librnnoise_ladspa.so`) | RNNoise noise suppression (`voice-clean`, `voice-broadcast`) | GPL-3.0-or-later (RNNoise itself: BSD-3-Clause) | [werman/noise-suppression-for-voice](https://github.com/werman/noise-suppression-for-voice) / [xiph/rnnoise](https://github.com/xiph/rnnoise) |
| SWH LADSPA plugins 0.4.17 (`sc4m_1916.so`, `fast_lookahead_limiter_1913.so`, `gate_1410.so`) | compressor, look-ahead limiter, gate | GPL-2.0-or-later (some parts LGPL-2.1) | Steve Harris, [swh-plugins](http://plugin.org.uk/) (Ubuntu package `swh-plugins`) |
| PipeWire (`param_eq` builtin, `filter-chain` host) | EQ and hosting the filter graph | MIT | [pipewire.org](https://pipewire.org/) — runtime dependency, not bundled |

If you redistribute a bundle that includes these downloaded binaries, keep their
license texts and source offers with it. `swh-plugins` source is in the Ubuntu
archive (`apt-get source swh-plugins`); the other sources are the upstream
repositories above.
