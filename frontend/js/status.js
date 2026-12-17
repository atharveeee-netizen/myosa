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
  const badgeEl = document.getElementById('header-badge-text');
  if (badgeEl) badgeEl.textContent = connectionLabel(state.deviceInfo);
  const tagEl = document.getElementById('sub-banner-tag');
  if (tagEl) tagEl.textContent = trialLabel(state.measureState);
}
