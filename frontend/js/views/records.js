/**
 * Trial History / Records table and export handlers.
 */

import { apiRequest, ensureSession, fetchSessionDownload } from '../api.js';
import { showBanner, state } from '../state.js';

export function renderHistoryRows(onSelectTrial) {
  const searchEl = document.getElementById('trial-search');
  const q = searchEl ? searchEl.value.trim().toLowerCase() : '';
  const tbody = document.getElementById('history-tbody');
  if (!tbody) return;
  tbody.replaceChildren();

  const mkTd = (text, cls) => {
    const td = document.createElement('td');
    td.className = cls;
    td.textContent = text;
    return td;
  };

  state.allTrials
    .filter((t) => {
      if (state.historyFilter === 'pass' && !t.passed) return false;
      if (state.historyFilter === 'fail' && t.passed) return false;
      if (state.historyFilter === 'ble' && t.source_type !== 'ble') return false;
      if (q && !`${t.trial_id} ${t.subject_code} ${t.primary_failed_gate || ''} ${t.config_hash}`.toLowerCase().includes(q)) {
        return false;
      }
      return true;
    })
    .forEach((t) => {
      const isFail = !t.passed;
      const tr = document.createElement('tr');
      tr.className = 'hover:bg-light-surface-container-low cursor-pointer transition-colors duration-state-change';
      const subjText = `${t.subject_code}${t.mst_tone ? ` (MST-${String(t.mst_tone).padStart(2, '0')})` : ''}`;
      const gateTd = document.createElement('td');
      gateTd.className = 'px-4 py-3';
      const gateBadge = document.createElement('span');
      gateBadge.className = `inline-flex items-center px-2 py-0.5 rounded font-mono text-mono-sm ${
        isFail
          ? 'bg-light-error-container text-light-on-error-container'
          : 'bg-light-surface-container-high text-light-on-surface border border-light-outline-variant'
      }`;
      gateBadge.textContent = isFail ? `FAIL ${t.primary_failed_gate || ''}` : '9/9';
      gateTd.appendChild(gateBadge);

      tr.append(
        mkTd(`#${String(t.trial_id).padStart(3, '0')}`, 'px-4 py-3 font-mono text-mono-md text-light-on-surface tabular-nums'),
        mkTd(subjText, 'px-4 py-3 font-mono text-mono-md text-light-on-surface'),
        mkTd(String(t.source_type || ''), 'px-4 py-3 font-body text-body-md text-light-on-surface-variant'),
        mkTd(t.primary_channel || '—', 'px-4 py-3 font-mono text-mono-md text-light-on-surface'),
        mkTd(t.t90_optical_s != null ? `${t.t90_optical_s.toFixed(2)} s` : 'NO t90', 'px-4 py-3 font-mono text-mono-md text-light-on-surface tabular-nums font-semibold'),
        mkTd(t.fit_ci_low_s != null ? `[${t.fit_ci_low_s.toFixed(2)}, ${t.fit_ci_high_s.toFixed(2)}] s` : 'Rejected', 'px-4 py-3 font-mono text-mono-sm text-light-on-surface-variant tabular-nums'),
        gateTd,
        mkTd(`${t.crc_verified ? 'OK' : 'ERR'} · ${t.config_hash}`, 'px-4 py-3 font-mono text-mono-sm text-light-on-surface-variant tabular-nums'),
      );

      tr.addEventListener('click', async () => {
        const frames = await apiRequest(`/api/v1/trials/${t.trial_id}/frames`);
        onSelectTrial(t, frames);
      });
      tbody.appendChild(tr);
    });
}

export async function loadHistory(onSelectTrial) {
  try {
    const trials = await apiRequest('/api/v1/trials');
    state.allTrials = trials;
    const total = trials.length;
    const passed = trials.filter((t) => t.passed).length;
    const failed = total - passed;
    const demoCnt = trials.filter((t) => t.source_type !== 'ble' && t.source_type !== 'bench').length;
    const bleCnt = total - demoCnt;
    const crcCnt = trials.filter((t) => t.crc_verified).length;
    document.getElementById('hist-total-count').textContent = String(total);
    document.getElementById('hist-source-breakdown').textContent = `${demoCnt} Demo · ${bleCnt} Device`;
    document.getElementById('hist-pass-rate').textContent = total > 0 ? `${((passed / total) * 100).toFixed(1)}%` : '--%';
    document.getElementById('hist-pass-breakdown').textContent = `${passed} Passed · ${failed} Rejected`;
    document.getElementById('hist-crc-rate').textContent = total > 0 ? `${((crcCnt / total) * 100).toFixed(0)}%` : '100%';
    const allBtn = document.querySelector('.filter-btn[data-filter="all"]');
    if (allBtn) allBtn.textContent = `All (${total})`;
    renderHistoryRows(onSelectTrial);
  } catch (e) {
    showBanner(e.message);
  }
}

export async function exportActiveSession(fmt) {
  try {
    const sid = await ensureSession(state);
    const res = await fetchSessionDownload(sid, fmt);
    const blob = await res.blob();
    const disp = res.headers.get('content-disposition') || '';
    const match = disp.match(/filename="?([^"]+)"?/i);
    const filename = match ? match[1] : `session_${sid}_trials.${fmt === 'parquet' ? 'parquet' : 'csv'}`;
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = objUrl;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(objUrl), 2500);
    showBanner(`Exported ${filename} (pseudonymised dataset + datasheet available in exports)`);
  } catch (e) {
    showBanner(`Export failed: ${e.message}`);
  }
}

export function bindRecordEvents(onSelectTrial) {
  const csvMain = document.getElementById('export-csv-btn');
  const csvHist = document.getElementById('export-history-csv-btn');
  const pqBtn = document.getElementById('export-parquet-btn');
  if (csvMain) csvMain.addEventListener('click', () => exportActiveSession('csv'));
  if (csvHist) csvHist.addEventListener('click', () => exportActiveSession('csv'));
  if (pqBtn) pqBtn.addEventListener('click', () => exportActiveSession('parquet'));

  document.querySelectorAll('.filter-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.historyFilter = btn.dataset.filter;
      document.querySelectorAll('.filter-btn').forEach((b) => {
        b.className = 'filter-btn px-3 py-1.5 rounded bg-light-surface-container-low text-light-on-surface-variant border border-light-outline-variant hover:text-light-on-surface font-label text-label-sm transition-colors duration-state-change';
      });
      btn.className = 'filter-btn px-3 py-1.5 rounded bg-light-primary text-light-on-primary font-label text-label-sm transition-colors duration-state-change';
      renderHistoryRows(onSelectTrial);
    });
  });

  const searchEl = document.getElementById('trial-search');
  if (searchEl) searchEl.addEventListener('input', () => renderHistoryRows(onSelectTrial));
}
