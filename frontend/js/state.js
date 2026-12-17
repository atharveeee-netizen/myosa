/**
 * Reactive UI state container for WANTWO qCRT.
 */

export const state = {
  sessionId: null,
  trialSeq: 0,
  allTrials: [],
  historyFilter: 'all',
  currentTrial: null,
  currentFrames: [],
  deviceInfo: null,
  g9Enabled: false,
  lastCalibration: null,
  benchLoaded: false,
};

export function showBanner(msg) {
  const el = document.getElementById('status-banner');
  if (!el) return;
  if (!msg) {
    el.hidden = true;
    return;
  }
  el.textContent = msg;
  el.hidden = false;
}
