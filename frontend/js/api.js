/**
 * Local gateway REST and WebSocket client with plain-language error mapping.
 */

import { ERRORS } from './strings.js';

export function friendlyError(status, detail = '', errorCode = '') {
  const low = `${errorCode} ${detail}`.toLowerCase();
  if (errorCode === 'bluetooth_off' || low.includes('bluetooth') || low.includes('bleak')) {
    return ERRORS.bluetoothOff;
  }
  if (low.includes('disconnect') || low.includes('connection lost') || low.includes('not connected')) {
    return ERRORS.deviceLost;
  }
  if (low.includes('timed out') || low.includes('timeout')) {
    return ERRORS.timeout;
  }
  if (low.includes('consent')) {
    return ERRORS.consentRequired;
  }
  if (status === 403) {
    return detail || 'This action is restricted in the active gateway mode.';
  }
  if (status === 409) {
    return low.includes('progress')
      ? 'A measurement is already in progress.'
      : ERRORS.noDevice;
  }
  if (status === 422 || status === 400) {
    return 'Please check the entered details and try again.';
  }
  if (status === 503 || status === 0) {
    return ERRORS.serverUnavailable;
  }
  return 'An unexpected measurement issue occurred. Please check the sensor and try again.';
}

export async function apiRequest(url, opts = {}) {
  let res;
  try {
    res = await fetch(url, {
      headers: { 'Content-Type': 'application/json' },
      ...opts,
    });
  } catch (_) {
    throw new Error(ERRORS.serverUnavailable);
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: '' }));
    throw new Error(friendlyError(res.status, err.detail || '', err.error_code || ''));
  }
  return res.json();
}

export async function fetchSessionDownload(sessionId, fmt) {
  let res;
  try {
    const url = `/api/v1/exports/${sessionId}/download?fmt=${encodeURIComponent(fmt)}`;
    res = await fetch(url);
  } catch (_) {
    throw new Error(ERRORS.serverUnavailable);
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: '' }));
    throw new Error(friendlyError(res.status, err.detail || '', err.error_code || ''));
  }
  return res;
}

export function computeSubjectSignature(state, subjectMeta = null) {
  const meta = subjectMeta || state.subject;
  if (!meta) return '';
  const srcType = state.demoMode && (!state.deviceInfo || state.deviceInfo.mode !== 'ble') ? 'demo' : 'ble';
  return [
    meta.subjectCode || '',
    srcType,
    meta.hand || '',
    meta.finger || '',
    Boolean(meta.consentVerified),
    meta.notes || '',
    meta.operatorId || '',
    meta.hoodId || '',
    meta.ambientLightLux ?? '',
    meta.mstTone ?? '',
  ].join('|');
}

export async function ensureSession(state, subjectMeta = null) {
  const meta = subjectMeta || state.subject;
  if (!meta || !/^[A-Za-z0-9_-]{1,32}$/.test(meta.subjectCode || '')) {
    throw new Error('Enter a valid pseudonymous Subject ID (letters, numbers, - or _) first.');
  }
  const srcType = state.demoMode && (!state.deviceInfo || state.deviceInfo.mode !== 'ble') ? 'demo' : 'ble';
  if (srcType === 'ble' && !meta.consentVerified) {
    throw new Error(ERRORS.consentRequired);
  }
  const sig = computeSubjectSignature(state, meta);
  if (state.sessionId !== null && state.sessionSignature === sig) {
    return state.sessionId;
  }
  const sess = await apiRequest('/api/v1/sessions', {
    method: 'POST',
    body: JSON.stringify({
      subject_code: meta.subjectCode,
      source_type: srcType,
      consent_verified: Boolean(meta.consentVerified),
      hand: meta.hand || null,
      finger: meta.finger || null,
      notes: meta.notes || null,
      operator_id: meta.operatorId || null,
      hood_id: meta.hoodId || null,
      ambient_light_lux: meta.ambientLightLux != null ? meta.ambientLightLux : null,
      mst_tone: meta.mstTone != null ? meta.mstTone : null,
    }),
  });
  state.sessionId = sess.session_id;
  state.sessionSignature = sig;
  return state.sessionId;
}

export function openGatewayWebSocket(onMessage, onClose = null, onOpen = null) {
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  try {
    const ws = new WebSocket(`${proto}//${location.host}/api/v1/ws`);
    let keepaliveId = null;
    ws.onopen = () => {
      if (keepaliveId) clearInterval(keepaliveId);
      keepaliveId = setInterval(() => {
        if (ws.readyState === 1) ws.send('ping');
      }, 20000);
      if (onOpen) onOpen();
    };
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (onMessage) onMessage(msg);
      } catch (_) {}
    };
    ws.onclose = () => {
      if (keepaliveId) {
        clearInterval(keepaliveId);
        keepaliveId = null;
      }
      if (onClose) onClose();
    };
    return ws;
  } catch (_) {
    return null;
  }
}
