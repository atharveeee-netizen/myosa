/**
 * Clinical Records table, date/quality filters, detail drawer, and CSV / Advanced Parquet export.
 */

import { apiRequest, ensureSession, fetchSessionDownload } from '../api.js';
import { showBanner, state } from '../state.js';
import { GATE_META, MANDATORY_DISCLAIMER_TEXT, STRINGS } from '../strings.js';
import { formatReviewDifference } from './measure.js';

let selectedDrawerTrial = null;
let selectedDrawerFrames = [];
let drawerOpenerEl = null;
let loadingDrawer = false;

function formatRecordTime(isoStr) {
  if (!isoStr) return '--';
  try {
    const d = new Date(isoStr);
    return d.toLocaleString([], { year: 'numeric', month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit' });
  } catch (_) {
    return isoStr;
  }
}

function formatHandFinger(trial) {
  const parts = [];
  if (trial.hand) parts.push(trial.hand.charAt(0).toUpperCase() + trial.hand.slice(1));
  if (trial.finger) parts.push(trial.finger.charAt(0).toUpperCase() + trial.finger.slice(1));
  return parts.length > 0 ? parts.join(' / ') : '—';
}

function matchesDateFilter(trial, dateMode) {
  if (!dateMode || dateMode === 'all' || !trial.created_at) return true;
  const tMs = Date.parse(trial.created_at);
  if (Number.isNaN(tMs)) return true;
  const now = new Date();
  if (dateMode === 'today') {
    const startOfDay = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
    return tMs >= startOfDay;
  }
  if (dateMode === '7d') {
    return tMs >= now.getTime() - 7 * 24 * 60 * 60 * 1000;
  }
  return true;
}

function drawDrawerCurve(trial, frames) {
  const pathEl = document.getElementById('record-drawer-curve');
  if (!pathEl) return;
  if (!frames || frames.length < 6) {
    pathEl.setAttribute('d', '');
    return;
  }
  const chKey = (trial.primary_channel || 'C').toLowerCase();
  const tOrigin = frames[0].timestamp_us;
  const t0 = trial.t0_s || 0;
  const darkFrames = frames.filter((f) => (f.flags & 0x01) === 0);
  const darkMean = darkFrames.length > 0 ? darkFrames.reduce((a, f) => a + f[chKey], 0) / darkFrames.length : 0;
  const baseFrames = frames.filter((f) => (f.flags & 0x01) !== 0 && (f.timestamp_us - tOrigin) * 1e-6 < 2.0);
  const recFrames = frames.filter((f) => (f.flags & 0x01) !== 0 && (f.timestamp_us - tOrigin) * 1e-6 >= t0);
  if (baseFrames.length === 0 || recFrames.length < 4) {
    pathEl.setAttribute('d', '');
    return;
  }
  const iBase = baseFrames.reduce((a, f) => a + (f[chKey] - darkMean), 0) / baseFrames.length;
  const iRel = recFrames.slice(0, 2).reduce((a, f) => a + (f[chKey] - darkMean), 0) / Math.min(2, recFrames.length);
  const denom = Math.abs(iRel - iBase) > 1 ? iRel - iBase : 1;
  const pts = [];
  for (let i = 0; i < recFrames.length; i += 4) {
    const dt = (recFrames[i].timestamp_us - tOrigin) * 1e-6 - t0;
    if (dt < 0 || dt > 10.0) continue;
    const nVal = (recFrames[i][chKey] - darkMean - iBase) / denom;
    const x = 36 + (dt / 10.0) * 614;
    const y = 155 - Math.max(-0.08, Math.min(1.12, nVal)) * 135;
    pts.push(`${pts.length === 0 ? 'M' : 'L'} ${x.toFixed(1)} ${y.toFixed(1)}`);
  }
  pathEl.setAttribute('d', pts.join(' '));
}

function closeRecordDrawer() {
  const drawer = document.getElementById('record-detail-drawer');
  if (drawer) drawer.hidden = true;
  selectedDrawerTrial = null;
  selectedDrawerFrames = [];
  if (drawerOpenerEl && typeof drawerOpenerEl.focus === 'function') {
    drawerOpenerEl.focus();
  }
  drawerOpenerEl = null;
}

function openRecordDrawer(trial, frames, openerEl = null) {
  selectedDrawerTrial = trial;
  selectedDrawerFrames = frames;
  drawerOpenerEl = openerEl || document.activeElement;
  const drawer = document.getElementById('record-detail-drawer');
  if (!drawer) return;

  document.getElementById('record-drawer-title').textContent = `Measurement #${String(trial.trial_id).padStart(3, '0')}`;
  document.getElementById('record-drawer-subject').textContent = trial.subject_code || '--';
  document.getElementById('record-drawer-location').textContent = formatHandFinger(trial);
  document.getElementById('record-drawer-time').textContent = formatRecordTime(trial.created_at);
  document.getElementById('record-drawer-refill').textContent =
    trial.t90_optical_s != null ? `${trial.t90_optical_s.toFixed(2)} s` : 'Not available';
  document.getElementById('record-drawer-range').textContent =
    trial.fit_ci_low_s != null ? `${trial.fit_ci_low_s.toFixed(2)} – ${trial.fit_ci_high_s.toFixed(2)} s` : '--';
  const drawerQ = trial.quality_label || (trial.passed ? STRINGS.qualityGood : STRINGS.qualityRejected);
  document.getElementById('record-drawer-quality').textContent = drawerQ;
  const needsReview = trial.review_status === 'needs review' || trial.device_host_agree === false;
  const revEl = document.getElementById('record-drawer-review');
  const revDet = document.getElementById('record-drawer-review-details');
  const gatesEl = document.getElementById('record-drawer-gates');
  if (revEl) revEl.textContent = needsReview ? STRINGS.needsReviewLabel : STRINGS.reviewOkLabel;
  if (gatesEl) {
    const mask = trial.failed_gate_mask || 0;
    const msgs = !trial.passed
      ? GATE_META.filter((m) => (mask & m.bit) !== 0 && (!m.optional || state.g9Enabled)).map((m) => m.message)
      : [];
    if (msgs.length > 0) {
      gatesEl.textContent = msgs.join(' · ');
      gatesEl.hidden = false;
    } else {
      gatesEl.textContent = '';
      gatesEl.hidden = true;
    }
  }
  if (revDet) {
    if (needsReview) {
      revDet.textContent = formatReviewDifference(trial);
      revDet.hidden = false;
    } else {
      revDet.textContent = '';
      revDet.hidden = true;
    }
  }
  document.getElementById('record-drawer-config').textContent = trial.config_hash || '--';
  document.getElementById('record-drawer-notes').textContent = trial.notes || 'None';
  document.getElementById('record-drawer-disclaimer').textContent = trial.mandatory_disclaimer || MANDATORY_DISCLAIMER_TEXT;

  drawDrawerCurve(trial, frames);
  drawer.hidden = false;
  const closeBtn = document.getElementById('close-record-drawer-btn');
  if (closeBtn) closeBtn.focus();
}

export function renderHistoryRows() {
  const searchEl = document.getElementById('trial-search');
  const dateEl = document.getElementById('records-date-filter');
  const q = searchEl ? searchEl.value.trim().toLowerCase() : '';
  const dateMode = dateEl ? dateEl.value : 'all';
  const tbody = document.getElementById('history-tbody');
  const emptyCard = document.getElementById('records-empty-state');
  const tableWrap = document.getElementById('records-table-wrap');
  if (!tbody) return;
  tbody.replaceChildren();

  const mkTd = (text, cls = '') => {
    const td = document.createElement('td');
    if (cls) td.className = cls;
    td.textContent = text;
    return td;
  };

  const filtered = state.allTrials.filter((t) => {
    if (state.historyFilter === 'pass' && !t.passed) return false;
    if (state.historyFilter === 'fail' && t.passed) return false;
    if (!matchesDateFilter(t, dateMode)) return false;
    if (q) {
      const hay = `${t.subject_code || ''} ${t.notes || ''} ${t.hand || ''} ${t.finger || ''}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  if (emptyCard) emptyCard.hidden = filtered.length > 0;
  if (tableWrap) tableWrap.hidden = filtered.length === 0;

  filtered.forEach((t) => {
    const qLabel = t.quality_label || (t.passed ? STRINGS.qualityGood : STRINGS.qualityRejected);
    const needsReview = t.review_status === 'needs review' || t.device_host_agree === false;
    const isFail = !t.passed || qLabel === STRINGS.qualityRejected;
    const isFair = !isFail && (qLabel === STRINGS.qualityFair || needsReview);
    const tr = document.createElement('tr');
    tr.className = 'is-clickable';
    tr.tabIndex = 0;
    tr.setAttribute('role', 'button');
    tr.setAttribute('aria-label', `Inspect measurement ${t.trial_id} for ${t.subject_code || 'subject'}`);

    const qualityTd = document.createElement('td');
    const chip = document.createElement('span');
    chip.className = `status-chip ${isFail ? 'status-chip--err' : (isFair ? 'status-chip--warn' : 'status-chip--ok')}`;
    const icon = document.createElement('span');
    icon.className = 'material-symbols-outlined text-[16px]';
    icon.setAttribute('aria-hidden', 'true');
    icon.textContent = needsReview ? 'warning' : (isFail ? 'warning' : (isFair ? 'info' : 'check_circle'));
    const lbl = document.createElement('span');
    lbl.textContent = needsReview ? `${qLabel} (${STRINGS.needsReviewLabel})` : qLabel;
    chip.append(icon, lbl);
    qualityTd.appendChild(chip);

    tr.append(
      mkTd(formatRecordTime(t.created_at), 'tabular-nums'),
      mkTd(String(t.subject_code || '--'), 'id-code'),
      mkTd(formatHandFinger(t)),
      mkTd(t.t90_optical_s != null ? `${t.t90_optical_s.toFixed(2)} s` : '--', 'font-bold tabular-nums'),
      mkTd(t.fit_ci_low_s != null ? `${t.fit_ci_low_s.toFixed(2)} – ${t.fit_ci_high_s.toFixed(2)} s` : '--', 'tabular-nums'),
      qualityTd,
    );

    const activateRow = async () => {
      if (loadingDrawer) return;
      loadingDrawer = true;
      try {
        const frames = await apiRequest(`/api/v1/trials/${t.trial_id}/frames`);
        openRecordDrawer(t, frames, tr);
      } catch (e) {
        showBanner(e.message);
      } finally {
        loadingDrawer = false;
      }
    };
    tr.addEventListener('click', activateRow);
    tr.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter' || ev.key === ' ') {
        ev.preventDefault();
        activateRow();
      }
    });
    tbody.appendChild(tr);
  });
}

export function renderSessionSummary(summary) {
  const card = document.getElementById('records-session-summary');
  const countsEl = document.getElementById('records-summary-counts');
  const medianEl = document.getElementById('records-summary-median');
  const topEl = document.getElementById('records-summary-top-reason');
  if (!card || !countsEl || !medianEl || !topEl) return;

  if (!summary || !summary.total_trials) {
    card.hidden = true;
    return;
  }
  countsEl.textContent = `${summary.accepted_count} accepted · ${summary.rejected_count} rejected`;
  medianEl.textContent =
    summary.median_refill_s != null
      ? `Median refill ${summary.median_refill_s.toFixed(2)} s (${summary.min_refill_s.toFixed(2)}–${summary.max_refill_s.toFixed(2)} s)`
      : 'Median refill --';
  const topReason =
    Array.isArray(summary.top_rejection_reasons) && summary.top_rejection_reasons.length > 0
      ? `Most frequent issue: ${summary.top_rejection_reasons[0].reason} (${summary.top_rejection_reasons[0].count})`
      : '';
  topEl.textContent = topReason;
  card.hidden = false;
}

export async function loadHistory() {
  try {
    const trials = await apiRequest('/api/v1/trials');
    state.allTrials = trials;
    const allBtn = document.querySelector('.filter-btn[data-filter="all"]');
    if (allBtn) allBtn.textContent = `All (${trials.length})`;
    renderHistoryRows();
    const sid = state.sessionId || (trials.length > 0 ? trials[0].session_id : null);
    if (sid != null) {
      const summary = await apiRequest(`/api/v1/sessions/${sid}/summary`).catch(() => null);
      renderSessionSummary(summary);
    } else {
      renderSessionSummary(null);
    }
  } catch (e) {
    showBanner(e.message);
  }
}

export async function exportActiveSession(fmt, triggerBtn = null) {
  if (triggerBtn) triggerBtn.disabled = true;
  try {
    const sid =
      (selectedDrawerTrial && selectedDrawerTrial.session_id) ||
      (state.sessionId != null ? state.sessionId : null) ||
      (state.allTrials.length > 0 ? state.allTrials[0].session_id : await ensureSession(state));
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
    showBanner(`Exported ${filename}`, false);
  } catch (e) {
    showBanner(`Export failed: ${e.message}`);
  } finally {
    if (triggerBtn) triggerBtn.disabled = false;
  }
}

export function bindRecordEvents(onOpenInMeasure) {
  const csvMain = document.getElementById('export-csv-btn');
  const csvHist = document.getElementById('export-history-csv-btn');
  const pqBtn = document.getElementById('export-parquet-btn');
  if (csvMain) csvMain.addEventListener('click', () => exportActiveSession('csv', csvMain));
  if (csvHist) csvHist.addEventListener('click', () => exportActiveSession('csv', csvHist));
  if (pqBtn) pqBtn.addEventListener('click', () => exportActiveSession('parquet', pqBtn));

  document.querySelectorAll('.filter-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.historyFilter = btn.dataset.filter;
      document.querySelectorAll('.filter-btn').forEach((b) => {
        b.className = 'filter-btn btn btn-secondary';
      });
      btn.className = 'filter-btn btn btn-primary';
      renderHistoryRows();
    });
  });

  const searchEl = document.getElementById('trial-search');
  if (searchEl) searchEl.addEventListener('input', renderHistoryRows);
  const dateEl = document.getElementById('records-date-filter');
  if (dateEl) dateEl.addEventListener('change', renderHistoryRows);

  const closeBtn = document.getElementById('close-record-drawer-btn');
  const drawer = document.getElementById('record-detail-drawer');
  if (closeBtn && drawer) {
    closeBtn.addEventListener('click', closeRecordDrawer);
    drawer.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape') {
        ev.preventDefault();
        closeRecordDrawer();
        return;
      }
      if (ev.key === 'Tab') {
        const focusables = drawer.querySelectorAll('button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])');
        if (focusables.length > 0) {
          const first = focusables[0];
          const last = focusables[focusables.length - 1];
          if (ev.shiftKey && document.activeElement === first) {
            ev.preventDefault();
            last.focus();
          } else if (!ev.shiftKey && document.activeElement === last) {
            ev.preventDefault();
            first.focus();
          }
        }
      }
    });
  }
  const openBtn = document.getElementById('record-drawer-open-btn');
  if (openBtn && drawer) {
    openBtn.addEventListener('click', () => {
      const trialCopy = selectedDrawerTrial;
      const framesCopy = selectedDrawerFrames;
      closeRecordDrawer();
      if (trialCopy && onOpenInMeasure) {
        onOpenInMeasure(trialCopy, framesCopy);
      }
    });
  }
}
