/**
 * Reactive UI state container for WANTWO qCRT.
 */

import { CONNECTION_CHIPS, STRINGS, TRIAL_CHIPS } from './strings.js';

export const state = {
  sessionId: null,
  sessionSignature: null,
  subject: {
    subjectCode: '',
    hand: 'left',
    finger: 'index',
    notes: '',
    consentVerified: false,
    operatorId: '',
    hoodId: '',
    ambientLightLux: null,
    mstTone: null,
  },
  trialSeq: 0,
  allTrials: [],
  historyFilter: 'all',
  currentTrial: null,
  currentFrames: [],
  liveFrames: [],
  activeTrialId: null,
  demoMode: false,
  serviceMode: false,
  subjectCollapsed: false,
  connectionState: 'not_connected',
  measureState: 'no_device',
  holdRemainingS: 5.0,
  holdTimerId: null,
  deviceInfo: null,
  deviceConfig: null,
  sessionHasTrials: false,
  g9Enabled: false,
  lastCalibration: null,
};

export function setConnectionChip(nextConn) {
  const key = CONNECTION_CHIPS[nextConn] ? nextConn : 'not_connected';
  state.connectionState = key;
  const spec = CONNECTION_CHIPS[key];
  const chip = document.getElementById('header-connection-chip');
  const icon = document.getElementById('header-connection-icon');
  const text = document.getElementById('header-connection-text');
  if (chip) chip.className = `status-chip status-chip--${spec.tone}`;
  if (icon) icon.textContent = spec.icon;
  if (text) text.textContent = spec.label;
}

export function setTrialChip(nextState) {
  let key = 'ready';
  if (nextState === 'rejected' || nextState === 'error' || nextState === 'failed' || nextState === 'incomplete') {
    key = 'failed';
  } else if (nextState === 'calculating' || nextState === 'analysing') {
    key = 'analysing';
  } else if (TRIAL_CHIPS[nextState]) {
    key = nextState;
  }
  const spec = TRIAL_CHIPS[key];
  const chip = document.getElementById('header-trial-chip');
  const icon = document.getElementById('header-trial-icon');
  const text = document.getElementById('header-trial-text');
  if (chip) chip.className = `status-chip status-chip--${spec.tone}`;
  if (icon) icon.textContent = spec.icon;
  if (text) text.textContent = spec.label;
}

export function setModeChip(isDemo) {
  const chip = document.getElementById('header-mode-chip');
  const text = document.getElementById('header-mode-text');
  if (text) text.textContent = STRINGS.modeDemoLabel;
  if (chip) chip.hidden = !isDemo;
}

export function showBanner(msg, isError = true) {
  const el = document.getElementById('status-banner');
  if (!el) return;
  if (!msg) {
    el.hidden = true;
    return;
  }
  el.className = isError ? 'banner banner--err' : 'banner';
  el.textContent = msg;
  el.hidden = false;
}
