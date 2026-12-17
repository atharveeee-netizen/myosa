/**
 * Application entry point wiring Measure, Records, Device, and Help navigation.
 */

import { apiRequest, openGatewayWebSocket } from './api.js';
import { showBanner, state } from './state.js';
import { MANDATORY_DISCLAIMER_TEXT, STRINGS, VIEW_META } from './strings.js';
import { bindDeviceEvents, updateDeviceFooter } from './views/device.js';
import { bindHelpEvents } from './views/help.js';
import { bindMeasureEvents, renderGates, renderTrial } from './views/measure.js';
import { bindRecordEvents, loadHistory } from './views/records.js';

export function switchView(viewName) {
  showBanner('');
  const target = VIEW_META[viewName] ? viewName : 'measure';
  Object.keys(VIEW_META).forEach((v) => {
    const viewEl = document.getElementById(`view-${v}`);
    const topEl = document.getElementById(`topbar-${v}`);
    if (viewEl) viewEl.hidden = (v !== target);
    if (topEl) topEl.hidden = (v !== target);
  });

  const titleEl = document.getElementById('page-title');
  if (titleEl) titleEl.textContent = VIEW_META[target].title;
  const badgeEl = document.getElementById('header-badge-text');
  if (badgeEl) badgeEl.textContent = VIEW_META[target].badge;
  const tagEl = document.getElementById('sub-banner-tag');
  if (tagEl) tagEl.textContent = VIEW_META[target].tag;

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

async function initGateway() {
  try {
    const [health, info, sessions] = await Promise.all([
      apiRequest('/api/v1/health'),
      apiRequest('/api/v1/device/info'),
      apiRequest('/api/v1/sessions'),
    ]);
    const bannerEl = document.getElementById('mandatory-disclaimer-banner');
    if (bannerEl) bannerEl.textContent = health.mandatory_disclaimer || MANDATORY_DISCLAIMER_TEXT;
    const footerEl = document.getElementById('footer-disclaimer');
    if (footerEl) footerEl.textContent = health.mandatory_disclaimer || MANDATORY_DISCLAIMER_TEXT;

    document.getElementById('gateway-status-dot').className = 'inline-block w-2 h-2 rounded-full bg-light-primary';
    document.getElementById('gateway-status-label').textContent = STRINGS.gatewayConnected;
    const svcCard = document.getElementById('service-calibration-card');
    if (svcCard) svcCard.hidden = !health.service_mode;
    updateDeviceFooter(info);
    if (sessions.length > 0) state.sessionId = sessions[sessions.length - 1].session_id;
    openGatewayWebSocket((msg) => {
      if (msg.event === 'trial_completed' && msg.trial) {
        const sub = document.getElementById('sub-banner-tag');
        if (sub) sub.textContent = `VERIFIED · #${msg.trial.trial_id}`;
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
