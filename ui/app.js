'use strict';

const $ = (sel) => document.querySelector(sel);
let state = null;
let params = null;
let dirty = false;

const BAND_TYPES = [
  ['bq_peaking', 'Peak'],
  ['bq_lowshelf', 'Low shelf'],
  ['bq_highshelf', 'High shelf'],
];

const clone = (obj) => JSON.parse(JSON.stringify(obj));

async function api(path, body) {
  const opts = body === undefined ? {} : {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  };
  const res = await fetch(path, opts);
  let data;
  try { data = await res.json(); } catch (err) { throw new Error('Unexpected response from server'); }
  if (!data.ok) throw new Error(data.error || 'Request failed');
  return data;
}

function h(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function setMsg(text, kind) {
  const msg = $('#msg');
  msg.textContent = text || '';
  msg.className = 'msg' + (kind ? ' ' + kind : '');
}

function touch() {
  dirty = true;
  setMsg('Unsaved changes', 'warn');
  $('#applyBtn').classList.add('attention');
}

/* ---------------------------------------------------------------- field builders */

function addSlider(parent, opts) {
  const { label, min, max, step, unit, value, onInput } = opts;
  const field = h('div', 'field');
  const top = h('div', 'field-top');
  top.appendChild(h('span', 'flabel fixed', label));

  const range = document.createElement('input');
  range.type = 'range';
  range.min = min;
  range.max = max;
  range.step = step;
  range.value = value;

  const val = h('span', 'fval');
  const num = document.createElement('input');
  num.type = 'number';
  num.min = min;
  num.max = max;
  num.step = step;
  num.value = Math.round(Number(value) * 1000) / 1000;
  val.appendChild(num);
  if (unit) val.appendChild(document.createTextNode(unit));

  const commit = (raw) => {
    let v = Number(raw);
    if (!Number.isFinite(v)) return;
    v = Math.min(Number(max), Math.max(Number(min), v));
    range.value = v;
    num.value = Math.round(v * 1000) / 1000;
    onInput(v);
  };
  range.addEventListener('input', () => {
    num.value = range.value;
    onInput(Number(range.value));
  });
  num.addEventListener('change', () => commit(num.value));

  top.appendChild(range);
  top.appendChild(val);
  field.appendChild(top);
  parent.appendChild(field);
  return field;
}

/* ---------------------------------------------------------------- sections */

function renderStatus() {
  const a = state.active;
  const pill = $('#statusPill');
  const activeProf = (state.profiles || []).find((p) => p.id === a.profile);
  const activeLabel = activeProf ? activeProf.name : a.profile;
  if (a.profile && a.source_present) {
    pill.textContent = 'Active · ' + activeLabel;
    pill.className = 'pill on';
  } else if (a.profile) {
    pill.textContent = 'Not running · ' + activeLabel;
    pill.className = 'pill warn';
  } else {
    pill.textContent = 'Idle';
    pill.className = 'pill';
  }
  const dev = (state.devices || []).find((d) => d.name === a.mic);
  $('#subtitle').textContent = a.mic ? (dev ? dev.desc : a.mic) : 'microphone control';
}

function renderProfiles() {
  const box = $('#profiles');
  box.innerHTML = '';
  for (const p of state.profiles) {
    const item = h('div', 'profile' + (state.active.profile === p.id ? ' active' : ''));
    const top = h('div', 'pname');
    top.appendChild(h('span', '', p.name));
    if (!p.builtin) {
      const del = h('button', 'del', '×');
      del.type = 'button';
      del.title = 'Delete profile';
      del.addEventListener('click', async (ev) => {
        ev.stopPropagation();
        if (!confirm(`Delete profile "${p.name}"?`)) return;
        try {
          const r = await api('/api/delete', { name: p.id });
          state = r.state;
          params = clone(state.params);
          dirty = false;
          setMsg(`Deleted ${p.name}`, '');
          render();
        } catch (err) {
          setMsg(err.message, 'err');
        }
      });
      top.appendChild(del);
    }
    item.appendChild(top);
    if (p.desc) item.appendChild(h('div', 'pdesc', p.desc));
    item.addEventListener('click', () => selectProfile(p.id));
    box.appendChild(item);
  }
}

function renderDevices() {
  const sel = $('#micSelect');
  sel.innerHTML = '';
  const devs = state.devices || [];
  sel.disabled = devs.length === 0;
  if (!devs.length) {
    const opt = document.createElement('option');
    opt.value = '';
    opt.textContent = 'No input devices found';
    sel.appendChild(opt);
  } else {
    let found = false;
    for (const d of devs) {
      const opt = document.createElement('option');
      opt.value = d.name;
      opt.textContent = (d.desc || d.name) + (d.is_default ? ' · default' : '');
      if (state.active.mic === d.name) { opt.selected = true; found = true; }
      sel.appendChild(opt);
    }
    if (!found) {
      const opt = document.createElement('option');
      opt.value = state.active.mic || '';
      opt.textContent = (state.active.mic || 'None') + ' (unavailable)';
      opt.selected = true;
      opt.disabled = true;
      sel.insertBefore(opt, sel.firstChild);
    }
  }
  const cb = $('#sysDefault');
  cb.checked = !!state.active.using_voicechain_default;
  cb.disabled = !state.active.source_present;
  $('#micHint').textContent = state.active.source_present
    ? (state.active.using_voicechain_default
        ? 'All apps using the system default input now get VoiceChain Mic.'
        : 'Pick "VoiceChain Mic" in apps, or enable the system default above.')
    : 'VoiceChain Mic is not active — choose a profile to start it.';
}

function renderEngine() {
  const seg = $('#engine');
  seg.innerHTML = '';
  for (const eng of state.engines) {
    const btn = h('button', params.engine === eng.id ? 'active' : '', eng.name);
    btn.type = 'button';
    btn.addEventListener('click', () => {
      if (params.engine === eng.id) return;
      params.engine = eng.id;
      touch();
      renderEngine();
      renderEngineParams();
    });
    seg.appendChild(btn);
  }
}

function renderEngineParams() {
  const box = $('#engineParams');
  box.innerHTML = '';
  if (params.engine === 'deepfilter') {
    const d = params.deepfilter;
    addSlider(box, {
      label: 'Attenuation limit', min: 0, max: 100, step: 1, unit: ' dB', value: d.attenuation_limit_db,
      onInput: (v) => { d.attenuation_limit_db = v; touch(); },
    });
    addSlider(box, {
      label: 'Min threshold', min: -15, max: 35, step: 1, unit: ' dB', value: d.min_threshold_db,
      onInput: (v) => { d.min_threshold_db = v; touch(); },
    });
    box.appendChild(h('p', 'hint', 'DeepFilterNet3 neural denoiser. Attenuation limit caps how much noise is removed (100 dB = unlimited). Adds about 25–40 ms of latency.'));
  } else if (params.engine === 'rnnoise') {
    const r = params.rnnoise;
    addSlider(box, {
      label: 'VAD threshold', min: 0, max: 99, step: 1, unit: ' %', value: r.vad_threshold_pct,
      onInput: (v) => { r.vad_threshold_pct = v; touch(); },
    });
    addSlider(box, {
      label: 'Grace period', min: 0, max: 1000, step: 10, unit: ' ms', value: r.vad_grace_ms,
      onInput: (v) => { r.vad_grace_ms = v; touch(); },
    });
    addSlider(box, {
      label: 'Retroactive grace', min: 0, max: 200, step: 5, unit: ' ms', value: r.vad_retro_ms,
      onInput: (v) => { r.vad_retro_ms = v; touch(); },
    });
    box.appendChild(h('p', 'hint', 'RNNoise voice-activity gate. Higher VAD threshold = stricter gating (more noise removed, higher risk of clipping soft speech).'));
  } else {
    box.appendChild(h('p', 'hint', 'Noise suppression is off. EQ, compressor and limiter below still apply if enabled.'));
  }
}

function buildBandRow(band, index) {
  const row = h('div', 'bandrow');

  const typeSel = document.createElement('select');
  for (const [value, label] of BAND_TYPES) {
    const opt = document.createElement('option');
    opt.value = value;
    opt.textContent = label;
    if (band.type === value) opt.selected = true;
    typeSel.appendChild(opt);
  }
  typeSel.addEventListener('change', () => { band.type = typeSel.value; touch(); });
  row.appendChild(typeSel);

  const freqWrap = h('div', 'freqwrap');
  const freq = document.createElement('input');
  freq.type = 'number';
  freq.className = 'freq';
  freq.min = 20;
  freq.max = 16000;
  freq.step = 10;
  freq.value = Math.round(Number(band.freq));
  freq.addEventListener('change', () => {
    let v = Number(freq.value);
    if (!Number.isFinite(v)) return;
    v = Math.min(16000, Math.max(20, v));
    freq.value = v;
    band.freq = v;
    touch();
  });
  freqWrap.appendChild(freq);
  freqWrap.appendChild(h('span', 'unit', 'Hz'));
  row.appendChild(freqWrap);

  const gainWrap = h('div', 'gainwrap');
  const gainRange = document.createElement('input');
  gainRange.type = 'range';
  gainRange.min = -12;
  gainRange.max = 12;
  gainRange.step = 0.5;
  gainRange.value = band.gain;
  const gainVal = h('span', 'gval', (band.gain > 0 ? '+' : '') + band.gain + ' dB');
  gainRange.addEventListener('input', () => {
    band.gain = Number(gainRange.value);
    gainVal.textContent = (band.gain > 0 ? '+' : '') + band.gain + ' dB';
    touch();
  });
  gainWrap.appendChild(gainRange);
  gainWrap.appendChild(gainVal);
  row.appendChild(gainWrap);

  const qWrap = h('div', 'qwrap');
  const qRange = document.createElement('input');
  qRange.type = 'range';
  qRange.min = 0.3;
  qRange.max = 4;
  qRange.step = 0.05;
  qRange.value = band.q;
  const qVal = h('span', 'gval', Number(band.q).toFixed(2));
  qRange.addEventListener('input', () => {
    band.q = Number(qRange.value);
    qVal.textContent = Number(band.q).toFixed(2);
    touch();
  });
  qWrap.appendChild(qRange);
  qWrap.appendChild(qVal);
  row.appendChild(qWrap);

  const rm = h('button', 'remove', '×');
  rm.type = 'button';
  rm.title = 'Remove band';
  rm.addEventListener('click', () => {
    params.eq.bands.splice(index, 1);
    touch();
    renderEq();
  });
  row.appendChild(rm);

  return row;
}

function renderEq() {
  const eq = params.eq;
  $('#eqEnabled').checked = eq.enabled;
  const body = $('#eqBody');
  body.innerHTML = '';
  body.classList.toggle('disabled', !eq.enabled);

  addSlider(body, {
    label: 'High-pass', min: 20, max: 300, step: 1, unit: ' Hz', value: eq.highpass_hz,
    onInput: (v) => { eq.highpass_hz = v; touch(); },
  });

  const head = h('div', 'bandhead');
  head.appendChild(h('span', 'unit', 'Band'));
  head.appendChild(h('span', 'unit', 'Frequency'));
  head.appendChild(h('span', 'unit', 'Gain'));
  head.appendChild(h('span', 'unit', 'Q'));
  head.appendChild(h('span', '', ''));
  body.appendChild(head);

  eq.bands.forEach((band, i) => body.appendChild(buildBandRow(band, i)));

  const foot = h('div', 'eqfoot');
  const add = h('button', 'btn', '+ Add band');
  add.type = 'button';
  add.addEventListener('click', () => {
    eq.bands.push({ type: 'bq_peaking', freq: 1000, gain: 0, q: 1 });
    touch();
    renderEq();
  });
  foot.appendChild(add);
  if (!eq.enabled) foot.appendChild(h('span', 'emptyhint', 'EQ is disabled — switch it on to edit the curve.'));
  body.appendChild(foot);
}

function renderComp() {
  const c = params.compressor;
  $('#compEnabled').checked = c.enabled;
  const body = $('#compBody');
  body.innerHTML = '';
  body.classList.toggle('disabled', !c.enabled);
  addSlider(body, {
    label: 'Threshold', min: -40, max: 0, step: 1, unit: ' dB', value: c.threshold_db,
    onInput: (v) => { c.threshold_db = v; touch(); },
  });
  addSlider(body, {
    label: 'Ratio', min: 1, max: 12, step: 0.5, unit: ' : 1', value: c.ratio,
    onInput: (v) => { c.ratio = v; touch(); },
  });
  addSlider(body, {
    label: 'Makeup gain', min: 0, max: 12, step: 0.5, unit: ' dB', value: c.makeup_db,
    onInput: (v) => { c.makeup_db = v; touch(); },
  });
  addSlider(body, {
    label: 'Attack', min: 1, max: 50, step: 1, unit: ' ms', value: c.attack_ms,
    onInput: (v) => { c.attack_ms = v; touch(); },
  });
  addSlider(body, {
    label: 'Release', min: 20, max: 500, step: 5, unit: ' ms', value: c.release_ms,
    onInput: (v) => { c.release_ms = v; touch(); },
  });
  addSlider(body, {
    label: 'Knee', min: 1, max: 10, step: 0.5, unit: ' dB', value: c.knee_db,
    onInput: (v) => { c.knee_db = v; touch(); },
  });
}

function renderLim() {
  const l = params.limiter;
  $('#limEnabled').checked = l.enabled;
  const body = $('#limBody');
  body.innerHTML = '';
  body.classList.toggle('disabled', !l.enabled);
  addSlider(body, {
    label: 'Limit', min: -6, max: 0, step: 0.5, unit: ' dB', value: l.limit_db,
    onInput: (v) => { l.limit_db = v; touch(); },
  });
  addSlider(body, {
    label: 'Release', min: 0.02, max: 1, step: 0.01, unit: ' s', value: l.release_s,
    onInput: (v) => { l.release_s = v; touch(); },
  });
}

function render() {
  renderStatus();
  renderProfiles();
  renderDevices();
  renderEngine();
  renderEngineParams();
  renderEq();
  renderComp();
  renderLim();
  renderMic();
}

/* ---------------------------------------------------------------- microphone */

let micGainDragging = false;

function renderMic() {
  const m = state.mic || { present: false, patterns: [], knob_modes: {} };
  const status = $('#micStatus');
  if (!m.present) {
    status.textContent = 'Not connected';
    status.className = 'pill small warn';
  } else if (m.sleeping) {
    status.textContent = 'Sleeping';
    status.className = 'pill small';
  } else if (m.muted) {
    status.textContent = 'Muted';
    status.className = 'pill small warn';
  } else {
    status.textContent = 'Connected';
    status.className = 'pill small on';
  }
  const muteBtn = $('#micMuteBtn');
  const sleepBtn = $('#micSleepBtn');
  if (muteBtn) {
    muteBtn.disabled = !m.present;
    muteBtn.textContent = m.muted ? 'Unmute' : 'Mute';
  }
  if (sleepBtn) {
    sleepBtn.disabled = !m.present;
    sleepBtn.textContent = m.sleeping ? 'Wake' : 'Sleep';
  }

  const box = $('#micPatterns');
  box.innerHTML = '';
  for (const p of (m.patterns || [])) {
    const btn = h('button', m.pattern === p.id ? 'active' : '');
    btn.type = 'button';
    btn.textContent = p.name;
    btn.disabled = !m.present;
    btn.addEventListener('click', () => setMicPattern(p.id));
    box.appendChild(btn);
  }

  const desc = $('#micPatternDesc');
  if (!m.present) {
    desc.textContent = 'QuadCast 2 S not detected on USB — connect it and make sure the udev rule is installed (see README).';
  } else {
    const p = (m.patterns || []).find((x) => x.id === m.pattern);
    desc.textContent = p ? p.desc : '';
  }

  const setStat = (id, text, barId, pct) => {
    $(id).textContent = text;
    if (barId) $(barId).style.width = Math.max(0, Math.min(100, pct)) + '%';
  };
  setStat('#micGain', m.present ? `${m.gain}%` : '—', '#micGainBar', m.present ? m.gain : 0);
  const gainRange = $('#micGainRange');
  if (gainRange) {
    gainRange.disabled = !m.present;
    if (!micGainDragging && m.present) gainRange.value = m.gain;
  }
  setStat('#micPlay', m.present ? `${m.playback_volume}%` : '—', '#micPlayBar', m.present ? m.playback_volume : 0);
  const mixPct = m.present ? Math.round(m.mix * 100 / 6) : 0;
  setStat('#micMix', m.present ? `${mixPct}%` : '—', '#micMixBar', mixPct);
  $('#micHp').textContent = m.present ? (m.high_pass ? 'On' : 'Off') : '—';

  const base = 'Front knob: press to cycle mic gain / headphone volume / monitor mix; hold 2 s to change the polar pattern.';
  const kn = m.present && m.knob_mode && m.knob_modes ? m.knob_modes[m.knob_mode] : null;
  $('#micKnobHint').textContent = kn ? `${base} Last adjusted: ${kn}.` : base;
}

async function setMicPattern(id) {
  try {
    const r = await api('/api/mic/pattern', { pattern: id });
    state.mic = r.mic;
    renderMic();
    const p = (r.mic.patterns || []).find((x) => x.id === id);
    if (p) setMsg(`Polar pattern: ${p.name}`, 'ok');
  } catch (err) {
    setMsg(err.message, 'err');
  }
}

async function micLoop() {
  try {
    const r = await api('/api/mic');
    if (JSON.stringify(r.mic) !== JSON.stringify(state.mic)) {
      state.mic = r.mic;
      renderMic();
    }
  } catch (err) { /* ignore */ }
  setTimeout(micLoop, 800);
}

/* ---------------------------------------------------------------- lighting */

let led = null;

function renderLed() {
  if (!led) return;
  const pill = $('#ledStatus');
  if (!led.available) {
    pill.textContent = 'Not installed'; pill.className = 'pill small warn';
  } else if (led.active === 'original') {
    pill.textContent = 'Original'; pill.className = 'pill small on';
  } else if (led.device_present && led.service_active) {
    pill.textContent = 'Connected'; pill.className = 'pill small on';
  } else if (led.device_present) {
    pill.textContent = 'Idle'; pill.className = 'pill small';
  } else {
    pill.textContent = 'Waiting for mic'; pill.className = 'pill small';
  }

  const box = $('#ledPresets');
  box.innerHTML = '';
  for (const preset of led.presets) {
    const btn = h('button', 'ledpreset' + (led.active === preset.id ? ' active' : ''));
    btn.type = 'button';
    const sw = h('div', 'swatch');
    const colors = (preset.colors && preset.colors.length) ? preset.colors : ['#000000'];
    sw.style.background = colors.length > 1 ? `linear-gradient(90deg, ${colors.join(', ')})` : colors[0];
    btn.appendChild(sw);
    btn.appendChild(h('div', 'lname', preset.name));
    btn.appendChild(h('div', 'ldesc', preset.desc));
    btn.addEventListener('click', () => selectLedPreset(preset.id));
    box.appendChild(btn);
  }

  const hint = $('#ledHint');
  if (!led.available) {
    hint.textContent = 'LED controller not installed — run ./install.sh to fetch quadcast2srgb and enable the lighting service.';
  } else if (!led.udev_rule_installed) {
    hint.textContent = 'udev rule 70-voicechain.rules is not installed, so your user cannot open the QuadCast 2 S controller. See README.';
  } else if (!led.device_present) {
    hint.textContent = 'No QuadCast 2 S controller on USB yet. Pick a preset — it applies as soon as the mic is plugged in.';
  } else if (led.active === 'original') {
    hint.textContent = 'Original lighting — the microphone\'s built-in effects, VU meter and mute/pattern display. The software LED service is off; pick a preset to override it.';
  } else if (!led.service_active) {
    hint.textContent = 'Pick a preset to start the LED service.';
  } else {
    const act = led.presets.find((p) => p.id === led.active);
    hint.textContent = act ? `Active: ${act.name}` : 'Pick a preset below.';
  }
}

async function refreshLed(force) {
  try {
    const r = await api('/api/led');
    const next = JSON.stringify(r.led);
    if (force || next !== JSON.stringify(led)) {
      led = r.led;
      renderLed();
    }
  } catch (err) { /* ignore */ }
}

async function selectLedPreset(id) {
  try {
    const r = await api('/api/led/use', { preset: id });
    led = r.led;
    renderLed();
    const preset = led.presets.find((p) => p.id === id);
    if (preset) setMsg(`Lighting: ${preset.name}`, 'ok');
  } catch (err) {
    setMsg(err.message, 'err');
  }
}

/* ---------------------------------------------------------------- actions */

async function selectProfile(name) {
  if (dirty && !confirm('Discard unsaved changes?')) return;
  try {
    const r = await api('/api/use', { profile: name });
    state = r.state;
    params = clone(state.params);
    dirty = false;
    $('#applyBtn').classList.remove('attention');
    const prof = state.profiles.find((p) => p.id === name);
    $('#saveName').value = prof && !prof.builtin ? name : 'voice-custom';
    setMsg('');
    render();
  } catch (err) {
    setMsg(err.message, 'err');
  }
}

async function applyProfile() {
  const name = ($('#saveName').value || 'voice-custom').trim().toLowerCase();
  if (!/^[a-z0-9][a-z0-9_-]{1,31}$/.test(name)) {
    setMsg('Name must be 2–32 chars: lowercase letters, digits, - or _', 'err');
    return;
  }
  const btn = $('#applyBtn');
  btn.disabled = true;
  setMsg('Applying…', '');
  try {
    const r = await api('/api/apply', { name, params });
    state = r.state;
    params = clone(state.params);
    dirty = false;
    btn.classList.remove('attention');
    $('#saveName').value = name;
    setMsg(`Saved and applied as ${name}`, 'ok');
    render();
  } catch (err) {
    setMsg(err.message, 'err');
  } finally {
    btn.disabled = false;
  }
}

async function resetParams() {
  try {
    const r = await api('/api/state');
    state = r.state;
    params = clone(state.params);
    dirty = false;
    $('#applyBtn').classList.remove('attention');
    setMsg('');
    render();
  } catch (err) {
    setMsg(err.message, 'err');
  }
}

/* ---------------------------------------------------------------- meters */

function paintMeter(id, db) {
  const bar = document.getElementById(id + 'Bar');
  const val = document.getElementById(id + 'Db');
  if (db === null || db === undefined) {
    bar.style.width = '0%';
    val.textContent = '—';
    return;
  }
  const pct = Math.max(0, Math.min(100, ((db + 60) / 60) * 100));
  bar.style.width = pct + '%';
  val.textContent = db <= -89 ? '−∞ dB' : db.toFixed(1) + ' dB';
}

async function meterLoop() {
  try {
    const j = await api('/api/meter');
    paintMeter('in', j.meter.in_db);
    paintMeter('out', j.meter.out_db);
  } catch (err) { /* ignore meter failures */ }
  setTimeout(meterLoop, 250);
}

async function refreshLight() {
  try {
    const r = await api('/api/state');
    const next = r.state;
    const changed =
      next.active.profile !== state.active.profile ||
      next.active.mic !== state.active.mic ||
      next.active.source_present !== state.active.source_present ||
      next.active.using_voicechain_default !== state.active.using_voicechain_default ||
      next.profiles.length !== state.profiles.length ||
      next.devices.length !== state.devices.length;
    if (changed) {
      state = next;
      if (!dirty) params = clone(next.params);
      render();
    }
  } catch (err) { /* ignore */ }
  refreshLed();
}

/* ---------------------------------------------------------------- boot */

function wire() {
  $('#micMuteBtn').addEventListener('click', async () => {
    const muted = !(state.mic && state.mic.muted);
    try {
      const r = await api('/api/mic/mute', { muted });
      state.mic = r.mic;
      if (r.led) { led = r.led; renderLed(); }
      renderMic();
      setMsg(muted ? 'Microphone muted' : 'Microphone live', 'ok');
    } catch (err) {
      setMsg(err.message, 'err');
    }
  });
  $('#micSleepBtn').addEventListener('click', async () => {
    const sleepOn = !(state.mic && state.mic.sleeping);
    try {
      const r = await api('/api/mic/sleep', { sleep: sleepOn });
      state.mic = r.mic;
      if (r.led) { led = r.led; renderLed(); }
      renderMic();
      setMsg(sleepOn ? 'Microphone asleep (muted, ring off)' : 'Microphone awake', 'ok');
    } catch (err) {
      setMsg(err.message, 'err');
    }
  });
  const gainRange = $('#micGainRange');
  gainRange.addEventListener('input', () => {
    micGainDragging = true;
    $('#micGain').textContent = `${gainRange.value}%`;
    $('#micGainBar').style.width = `${gainRange.value}%`;
  });
  gainRange.addEventListener('change', async () => {
    const value = Number(gainRange.value);
    try {
      const r = await api('/api/mic/gain', { gain: value });
      state.mic = r.mic;
      micGainDragging = false;
      renderMic();
      setMsg(`Mic gain: ${value}%`, 'ok');
    } catch (err) {
      micGainDragging = false;
      renderMic();
      setMsg(err.message, 'err');
    }
  });
  $('#eqEnabled').addEventListener('change', (ev) => {
    params.eq.enabled = ev.target.checked;
    touch();
    renderEq();
  });
  $('#compEnabled').addEventListener('change', (ev) => {
    params.compressor.enabled = ev.target.checked;
    touch();
    renderComp();
  });
  $('#limEnabled').addEventListener('change', (ev) => {
    params.limiter.enabled = ev.target.checked;
    touch();
    renderLim();
  });
  $('#micSelect').addEventListener('change', async (ev) => {
    const mic = ev.target.value;
    const profile = state.active.profile || (state.profiles[0] && state.profiles[0].id);
    if (!mic || !profile) return;
    try {
      const r = await api('/api/use', { profile, mic });
      state = r.state;
      if (!dirty) params = clone(state.params);
      render();
      setMsg('Microphone bound', 'ok');
    } catch (err) {
      setMsg(err.message, 'err');
      renderDevices();
    }
  });
  $('#sysDefault').addEventListener('change', async (ev) => {
    try {
      const r = await api('/api/default', { on: ev.target.checked });
      state = r.state;
      render();
      setMsg(ev.target.checked ? 'VoiceChain is now the system default input' : 'System default input restored', 'ok');
    } catch (err) {
      setMsg(err.message, 'err');
      renderDevices();
    }
  });
  $('#applyBtn').addEventListener('click', applyProfile);
  $('#resetBtn').addEventListener('click', resetParams);
}

async function boot() {
  wire();
  try {
    const r = await api('/api/state');
    state = r.state;
    params = clone(state.params);
    dirty = false;
    render();
    refreshLed(true);
    micLoop();
    meterLoop();
    setInterval(refreshLight, 4000);
  } catch (err) {
    setMsg(err.message, 'err');
    setTimeout(boot, 1500);
  }
}

boot();
