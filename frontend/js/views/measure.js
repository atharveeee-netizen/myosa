/**
 * Live 10-state Measurement view controller for WANTWO qCRT.
 */

import { apiRequest, ensureSession } from '../api.js';
import { setTrialChip, showBanner, state } from '../state.js';
import { updateStatusChips } from '../status.js';
import { GATE_META, MANDATORY_DISCLAIMER_TEXT, MEASURE_STATES, STRINGS } from '../strings.js';

const ACTIVE_MEASUREMENT_STATES = new Set([
  'resting',
  'pressing',
  'holding',
  'releasing',
  'recording',
  'analysing',
]);

function buildCurvePath(points) {
  if (!points || points.length === 0) return '';
  return points.map((pt, i) => `${i === 0 ? 'M' : 'L'} ${pt[0].toFixed(1)} ${pt[1].toFixed(1)}`).join(' ');
}

function stopHoldCountdown() {
  if (state.holdTimerId !== null) {
    clearInterval(state.holdTimerId);
    state.holdTimerId = null;
  }
  const cdEl = document.getElementById('hold-countdown');
  if (cdEl) cdEl.hidden = true;
}

function startHoldCountdown() {
  stopHoldCountdown();
  const holdInput = document.getElementById('cfg-hold-s');
  state.holdRemainingS = parseFloat((holdInput && holdInput.value) || '5.0');
  const cdEl = document.getElementById('hold-countdown');
  if (cdEl) {
    cdEl.hidden = false;
    cdEl.textContent = `${state.holdRemainingS.toFixed(1)} s remaining`;
  }
  state.holdTimerId = setInterval(() => {
    state.holdRemainingS = Math.max(0, state.holdRemainingS - 0.1);
    if (cdEl) cdEl.textContent = `${state.holdRemainingS.toFixed(1)} s remaining`;
    if (state.holdRemainingS <= 0) stopHoldCountdown();
  }, 100);
}

function applySubjectCollapsedUi() {
  const fieldsWrap = document.getElementById('subject-fields-wrap');
  const collapsedBar = document.getElementById('subject-collapsed-bar');
  const summaryEl = document.getElementById('subject-summary-text');
  const editBtn = document.getElementById('subject-edit-btn');

  const idInput = document.getElementById('subject-id-input');
  const handSel = document.getElementById('subject-hand-select');
  const fingerSel = document.getElementById('subject-finger-select');
  const code = idInput ? idInput.value.trim() : (state.subject.subjectCode || '');
  const handText = handSel && handSel.selectedIndex >= 0 ? handSel.options[handSel.selectedIndex].text : state.subject.hand;
  const fingerText = fingerSel && fingerSel.selectedIndex >= 0 ? fingerSel.options[fingerSel.selectedIndex].text : state.subject.finger;

  if (summaryEl) {
    summaryEl.textContent = `${code || '--'} · ${handText} · ${fingerText}`;
  }
  if (fieldsWrap) fieldsWrap.hidden = Boolean(state.subjectCollapsed);
  if (collapsedBar) collapsedBar.hidden = !state.subjectCollapsed;
  if (editBtn) editBtn.disabled = ACTIVE_MEASUREMENT_STATES.has(state.measureState);
}

export function setMeasureState(nextState, customError = null) {
  const key = MEASURE_STATES[nextState] ? nextState : 'ready';
  state.measureState = key;
  const spec = MEASURE_STATES[key];
  setTrialChip(key);
  updateStatusChips();
  if (ACTIVE_MEASUREMENT_STATES.has(key)) {
    state.subjectCollapsed = true;
  }
  applySubjectCollapsedUi();

  const mainEl = document.getElementById('view-measure');
  if (mainEl) mainEl.dataset.state = key;

  const chip = document.getElementById('measure-state-chip');
  const chipIcon = document.getElementById('measure-state-icon');
  const chipText = document.getElementById('measure-state-text');
  const titleEl = document.getElementById('measure-state-title');
  const hintEl = document.getElementById('measure-state-hint');

  if (chip) {
    chip.className = `status-chip status-chip--${spec.tone}`;
  }
  if (chipIcon) chipIcon.textContent = spec.icon;
  if (chipText) chipText.textContent = spec.chip;
  if (titleEl) titleEl.textContent = spec.title;
  if (hintEl) hintEl.textContent = customError || spec.hint;
  updateStatusChips();

  if (key === 'holding') {
    startHoldCountdown();
  } else {
    stopHoldCountdown();
  }

  const isRunning = ACTIVE_MEASUREMENT_STATES.has(key);
  const startBtn = document.getElementById('run-trial-btn');
  const cancelBtn = document.getElementById('cancel-trial-btn');
  const repeatBtn = document.getElementById('repeat-trial-btn');

  if (startBtn) {
    startBtn.hidden = isRunning || key === 'result' || key === 'rejected' || key === 'error' || key === 'incomplete';
    startBtn.disabled = key === 'no_device';
  }
  if (cancelBtn) cancelBtn.hidden = !isRunning;
  if (repeatBtn) {
    repeatBtn.hidden = !(key === 'result' || key === 'rejected' || key === 'error' || key === 'incomplete');
    repeatBtn.disabled = false;
  }

  const fsmMap = {
    resting: 'REST',
    pressing: 'PRESS',
    holding: 'HOLD',
    releasing: 'RELEASE',
    recording: 'RECORD',
    analysing: 'RECORD',
    result: 'RESULT',
    rejected: 'RESULT',
  };
  const activeStep = fsmMap[key] || '';
  document.querySelectorAll('#fsm-steps .fsm-step').forEach((li) => {
    const label = li.dataset.step || '';
    const active = label === activeStep;
    li.style.background = active ? 'var(--accent)' : '';
    li.style.color = active ? 'var(--on-accent)' : '';
  });
}

export function handleLiveFrame(frame) {
  if (!frame) return;
  state.liveFrames.push(frame);
  const baseSample = state.liveFrames.slice(0, Math.min(4, state.liveFrames.length));
  const baselineP =
    baseSample.reduce((a, f) => a + Number(f.pressure_hpa || 0), 0) / Math.max(1, baseSample.length);
  const gaugeHpa = Math.max(0, frame.pressure_hpa - baselineP);
  const forceN = gaugeHpa * 0.071;

  const pText = document.getElementById('pressure-readout');
  const pBar = document.getElementById('pressure-bar-fill');
  const pGauge = document.getElementById('pressure-gauge');
  if (pText) pText.textContent = `${gaugeHpa.toFixed(1)} hPa (${forceN.toFixed(2)} N)`;
  if (pBar) pBar.style.width = `${Math.max(0, Math.min(100, (gaugeHpa / 90.0) * 100.0)).toFixed(1)}%`;
  if (pGauge) pGauge.setAttribute('aria-valuenow', gaugeHpa.toFixed(1));

  if (state.measureState === 'recording' && state.liveFrames.length > 6) {
    const recent = state.liveFrames.slice(-90);
    const t0Us = recent[0].timestamp_us;
    const minC = Math.min(...recent.map((f) => f.c));
    const maxC = Math.max(...recent.map((f) => f.c));
    const span = Math.max(1, maxC - minC);
    const pts = recent.map((f) => {
      const dt = Math.min(10.0, Math.max(0, (f.timestamp_us - t0Us) * 1e-6));
      const norm = 1.0 - (f.c - minC) / span;
      return [48 + (dt / 10.0) * 612, 190 - Math.max(0, Math.min(1, norm)) * 170];
    });
    const curveC = document.getElementById('curve-c');
    if (curveC) curveC.setAttribute('d', buildCurvePath(pts));
  }
}

export function renderWaveformFromFrames(trial, frames) {
  const clearCurves = () => {
    for (const ch of ['r', 'g', 'b', 'c']) {
      const pathEl = document.getElementById(`curve-${ch}`);
      if (pathEl) pathEl.setAttribute('d', '');
    }
    const lineEl = document.getElementById('t90-marker-line');
    const txtEl = document.getElementById('t90-marker-text');
    if (lineEl) lineEl.style.display = 'none';
    if (txtEl) txtEl.textContent = '';
  };
  if (!frames || frames.length === 0) {
    clearCurves();
    return;
  }
  const tOrigin = frames[0].timestamp_us;
  const t0 = trial.t0_s || 0;
  const darkFrames = frames.filter((f) => (f.flags & 0x01) === 0);
  const darkMean = { r: 0, g: 0, b: 0, c: 0 };
  if (darkFrames.length > 0) {
    for (const ch of ['r', 'g', 'b', 'c']) {
      darkMean[ch] = darkFrames.reduce((a, f) => a + f[ch], 0) / darkFrames.length;
    }
  }
  const baseFrames = frames.filter((f) => (f.flags & 0x01) !== 0 && (f.timestamp_us - tOrigin) * 1e-6 < 2.0);
  const recFrames = frames.filter((f) => (f.flags & 0x01) !== 0 && (f.timestamp_us - tOrigin) * 1e-6 >= t0);
  if (baseFrames.length === 0 || recFrames.length < 4) {
    clearCurves();
    return;
  }

  const pkLower = (trial.primary_channel || 'C').toLowerCase();
  const styles = {
    r: { stroke: '#64748B', width: '1.4', dash: '' },
    g: { stroke: '#94A3B8', width: '1.4', dash: '5 3' },
    b: { stroke: '#CBD5E1', width: '1.4', dash: '2 2' },
    c: { stroke: '#64748B', width: '1.4', dash: '6 2' },
  };
  styles[pkLower] = { stroke: '#0F766E', width: '2.8', dash: '' };

  for (const ch of ['r', 'g', 'b', 'c']) {
    const iBase = baseFrames.reduce((a, f) => a + (f[ch] - darkMean[ch]), 0) / baseFrames.length;
    const iRel = recFrames.slice(0, 2).reduce((a, f) => a + (f[ch] - darkMean[ch]), 0) / Math.min(2, recFrames.length);
    const denom = Math.abs(iRel - iBase) > 1 ? iRel - iBase : 1;
    const pts = [];
    for (let i = 0; i < recFrames.length; i += 3) {
      const dt = (recFrames[i].timestamp_us - tOrigin) * 1e-6 - t0;
      if (dt < 0 || dt > 10.0) continue;
      const nVal = (recFrames[i][ch] - darkMean[ch] - iBase) / denom;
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

  const lineEl = document.getElementById('t90-marker-line');
  const txtEl = document.getElementById('t90-marker-text');
  if (lineEl && txtEl) {
    if (trial.passed && trial.t90_optical_s != null) {
      const xMark = Math.min(656, Math.max(50, 48 + (trial.t90_optical_s / 10.0) * 612));
      lineEl.setAttribute('x1', xMark.toFixed(1));
      lineEl.setAttribute('x2', xMark.toFixed(1));
      lineEl.style.display = '';
      txtEl.setAttribute('x', Math.min(580, xMark + 6).toFixed(1));
      txtEl.textContent = `${trial.t90_optical_s.toFixed(2)} s`;
    } else {
      lineEl.style.display = 'none';
      txtEl.textContent = '';
    }
  }
}

export function renderGates(trial) {
  const rejectedPanel = document.getElementById('rejected-panel');
  const rejectedList = document.getElementById('rejected-reasons-list');
  if (!rejectedPanel || !rejectedList) return;
  rejectedList.replaceChildren();

  if (!trial || trial.passed) {
    rejectedPanel.hidden = true;
    return;
  }

  const mask = trial.failed_gate_mask || 0;
  const failedItems = GATE_META.filter((meta) => {
    if (meta.optional && !state.g9Enabled) return false;
    return (mask & meta.bit) !== 0;
  });

  if (failedItems.length === 0) {
    rejectedPanel.hidden = true;
    return;
  }

  failedItems.forEach((meta) => {
    const li = document.createElement('li');
    li.className = 'flex items-start gap-2 text-sm';
    const icon = document.createElement('span');
    icon.className = 'material-symbols-outlined text-[18px] shrink-0';
    icon.setAttribute('aria-hidden', 'true');
    icon.textContent = 'warning';
    const txt = document.createElement('span');
    txt.textContent = meta.message;
    li.append(icon, txt);
    rejectedList.appendChild(li);
  });
  rejectedPanel.hidden = false;
}

export function formatReviewDifference(trial) {
  if (!trial || (trial.review_status !== 'needs review' && trial.device_host_agree !== false)) {
    return '';
  }
  const diff = trial.device_host_diff || {};
  const devT90 =
    diff.device_t90_optical_s != null
      ? `${Number(diff.device_t90_optical_s).toFixed(2)} s`
      : 'Not available';
  const hostT90 =
    diff.host_t90_optical_s != null
      ? `${Number(diff.host_t90_optical_s).toFixed(2)} s`
      : 'Not available';
  const parts = [`Sensor: ${devT90}`, `App: ${hostT90}`];
  const mismatches = Array.isArray(diff.mismatches) ? diff.mismatches : [];
  if (mismatches.includes('failed_gate_mask')) {
    parts.push('Quality checks differ');
  }
  if (mismatches.includes('algo_version')) {
    parts.push(
      `Method mismatch (Sensor ${diff.device_algo_version || '?'} vs App ${diff.host_algo_version || '?'})`,
    );
  }
  return `${parts.join(' · ')}. Review both records before relying on this run.`;
}

export function renderIncomplete(customMessage = null) {
  const msg = customMessage || MEASURE_STATES.incomplete.hint;
  state.currentTrial = null;
  state.activeTrialId = null;
  setMeasureState('incomplete', msg);
  const t90El = document.getElementById('headline-t90');
  const ciEl = document.getElementById('headline-ci');
  const qualityChip = document.getElementById('verdict-badge');
  const qualityIcon = document.getElementById('verdict-icon');
  const qualityText = document.getElementById('verdict-text');
  const revPanel = document.getElementById('review-warning-panel');
  const cfgEl = document.getElementById('details-config-summary');
  const tbody = document.getElementById('channel-table-body');
  const elap = document.getElementById('fsm-elapsed');
  if (revPanel) revPanel.hidden = true;
  if (cfgEl) cfgEl.textContent = 'Configuration --';
  if (tbody) tbody.replaceChildren();
  if (elap) elap.textContent = 'Awaiting measurement';
  if (t90El) t90El.textContent = '-- s';
  if (ciEl) ciEl.textContent = 'Likely range: Not available';
  if (qualityChip) qualityChip.className = 'status-chip status-chip--err';
  if (qualityIcon) qualityIcon.textContent = 'sync_problem';
  if (qualityText) qualityText.textContent = 'Quality: Incomplete';
  renderWaveformFromFrames(null, []);
  renderGates(null);
  showBanner(msg);
}

export function renderTrial(trial, frames) {
  state.currentTrial = trial;
  state.currentFrames = frames || [];
  state.activeTrialId = null;
  state.sessionHasTrials = true;
  if (state.deviceConfig) state.deviceConfig.locked = true;
  if (typeof window !== 'undefined') window.dispatchEvent(new Event('qcrt-settings-sync'));

  const t90El = document.getElementById('headline-t90');
  const ciEl = document.getElementById('headline-ci');
  const qualityChip = document.getElementById('verdict-badge');
  const qualityIcon = document.getElementById('verdict-icon');
  const qualityText = document.getElementById('verdict-text');
  const discEl = document.getElementById('result-disclaimer');
  const cfgEl = document.getElementById('details-config-summary');
  const revPanel = document.getElementById('review-warning-panel');
  const revTitle = document.getElementById('review-warning-title');
  const revDetails = document.getElementById('review-warning-details');

  if (discEl) discEl.textContent = trial.mandatory_disclaimer || MANDATORY_DISCLAIMER_TEXT;
  if (cfgEl) cfgEl.textContent = `Configuration ${trial.config_hash}`;

  const needsReview = trial.review_status === 'needs review' || trial.device_host_agree === false;
  if (revPanel && revDetails) {
    if (needsReview) {
      if (revTitle) revTitle.textContent = STRINGS.reviewWarningTitle;
      revDetails.textContent = formatReviewDifference(trial);
      revPanel.hidden = false;
    } else {
      revDetails.textContent = '';
      revPanel.hidden = true;
    }
  }

  const qLabel = trial.quality_label || (trial.passed ? STRINGS.qualityGood : STRINGS.qualityRejected);
  if (trial.passed && trial.t90_optical_s != null) {
    setMeasureState('result');
    if (t90El) t90El.textContent = `${trial.t90_optical_s.toFixed(2)} s`;
    if (ciEl) ciEl.textContent = `Likely range: ${trial.fit_ci_low_s.toFixed(2)} – ${trial.fit_ci_high_s.toFixed(2)} s`;
    if (needsReview) {
      if (qualityChip) qualityChip.className = 'status-chip status-chip--warn';
      if (qualityIcon) qualityIcon.textContent = 'warning';
      if (qualityText) qualityText.textContent = `${qLabel} · ${STRINGS.needsReviewLabel}`;
      setTrialChip('failed');
    } else if (qLabel === STRINGS.qualityFair) {
      if (qualityChip) qualityChip.className = 'status-chip status-chip--warn';
      if (qualityIcon) qualityIcon.textContent = 'info';
      if (qualityText) qualityText.textContent = `Quality: ${STRINGS.qualityFair}`;
    } else {
      if (qualityChip) qualityChip.className = 'status-chip status-chip--ok';
      if (qualityIcon) qualityIcon.textContent = 'check_circle';
      if (qualityText) qualityText.textContent = `Quality: ${STRINGS.qualityGood}`;
    }
  } else {
    setMeasureState('rejected');
    if (t90El) t90El.textContent = '-- s';
    if (ciEl) ciEl.textContent = 'Likely range: Not available';
    if (qualityChip) qualityChip.className = needsReview ? 'status-chip status-chip--warn' : 'status-chip status-chip--err';
    if (qualityIcon) qualityIcon.textContent = 'warning';
    if (qualityText) {
      qualityText.textContent = needsReview
        ? `${STRINGS.qualityRejected} · ${STRINGS.needsReviewLabel}`
        : `Quality: ${STRINGS.qualityRejected}`;
    }
  }

  if (frames && frames.length > 0) {
    const t0Origin = frames[0].timestamp_us;
    const darkP = frames.slice(0, 4).reduce((a, f) => a + f.pressure_hpa, 0) / Math.min(4, frames.length);
    const holdDur = Number((trial.config && trial.config.hold_duration_s) || 5.0);
    const holdFrames = frames.filter((f) => {
      const t = (f.timestamp_us - t0Origin) * 1e-6;
      return t >= 2.2 && t <= 2.2 + holdDur;
    });
    const meanGauge =
      holdFrames.length > 0
        ? holdFrames.reduce((a, f) => a + (f.pressure_hpa - darkP), 0) / holdFrames.length
        : 0.0;
    const forceN = meanGauge * 0.071;
    const pText = document.getElementById('pressure-readout');
    const pBar = document.getElementById('pressure-bar-fill');
    const pGauge = document.getElementById('pressure-gauge');
    if (pText) pText.textContent = `${meanGauge.toFixed(1)} hPa (${forceN.toFixed(2)} N)`;
    if (pBar) pBar.style.width = `${Math.max(0, Math.min(100, (meanGauge / 90.0) * 100.0)).toFixed(1)}%`;
    if (pGauge) pGauge.setAttribute('aria-valuenow', meanGauge.toFixed(1));

    const totalDur = (frames[frames.length - 1].timestamp_us - t0Origin) * 1e-6;
    const elap = document.getElementById('fsm-elapsed');
    if (elap) elap.textContent = `Captured ${totalDur.toFixed(1)} s (${frames.length} frames)`;
    renderWaveformFromFrames(trial, frames);
  } else {
    renderWaveformFromFrames(trial, []);
  }

  const tbody = document.getElementById('channel-table-body');
  if (tbody) {
    tbody.replaceChildren();
    ['C', 'G', 'R', 'B'].forEach((chName) => {
      const ch = trial.channels && trial.channels[chName];
      if (!ch) return;
      const isPrimary = trial.primary_channel === chName && trial.passed;
      const ciLo = trial.ci_method === 'residual' ? ch.ci_residual_low_s : ch.ci_block_low_s;
      const ciHi = trial.ci_method === 'residual' ? ch.ci_residual_high_s : ch.ci_block_high_s;
      const hasMetrics = ch.t90_optical_s != null && (ch.t90_optical_s > 0 || (ch.r2 != null && ch.r2 > 0));
      const hasCi = hasMetrics && ciLo != null && ciHi != null && (ciLo > 0 || ciHi > 0);
      const tr = document.createElement('tr');
      const mkCell = (text, bold = false) => {
        const td = document.createElement('td');
        if (bold) td.style.fontWeight = '700';
        td.textContent = text;
        return td;
      };
      tr.append(
        mkCell(`${chName}${isPrimary ? ' ★' : ''}`, isPrimary),
        mkCell(hasMetrics ? `${Number(ch.t90_optical_s).toFixed(2)} s` : '--'),
        mkCell(hasCi ? `${Number(ciLo).toFixed(2)} – ${Number(ciHi).toFixed(2)} s` : '--'),
        mkCell(hasMetrics && ch.r2 != null ? Number(ch.r2).toFixed(3) : '--'),
      );
      tbody.appendChild(tr);
    });
  }
  renderGates(trial);
}

export function syncSubjectState() {
  const idInput = document.getElementById('subject-id-input');
  const handSel = document.getElementById('subject-hand-select');
  const fingerSel = document.getElementById('subject-finger-select');
  const noteInput = document.getElementById('subject-note-input');
  const consentBox = document.getElementById('subject-consent-checkbox');
  const opInput = document.getElementById('subject-operator-input');
  const hoodInput = document.getElementById('subject-hood-input');
  const luxInput = document.getElementById('subject-lux-input');
  const mstSelect = document.getElementById('subject-mst-select');
  const chip = document.getElementById('subject-validation-chip');
  const chipIcon = document.getElementById('subject-validation-icon');
  const chipText = document.getElementById('subject-validation-text');

  const code = idInput ? idInput.value.trim() : '';
  const hand = handSel ? handSel.value : 'left';
  const finger = fingerSel ? fingerSel.value : 'index';
  const notes = noteInput ? noteInput.value.trim() : '';
  const consentVerified = Boolean(consentBox && consentBox.checked);
  const operatorId = opInput ? opInput.value.trim() : '';
  const hoodId = hoodInput ? hoodInput.value.trim() : '';
  const luxRaw = luxInput ? luxInput.value.trim() : '';
  const luxVal = luxRaw !== '' && Number.isFinite(Number(luxRaw)) ? Number(luxRaw) : null;
  const mstRaw = mstSelect ? mstSelect.value.trim() : '';
  const mstTone = mstRaw !== '' && Number.isInteger(Number(mstRaw)) ? Number(mstRaw) : null;

  state.subject = {
    subjectCode: code,
    hand,
    finger,
    notes,
    consentVerified,
    operatorId,
    hoodId,
    ambientLightLux: luxVal,
    mstTone,
  };

  const idOk = /^[A-Za-z0-9_-]{1,32}$/.test(code);
  const optIdOk = (!operatorId || /^[A-Za-z0-9_-]{1,32}$/.test(operatorId)) && (!hoodId || /^[A-Za-z0-9_-]{1,32}$/.test(hoodId));
  const needConsent = !state.demoMode || (state.deviceInfo && state.deviceInfo.mode === 'ble');
  const allOk = idOk && optIdOk && (!needConsent || consentVerified);

  if (chip && chipIcon && chipText) {
    if (!idOk || !optIdOk) {
      chip.className = 'status-chip status-chip--warn';
      chipIcon.textContent = 'badge';
      chipText.textContent = (code || !optIdOk) ? 'Use letters, numbers, - or _' : 'Enter Subject ID';
    } else if (!allOk) {
      chip.className = 'status-chip status-chip--warn';
      chipIcon.textContent = 'verified_user';
      chipText.textContent = 'Confirm consent';
    } else {
      chip.className = 'status-chip status-chip--ok';
      chipIcon.textContent = 'check_circle';
      chipText.textContent = 'Subject ready';
    }
  }
  return allOk;
}

let cancelRequested = false;

export async function runTrialFromUi() {
  if (state.measureState === 'no_device') {
    showBanner('Connect a Bluetooth optical sensor on the Device tab before starting.');
    return;
  }
  if (!syncSubjectState()) {
    showBanner('Enter a valid pseudonymous Subject ID and confirm consent if using a Bluetooth sensor.');
    return;
  }
  cancelRequested = false;
  state.liveFrames = [];
  showBanner('');
  setMeasureState('resting');
  try {
    const sid = await ensureSession(state, state.subject);
    if (cancelRequested) {
      setMeasureState(state.deviceInfo && state.deviceInfo.connected ? 'ready' : 'no_device');
      return;
    }
    const presetEl = document.getElementById('scenario-select');
    const preset = state.demoMode && presetEl ? presetEl.value : 'nominal';
    const ledEl = document.getElementById('cfg-led-mode');
    const holdEl = document.getElementById('cfg-hold-s');
    const g9El = document.getElementById('cfg-g9');
    if (state.serviceMode && !state.sessionHasTrials) {
      state.g9Enabled = g9El ? g9El.value === 'true' : false;
      const baseCfg = (state.deviceConfig && state.deviceConfig.config) || {};
      const nextHold = parseFloat((holdEl && holdEl.value) || '5.0');
      const nextLed = (ledEl && ledEl.value) || 'WHITE';
      if (
        Math.abs(nextHold - Number(baseCfg.hold_duration_s ?? 5.0)) > 1e-6 ||
        nextLed !== (baseCfg.led_mode || 'WHITE') ||
        Boolean(state.g9Enabled) !== Boolean(baseCfg.enable_g9_cold_hands)
      ) {
        const ack = await apiRequest('/api/v1/device/config', {
          method: 'PUT',
          body: JSON.stringify({
            ...baseCfg,
            hold_duration_s: nextHold,
            record_duration_s: baseCfg.record_duration_s != null ? baseCfg.record_duration_s : 10.0,
            led_mode: nextLed,
            enable_g9_cold_hands: state.g9Enabled,
            session_id: sid,
          }),
        });
        state.deviceConfig = ack;
      }
    }
    let fault = null;
    if (preset === 'fault-g1') fault = 'G1';
    if (preset === 'fault-g4') fault = 'G4';
    state.trialSeq += 1;

    const started = await apiRequest('/api/v1/trials/start', {
      method: 'POST',
      body: JSON.stringify({
        session_id: sid,
        scenario: preset,
        true_tau_s: 1.5,
        fault,
        seed: 400 + state.trialSeq,
      }),
    });
    state.activeTrialId = started.trial_id;
    if (cancelRequested) {
      await cancelActiveTrial();
    }
  } catch (e) {
    state.activeTrialId = null;
    setMeasureState('error', e.message);
    showBanner(e.message);
  }
}

export async function cancelActiveTrial() {
  cancelRequested = true;
  const cancelBtn = document.getElementById('cancel-trial-btn');
  if (cancelBtn) cancelBtn.disabled = true;
  const tid = state.activeTrialId;
  if (tid === null) {
    if (cancelBtn) cancelBtn.disabled = false;
    setMeasureState(state.deviceInfo && state.deviceInfo.connected ? 'ready' : 'no_device');
    return;
  }
  try {
    await apiRequest(`/api/v1/trials/${tid}/abort`, { method: 'POST' });
  } catch (_) {}
  state.activeTrialId = null;
  if (cancelBtn) cancelBtn.disabled = false;
  setMeasureState(state.deviceInfo && state.deviceInfo.connected ? 'ready' : 'no_device');
}

export function bindMeasureEvents() {
  const startBtn = document.getElementById('run-trial-btn');
  const cancelBtn = document.getElementById('cancel-trial-btn');
  const repeatBtn = document.getElementById('repeat-trial-btn');
  if (startBtn) startBtn.addEventListener('click', runTrialFromUi);
  if (cancelBtn) cancelBtn.addEventListener('click', cancelActiveTrial);
  if (repeatBtn) repeatBtn.addEventListener('click', runTrialFromUi);

  const editSubjBtn = document.getElementById('subject-edit-btn');
  if (editSubjBtn) {
    editSubjBtn.addEventListener('click', () => {
      state.subjectCollapsed = false;
      applySubjectCollapsedUi();
      const idEl = document.getElementById('subject-id-input');
      if (idEl) idEl.focus();
    });
  }

  [
    'subject-id-input',
    'subject-hand-select',
    'subject-finger-select',
    'subject-note-input',
    'subject-consent-checkbox',
    'subject-operator-input',
    'subject-hood-input',
    'subject-lux-input',
    'subject-mst-select',
  ].forEach((id) => {
    const el = document.getElementById(id);
    if (el) {
      el.addEventListener('input', syncSubjectState);
      el.addEventListener('change', syncSubjectState);
    }
  });
  syncSubjectState();
}
