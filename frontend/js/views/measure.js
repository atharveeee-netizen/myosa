/**
 * Live Measurement / Runner view rendering and execution.
 */

import { apiRequest, ensureSession } from '../api.js';
import { showBanner, state } from '../state.js';
import { GATE_META, STRINGS } from '../strings.js';

function buildCurvePath(points) {
  if (!points || points.length === 0) return '';
  return points.map((pt, i) => `${i === 0 ? 'M' : 'L'} ${pt[0].toFixed(1)} ${pt[1].toFixed(1)}`).join(' ');
}

export function renderWaveformFromFrames(trial, frames) {
  if (!frames || frames.length === 0) return;
  const tOrigin = frames[0].timestamp_us;
  const t0 = trial.t0_s || 0;
  const darkFrames = frames.filter((f) => (f.flags & 0x01) === 0);
  const darkMean = { r: 0, g: 0, b: 0, c: 0 };
  if (darkFrames.length > 0) {
    for (const ch of ['r', 'g', 'b', 'c']) {
      darkMean[ch] = darkFrames.reduce((a, f) => a + f[ch], 0) / darkFrames.length;
    }
  }
  const baseFrames = frames.filter((f) => (f.flags & 0x01) !== 0 && ((f.timestamp_us - tOrigin) * 1e-6) < 2.0);
  const recFrames = frames.filter((f) => (f.flags & 0x01) !== 0 && ((f.timestamp_us - tOrigin) * 1e-6) >= t0);
  if (baseFrames.length === 0 || recFrames.length < 4) return;

  const pkLower = (trial.primary_channel || 'C').toLowerCase();
  const styles = {
    r: { stroke: '#5F5E5F', width: '1.4', dash: '' },
    g: { stroke: '#77767B', width: '1.4', dash: '5 3' },
    b: { stroke: '#919095', width: '1.4', dash: '2 2' },
    c: { stroke: '#77767B', width: '1.4', dash: '6 2' },
  };
  styles[pkLower] = { stroke: '#000000', width: '2.5', dash: '' };

  for (const ch of ['r', 'g', 'b', 'c']) {
    const iBase = baseFrames.reduce((a, f) => a + (f[ch] - darkMean[ch]), 0) / baseFrames.length;
    const iRel = recFrames.slice(0, 2).reduce((a, f) => a + (f[ch] - darkMean[ch]), 0) / Math.min(2, recFrames.length);
    const denom = Math.abs(iRel - iBase) > 1 ? (iRel - iBase) : 1;
    const pts = [];
    for (let i = 0; i < recFrames.length; i += 3) {
      const dt = ((recFrames[i].timestamp_us - tOrigin) * 1e-6) - t0;
      if (dt < 0 || dt > 10.0) continue;
      const nVal = ((recFrames[i][ch] - darkMean[ch]) - iBase) / denom;
      pts.push([48 + (dt / 10.0) * 612, 190 - Math.max(-0.08, Math.min(1.12, nVal)) * 170]);
    }
    const pathEl = document.getElementById(`curve-${ch}`);
    if (!pathEl) continue;
    pathEl.setAttribute('d', buildCurvePath(pts));
    pathEl.setAttribute('stroke', styles[ch].stroke);
    pathEl.setAttribute('stroke-width', styles[ch].width);
    if (styles[ch].dash) pathEl.setAttribute('stroke-dasharray', styles[ch].dash);
    else pathEl.removeAttribute('stroke-dasharray');
  }

  const legendEl = document.getElementById('waveform-legend');
  if (legendEl) {
    const secList = ['C', 'R', 'G', 'B'].filter((c) => c !== pkLower.toUpperCase());
    legendEl.replaceChildren();
    const mkLegendItem = (text, primary) => {
      const wrap = document.createElement('span');
      wrap.className = primary ? 'inline-flex items-center gap-1.5' : 'inline-flex items-center gap-1.5 text-light-on-surface-variant';
      const swatch = document.createElement('span');
      swatch.className = primary ? 'inline-block w-4 h-0.5 bg-light-primary' : 'inline-block w-4 border-t border-light-on-surface-variant';
      const lbl = document.createElement('span');
      lbl.textContent = text;
      wrap.append(swatch, lbl);
      return wrap;
    };
    legendEl.append(mkLegendItem(`${pkLower.toUpperCase()} (Primary)`, true));
    secList.forEach((c) => legendEl.append(mkLegendItem(c, false)));
  }

  const lineEl = document.getElementById('t90-marker-line');
  const txtEl = document.getElementById('t90-marker-text');
  if (lineEl && txtEl) {
    if (trial.passed && trial.t90_optical_s != null) {
      const xMark = Math.min(656, Math.max(50, 48 + (trial.t90_optical_s / 10.0) * 612));
      lineEl.setAttribute('x1', xMark.toFixed(1));
      lineEl.setAttribute('x2', xMark.toFixed(1));
      lineEl.style.display = '';
      txtEl.setAttribute('x', Math.min(580, xMark + 6).toFixed(1));
      txtEl.textContent = `t90 = ${trial.t90_optical_s.toFixed(2)} s`;
    } else {
      lineEl.style.display = 'none';
      txtEl.textContent = '';
    }
  }
}

export function renderGates(trial) {
  const gatesGrid = document.getElementById('gates-grid');
  const drawer = document.getElementById('inspector-drawer');
  if (!gatesGrid) return;
  const mask = trial ? trial.failed_gate_mask : 0;
  gatesGrid.replaceChildren();
  GATE_META.forEach((meta) => {
    let status = 'PASS';
    if (meta.id === 'G9' && !state.g9Enabled) status = 'OFF';
    else if (trial && (mask & meta.bit) !== 0) status = 'FAIL';
    else if (!trial) status = 'READY';
    const summary = trial ? (status === 'FAIL' ? 'Threshold violated' : status === 'OFF' ? 'Disabled' : 'Within spec') : 'Awaiting trial';
    const isFail = status === 'FAIL';
    const isOff = status === 'OFF' || status === 'READY';

    const card = document.createElement('button');
    card.type = 'button';
    card.className = `text-left rounded-lg p-3.5 flex flex-col gap-1 border transition-colors duration-state-change focus-visible:outline focus-visible:outline-2 focus-visible:outline-light-primary ${
      isFail
        ? 'bg-light-error-container border-light-error text-light-on-error-container'
        : isOff
        ? 'bg-light-surface-container-low border-light-outline-variant text-light-on-surface-variant'
        : 'bg-light-surface-container-lowest border-light-outline-variant hover:bg-light-surface-container-low text-light-on-surface'
    }`;
    const topRow = document.createElement('div');
    topRow.className = 'flex items-center justify-between w-full gap-2';
    const titleSpan = document.createElement('span');
    titleSpan.className = 'font-mono text-mono-md font-semibold';
    titleSpan.textContent = `${meta.id} · ${meta.name}`;
    const statusSpan = document.createElement('span');
    statusSpan.className = 'font-mono text-mono-sm font-semibold';
    statusSpan.textContent = status;
    topRow.append(titleSpan, statusSpan);
    const sumSpan = document.createElement('span');
    sumSpan.className = 'font-mono text-mono-sm tabular-nums opacity-90';
    sumSpan.textContent = summary;
    card.append(topRow, sumSpan);
    card.addEventListener('click', () => {
      document.getElementById('drawer-title').textContent = `${meta.id} · ${meta.name}`;
      document.getElementById('drawer-status').textContent = status;
      document.getElementById('drawer-measured').textContent = summary;
      document.getElementById('drawer-threshold').textContent = meta.threshold;
      document.getElementById('drawer-rationale').textContent = meta.rationale;
      if (drawer) drawer.hidden = false;
    });
    gatesGrid.appendChild(card);
  });
}

export function renderTrial(trial, frames) {
  state.currentTrial = trial;
  state.currentFrames = frames || [];
  document.getElementById('header-badge-text').textContent = `TRIAL #${String(trial.trial_id).padStart(3, '0')} · ${trial.config_hash}`;
  document.getElementById('sub-banner-tag').textContent = `VERIFIED · ${state.currentFrames.length} FRAMES`;

  const t90El = document.getElementById('headline-t90');
  const ciEl = document.getElementById('headline-ci');
  const metaEl = document.getElementById('headline-meta');
  const verdictBadge = document.getElementById('verdict-badge');
  const verdictText = document.getElementById('verdict-text');
  const fsmFinal = document.getElementById('fsm-final-step');
  const fsmLabel = document.getElementById('fsm-final-label');
  const fsmIcon = document.getElementById('fsm-final-icon');

  if (trial.passed && trial.t90_optical_s != null) {
    const pk = trial.primary_channel;
    const ch = trial.channels[pk];
    t90El.textContent = `${trial.t90_optical_s.toFixed(2)} s`;
    ciEl.textContent = `95% ${trial.ci_label} [${trial.fit_ci_low_s.toFixed(2)}, ${trial.fit_ci_high_s.toFixed(2)}] s`;
    metaEl.textContent = `Primary channel: ${pk} · R² = ${ch.r2.toFixed(3)} · 200-iter interval`;
    verdictBadge.className = 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-light-primary text-light-on-primary';
    verdictText.textContent = 'PASS · 9/9';
    fsmFinal.className = 'fsm-step flex items-center justify-between px-2.5 py-1.5 rounded bg-light-primary text-light-on-primary border border-light-primary';
    fsmLabel.textContent = 'RESULT';
    fsmIcon.textContent = 'verified';
    document.getElementById('legend-primary').textContent = `${pk} (Primary)`;
  } else {
    t90El.textContent = 'NO t90';
    ciEl.textContent = `Trial rejected by Gate ${trial.primary_failed_gate}`;
    metaEl.textContent = `Failed check: ${trial.primary_failed_gate} · Refill time withheld`;
    verdictBadge.className = 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-light-error-container text-light-on-error-container';
    verdictText.textContent = `FAIL · ${trial.primary_failed_gate}`;
    fsmFinal.className = 'fsm-step flex items-center justify-between px-2.5 py-1.5 rounded bg-light-error text-light-on-error border border-light-error';
    fsmLabel.textContent = 'REJECT';
    fsmIcon.textContent = 'error';
  }

  if (frames && frames.length > 0) {
    const t0Origin = frames[0].timestamp_us;
    const darkP = frames.slice(0, 4).reduce((a, f) => a + f.pressure_hpa, 0) / Math.min(4, frames.length);
    const holdFrames = frames.filter((f) => {
      const t = (f.timestamp_us - t0Origin) * 1e-6;
      return t >= 2.2 && t <= 7.0;
    });
    const meanGauge = holdFrames.length > 0
      ? holdFrames.reduce((a, f) => a + (f.pressure_hpa - darkP), 0) / holdFrames.length
      : 0.0;
    const forceN = meanGauge * 0.071;
    document.getElementById('pressure-readout').textContent = `${meanGauge.toFixed(1)} hPa (${forceN.toFixed(2)} N)`;
    document.getElementById('pressure-bar-fill').style.width = `${Math.max(0, Math.min(100, (meanGauge / 90.0) * 100.0)).toFixed(1)}%`;
    const totalDur = (frames[frames.length - 1].timestamp_us - t0Origin) * 1e-6;
    document.getElementById('fsm-elapsed').textContent = `Duration: ${totalDur.toFixed(1)} s · t0: ${trial.t0_s.toFixed(2)} s · Missed: ${trial.missed_samples}`;
    renderWaveformFromFrames(trial, frames);
  }

  const tbody = document.getElementById('channel-table-body');
  if (tbody) {
    tbody.replaceChildren();
    ['C', 'G', 'R', 'B'].forEach((chName) => {
      const ch = trial.channels[chName];
      if (!ch) return;
      const isPrimary = trial.primary_channel === chName && trial.passed;
      const ciLo = trial.ci_method === 'residual' ? ch.ci_residual_low_s : ch.ci_block_low_s;
      const ciHi = trial.ci_method === 'residual' ? ch.ci_residual_high_s : ch.ci_block_high_s;
      const tr = document.createElement('tr');
      if (isPrimary) tr.className = 'bg-light-surface-container-low';
      const mkCell = (text, tdCls, spanCls) => {
        const td = document.createElement('td');
        td.className = tdCls;
        const sp = document.createElement('span');
        sp.className = spanCls;
        sp.textContent = text;
        td.appendChild(sp);
        return td;
      };
      tr.append(
        mkCell(`${chName}${isPrimary ? ' ★' : ''}`, 'px-3 py-2.5', `font-mono text-mono-md text-light-on-surface ${isPrimary ? 'font-semibold' : ''}`),
        mkCell(`${ch.t90_optical_s.toFixed(2)} s`, 'px-3 py-2.5 tabular-nums', 'font-mono text-mono-md'),
        mkCell(`[${ciLo.toFixed(2)}, ${ciHi.toFixed(2)}]`, 'px-3 py-2.5 tabular-nums', 'font-mono text-mono-sm text-light-on-surface-variant'),
        mkCell(ch.r2.toFixed(3), 'px-3 py-2.5 tabular-nums', 'font-mono text-mono-md'),
      );
      tbody.appendChild(tr);
    });
  }
  renderGates(trial);
}

export async function runTrialFromUi() {
  const btn = document.getElementById('run-trial-btn');
  const label = document.getElementById('run-trial-label');
  if (!btn || !label) return;
  btn.disabled = true;
  label.textContent = STRINGS.runningTrial;
  showBanner('');
  try {
    const sid = await ensureSession(state);
    const presetEl = document.getElementById('scenario-select');
    const preset = presetEl ? presetEl.value : 'nominal';
    const ledEl = document.getElementById('cfg-led-mode');
    const holdEl = document.getElementById('cfg-hold-s');
    const g9El = document.getElementById('cfg-g9');
    const ledMode = preset === 'green-525nm' ? 'GREEN_525NM' : ((ledEl && ledEl.value) || 'WHITE');
    await apiRequest('/api/v1/device/config', {
      method: 'PUT',
      body: JSON.stringify({
        hold_duration_s: parseFloat((holdEl && holdEl.value) || '5.0'),
        record_duration_s: 10.0,
        led_mode: ledMode,
        enable_g9_cold_hands: g9El ? g9El.value === 'true' : false,
      }),
    });
    let fault = null;
    if (preset === 'fault-g1') fault = 'G1';
    if (preset === 'fault-g4') fault = 'G4';
    state.trialSeq += 1;
    const trial = await apiRequest('/api/v1/trials/run', {
      method: 'POST',
      body: JSON.stringify({ session_id: sid, scenario: preset, true_tau_s: 1.5, fault, seed: 400 + state.trialSeq }),
    });
    const frames = await apiRequest(`/api/v1/trials/${trial.trial_id}/frames`);
    renderTrial(trial, frames);
  } catch (e) {
    showBanner(`Trial failed: ${e.message}`);
  } finally {
    btn.disabled = false;
    label.textContent = STRINGS.startTrial;
  }
}

export function bindMeasureEvents() {
  const closeDrawer = document.getElementById('close-drawer-btn');
  const drawer = document.getElementById('inspector-drawer');
  if (closeDrawer && drawer) {
    closeDrawer.addEventListener('click', () => {
      drawer.hidden = true;
    });
  }
  const runBtn = document.getElementById('run-trial-btn');
  if (runBtn) runBtn.addEventListener('click', runTrialFromUi);
}
