/**
 * Local gateway REST and WebSocket client.
 */

export async function apiRequest(url, opts = {}) {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || `Request error (${res.status})`);
  }
  return res.json();
}

export async function fetchSessionDownload(sessionId, fmt) {
  const url = `/api/v1/exports/${sessionId}/download?fmt=${encodeURIComponent(fmt)}`;
  const res = await fetch(url);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: `Request error (${res.status})` }));
    throw new Error(err.detail || `Request error (${res.status})`);
  }
  return res;
}

export async function ensureSession(state, subjectMeta = null) {
  const meta = subjectMeta || state.subject;
  if (!meta || !/^[A-Za-z0-9_-]{1,32}$/.test(meta.subjectCode || '')) {
    throw new Error('Enter a valid pseudonymous Subject ID (letters, numbers, - or _) first.');
  }
  const srcType = state.demoMode ? 'demo' : 'ble';
  if (srcType === 'ble' && !meta.consentVerified) {
    throw new Error('Confirm participant consent before measuring on a Bluetooth sensor.');
  }
  const sig = `${meta.subjectCode}|${srcType}|${meta.hand || ''}|${meta.finger || ''}|${Boolean(meta.consentVerified)}|${meta.notes || ''}`;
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
    }),
  });
  state.sessionId = sess.session_id;
  state.sessionSignature = sig;
  return state.sessionId;
}

export function openGatewayWebSocket(onMessage) {
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  try {
    const ws = new WebSocket(`${proto}//${location.host}/api/v1/ws`);
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (onMessage) onMessage(msg);
      } catch (_) {}
    };
    return ws;
  } catch (_) {
    return null;
  }
}
