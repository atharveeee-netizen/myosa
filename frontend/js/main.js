/**
 * Application entry point wiring Measure, Records, Device, and Help navigation + WebSocket stream.
 */

import { apiRequest, computeSubjectSignature, openGatewayWebSocket } from './api.js';
import { setConnectionChip, setModeChip, setTrialChip, showBanner, state } from './state.js';
import { ERRORS, MANDATORY_DISCLAIMER_TEXT, STRINGS, VIEW_META } from './strings.js';
import { bindDeviceEvents, loadSavedCalibration, renderSettingsPanel, updateDeviceFooter } from './views/device.js';
import { bindHelpEvents } from './views/help.js';
import {
  bindMeasureEvents,
  handleLiveFrame,
  renderGates,
  renderIncomplete,
  renderTrial,
  setMeasureState,
  syncSubjectState,
} from './views/measure.js';
import { bindRecordEvents, loadHistory } from './views/records.js';
import { updateStatusChips } from './status.js';

export function switchView(viewName) {
  showBanner('');
  const target = VIEW_META[viewName] ? viewName : 'measure';
  Object.keys(VIEW_META).forEach((v) => {
    const viewEl = document.getElementById(`view-${v}`);
    const topEl = document.getElementById(`topbar-${v}`);
    if (viewEl) viewEl.hidden = v !== target;
    if (topEl) topEl.hidden = v !== target;
  });

  const titleEl = document.getElementById('page-title');
  if (titleEl) titleEl.textContent = VIEW_META[target].title;
  updateStatusChips();

  document.querySelectorAll('.nav-btn').forEach((b) => {
    const active = b.dataset.view === target;
    b.setAttribute('aria-current', active ? 'page' : 'false');
    b.classList.toggle('is-active', active);
  });

  if (target === 'records') {
    loadHistory((t, frames) => {
      renderTrial(t, frames);
      switchView('measure');
    });
  }
}

let lastBleAddress = null;
let reconnectTimer = null;

async function attemptAutoReconnect(attempt = 1) {
  if (!lastBleAddress || state.demoMode) return;
  const lbl = document.getElementById('gateway-status-label');
  const dot = document.getElementById('gateway-status-dot');
  setConnectionChip('connecting');
  if (lbl) lbl.textContent = `${ERRORS.reconnecting} (${attempt}/3)`;
  if (dot) dot.style.background = 'var(--status-warn)';
  showBanner(ERRORS.reconnecting, false);
  try {
    const scan = await apiRequest('/api/v1/device/scan');
    const present = Array.isArray(scan.devices) && scan.devices.some((d) => d.address === lastBleAddress);
    if (present) {
      const info = await apiRequest('/api/v1/device/connect', {
        method: 'POST',
        body: JSON.stringify({ mode: 'ble', address_or_path: lastBleAddress }),
      });
      updateDeviceFooter(info);
      if (info.connected) {
        setConnectionChip('connected');
        setMeasureState('ready');
        showBanner(ERRORS.reconnected, false);
        return;
      }
    }
  } catch (_) {}
  if (attempt < 3) {
    reconnectTimer = setTimeout(() => attemptAutoReconnect(attempt + 1), 3000);
  } else {
    setConnectionChip('lost');
    showBanner(ERRORS.deviceLost);
  }
}

async function handleGatewayEvent(msg) {
  if (!msg || !msg.event) return;
  if (msg.event === 'device_state') {
    if (msg.mode === 'ble' && msg.connected && msg.address) {
      lastBleAddress = msg.address;
    }
    updateDeviceFooter(msg);
    if (!msg.connected && !['resting', 'pressing', 'holding', 'releasing', 'recording', 'analysing'].includes(state.measureState)) {
      setMeasureState('no_device');
    } else if (msg.connected && state.measureState === 'no_device') {
      setMeasureState('ready');
    }
  } else if (msg.event === 'trial_state') {
    if (msg.state === 'aborted') {
      setMeasureState(state.deviceInfo && state.deviceInfo.connected ? 'ready' : 'no_device');
    } else if (msg.state === 'incomplete') {
      renderIncomplete(msg.message);
    } else if (msg.state && msg.state !== 'starting') {
      setMeasureState(msg.state);
    }
  } else if (msg.event === 'incomplete') {
    renderIncomplete(msg.message);
  } else if (msg.event === 'frame' && msg.frame) {
    handleLiveFrame(msg.frame);
  } else if (msg.event === 'result' && msg.trial) {
    const frames = await apiRequest(`/api/v1/trials/${msg.trial.trial_id}/frames`).catch(() => state.liveFrames);
    renderTrial(msg.trial, frames);
  } else if (msg.event === 'disconnected') {
    const byUser = msg.reason === 'Disconnected by user';
    setConnectionChip(byUser ? 'not_connected' : 'lost');
    setMeasureState('no_device', byUser ? null : ERRORS.deviceLost);
    if (!byUser) {
      if (reconnectTimer) clearTimeout(reconnectTimer);
      attemptAutoReconnect(1);
    } else {
      lastBleAddress = null;
    }
  } else if (msg.event === 'error') {
    let txt;
    if (msg.error_code === 'incomplete_transfer') {
      txt = msg.message || ERRORS.deviceLost;
    } else {
      txt = (msg.message || '').toLowerCase().includes('time') ? ERRORS.timeout : (msg.message || ERRORS.deviceLost);
    }
    setMeasureState('error', txt);
  }
}

async function initGateway() {
  setConnectionChip('connecting');
  try {
    const [health, info, sessions, cfgAck] = await Promise.all([
      apiRequest('/api/v1/health'),
      apiRequest('/api/v1/device/info'),
      apiRequest('/api/v1/sessions'),
      apiRequest('/api/v1/device/config'),
    ]);
    state.demoMode = Boolean(health.demo_mode);
    state.serviceMode = Boolean(health.service_mode);

    const demoBanner = document.getElementById('demo-mode-banner');
    if (demoBanner) demoBanner.hidden = !state.demoMode;
    renderSettingsPanel(cfgAck, null);
    setModeChip(state.demoMode);
    const presetWrap = document.getElementById('demo-preset-wrap');
    if (presetWrap) presetWrap.hidden = !state.demoMode;
    const demoBtn = document.getElementById('device-demo-btn');
    if (demoBtn) demoBtn.hidden = !state.demoMode;
    const svcCard = document.getElementById('service-calibration-card');
    if (svcCard) svcCard.hidden = !state.serviceMode;

    const footerEl = document.getElementById('footer-disclaimer');
    if (footerEl) footerEl.textContent = health.mandatory_disclaimer || MANDATORY_DISCLAIMER_TEXT;
    const resDisc = document.getElementById('result-disclaimer');
    if (resDisc) resDisc.textContent = health.mandatory_disclaimer || MANDATORY_DISCLAIMER_TEXT;

    const dot = document.getElementById('gateway-status-dot');
    const lbl = document.getElementById('gateway-status-label');
    if (dot) dot.style.background = 'var(--status-ok)';
    if (lbl) lbl.textContent = info.connected ? STRINGS.gatewayConnected : 'Not connected';

    updateDeviceFooter(info);
    setMeasureState(info.connected ? 'ready' : 'no_device');
    if (sessions.length > 0) {
      const last = sessions[sessions.length - 1];
      state.sessionId = last.session_id;
      state.sessionHasTrials = Boolean(last.trial_count && last.trial_count > 0);
      const idEl = document.getElementById('subject-id-input');
      const handEl = document.getElementById('subject-hand-select');
      const fingerEl = document.getElementById('subject-finger-select');
      const noteEl = document.getElementById('subject-note-input');
      const consentEl = document.getElementById('subject-consent-checkbox');
      const opEl = document.getElementById('subject-operator-input');
      const hoodEl = document.getElementById('subject-hood-input');
      const luxEl = document.getElementById('subject-lux-input');
      const mstEl = document.getElementById('subject-mst-select');
      if (idEl && last.subject_code) idEl.value = last.subject_code;
      if (handEl && last.hand) handEl.value = last.hand;
      if (fingerEl && last.finger) fingerEl.value = last.finger;
      if (noteEl && last.notes) noteEl.value = last.notes;
      if (consentEl) consentEl.checked = Boolean(last.consent_verified);
      if (opEl && last.operator_id) opEl.value = last.operator_id;
      if (hoodEl && last.hood_id) hoodEl.value = last.hood_id;
      if (luxEl && last.ambient_light_lux != null) luxEl.value = String(last.ambient_light_lux);
      if (mstEl && last.mst_tone != null) mstEl.value = String(last.mst_tone);
    }
    const cfgHist = state.serviceMode ? await apiRequest('/api/v1/device/config/history').catch(() => []) : [];
    renderSettingsPanel(cfgAck, cfgHist);
    syncSubjectState();
    if (sessions.length > 0) {
      state.sessionSignature = computeSubjectSignature(state, state.subject);
    }
    if (state.serviceMode) {
      await loadSavedCalibration();
    }
    let wsDropped = false;
    const connectWs = () => {
      openGatewayWebSocket(
        handleGatewayEvent,
        () => {
          wsDropped = true;
          setConnectionChip('lost');
          setTimeout(connectWs, 3000);
        },
        async () => {
          if (!wsDropped) return;
          wsDropped = false;
          try {
            const devInfo = await apiRequest('/api/v1/device/info');
            updateDeviceFooter(devInfo);
            if (state.activeTrialId !== null) {
              const allTrials = await apiRequest('/api/v1/trials');
              const done = allTrials.find((t) => t.trial_id === state.activeTrialId);
              if (done) {
                const frames = await apiRequest(`/api/v1/trials/${done.trial_id}/frames`).catch(() => state.liveFrames);
                renderTrial(done, frames);
              }
            }
          } catch (_) {}
        },
      );
    };
    connectWs();
  } catch (_) {
    setConnectionChip('lost');
    setTrialChip('failed');
    const dot = document.getElementById('gateway-status-dot');
    const lbl = document.getElementById('gateway-status-label');
    if (dot) dot.style.background = 'var(--status-err)';
    if (lbl) lbl.textContent = STRINGS.gatewayOffline;
    setMeasureState('error', ERRORS.serverUnavailable);
    setTimeout(initGateway, 5000);
  }
}

document.querySelectorAll('.nav-btn').forEach((btn) => {
  btn.addEventListener('click', () => switchView(btn.dataset.view));
});

bindMeasureEvents();
bindRecordEvents((t, frames) => {
  renderTrial(t, frames);
  switchView('measure');
});
bindDeviceEvents();
bindHelpEvents(switchView);

renderGates(null);
initGateway();

const p = location.pathname.toLowerCase();
if (p.includes('records')) switchView('records');
else if (p.includes('device')) switchView('device');
else if (p.includes('help')) switchView('help');
