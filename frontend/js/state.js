/**
 * Reactive UI state container for WANTWO qCRT.
 */

export const state = {
  sessionId: null,
  sessionSignature: null,
  subject: {
    subjectCode: '',
    hand: 'left',
    finger: 'index',
    notes: '',
    consentVerified: false,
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
  measureState: 'no_device',
  holdRemainingS: 5.0,
  holdTimerId: null,
  deviceInfo: null,
  g9Enabled: false,
  lastCalibration: null,
};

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
