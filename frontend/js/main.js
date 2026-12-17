/**
 * Application entry point wiring navigation, gateway state, and view modules.
 */

import { apiRequest, openGatewayWebSocket } from './api.js';
import { showBanner, state } from './state.js';
import { MANDATORY_DISCLAIMER_TEXT, STRINGS, VIEW_META } from './strings.js';
import { bindDeviceEvents, updateDeviceFooter } from './views/device.js';
import { bindHelpEvents } from './views/help.js';
import { bindLegacyEvents, runBenchCalibration, runEvaluationBatch } from './views/legacy.js';
import { bindMeasureEvents, renderGates, renderTrial } from './views/measure.js';
import { bindRecordEvents, loadHistory } from './views/records.js';

export function switchView(viewName) {
  showBanner('');
  const target = VIEW_META[viewName] ? viewName : 'runner';
  Object.keys(VIEW_META).forEach((v) => {
    const viewEl = document.getElementById(`view-${v}`);
    const topEl = document.getElementById(`topbar-${v}`);
    if (viewEl) viewEl.hidden = (v !== target);
    if (topEl) topEl.hidden = (v !== target);
  });
  document.getElementById('page-title').textContent = VIEW_META[target].title;
  document.getElementById('header-badge-text').textContent = VIEW_META[target].badge;
  document.getElementById('sub-banner-tag').textContent = VIEW_META[target].tag;

  document.querySelectorAll('.nav-btn').forEach((b) => {
    const active = b.dataset.view === target;
    b.setAttribute('aria-current', active ? 'page' : 'false');
    b.className = active
      ? 'nav-btn text-left flex items-center gap-2.5 px-3 py-2 rounded bg-light-primary text-light-on-primary transition-colors duration-state-change'
      : 'nav-btn text-left flex items-center gap-2.5 px-3 py-2 rounded text-light-on-surface-variant hover:bg-light-surface-container hover:text-light-on-surface transition-colors duration-state-change';
  });

  if (target === 'history') {
    loadHistory((t, frames) => {
      renderTrial(t, frames);
      switchView('runner');
    });
  }
  if (target === 'analysis' && !state.benchLoaded) runEvaluationBatch(30);
  if (target === 'calibration' && !state.lastCalibration) runBenchCalibration();
}

async function initGateway() {
  try {
    const [health, info, sessions] = await Promise.all([
      apiRequest('/api/v1/health'),
      apiRequest('/api/v1/device/info'),
      apiRequest('/api/v1/sessions'),
    ]);
    document.getElementById('mandatory-disclaimer-banner').textContent =
      health.mandatory_disclaimer || MANDATORY_DISCLAIMER_TEXT;
    document.getElementById('gateway-status-dot').className = 'inline-block w-2 h-2 rounded-full bg-light-primary';
    document.getElementById('gateway-status-label').textContent = STRINGS.gatewayConnected;
    updateDeviceFooter(info);
    if (sessions.length > 0) state.sessionId = sessions[sessions.length - 1].session_id;
    openGatewayWebSocket((msg) => {
      if (msg.event === 'trial_completed' && msg.trial) {
        document.getElementById('sub-banner-tag').textContent = `VERIFIED · TRIAL #${msg.trial.trial_id}`;
      }
    });
  } catch (_) {
    document.getElementById('gateway-status-dot').className = 'inline-block w-2 h-2 rounded-full bg-light-error';
    document.getElementById('gateway-status-label').textContent = STRINGS.gatewayOffline;
    showBanner(STRINGS.gatewayOfflineHint);
  }
}

document.querySelectorAll('.nav-btn').forEach((btn) => {
  btn.addEventListener('click', () => switchView(btn.dataset.view));
});

bindMeasureEvents();
bindRecordEvents((t, frames) => {
  renderTrial(t, frames);
  switchView('runner');
});
bindDeviceEvents();
bindHelpEvents(switchView);
bindLegacyEvents();

renderGates(null);
initGateway();

const p = location.pathname.toLowerCase();
if (p.includes('trialhistory')) switchView('history');
else if (p.includes('analysisablations')) switchView('analysis');
else if (p.includes('devicecalibration')) switchView('calibration');
else if (p.includes('howitworks')) switchView('how-it-works');
