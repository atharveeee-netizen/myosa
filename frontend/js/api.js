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

export async function ensureSession(state) {
  if (state.sessionId !== null) return state.sessionId;
  const sess = await apiRequest('/api/v1/sessions', {
    method: 'POST',
    body: JSON.stringify({
      subject_code: 'SUBJECT_01',
      source_type: 'demo',
      consent_verified: false,
      mst_tone: 4,
      notes: 'Active trial session',
    }),
  });
  state.sessionId = sess.session_id;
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
