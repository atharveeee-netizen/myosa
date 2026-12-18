/**
 * Header status chips. Text always comes from live state, never from fixed per-view labels.
 */

import { state } from './state.js';
import { MEASURE_STATES } from './strings.js';

export function connectionLabel(info) {
  if (!info || !info.connected) return 'Not connected';
  const isDemo = Boolean(info.demo_mode) && info.mode !== 'ble' && info.mode !== 'file_replay';
  return isDemo ? 'Demo sensor' : 'Sensor connected';
}

export function trialLabel(measureState) {
  const spec = MEASURE_STATES[measureState];
  return spec ? spec.chip : 'Ready';
}

export function updateStatusChips() {
  const connChip = document.getElementById('header-connection-chip');
  if (connChip) connChip.setAttribute('title', connectionLabel(state.deviceInfo));
  const trialChip = document.getElementById('header-trial-chip');
  if (trialChip) trialChip.setAttribute('title', trialLabel(state.measureState));
}
