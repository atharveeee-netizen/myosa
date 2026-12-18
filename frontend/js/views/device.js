/**
 * Bluetooth device discovery, connection control, and measurement settings.
 */

import { apiRequest, ensureSession } from '../api.js';
import { parseCalibrationText } from '../calibration_input.js';
import { setConnectionChip, setModeChip, showBanner, state } from '../state.js';
import { ERRORS } from '../strings.js';
import { updateStatusChips } from '../status.js';

function formatLedPlain(ledMode) {
  if (ledMode === 'GREEN_525NM') return 'Green light (525 nm)';
  if (ledMode === 'OFF') return 'Light off';
  return 'White light (default)';
}

export function renderSettingsPanel(cfgAck = null, historyRows = null) {
  if (cfgAck) {
    state.deviceConfig = cfgAck;
    if (cfgAck.locked != null) state.sessionHasTrials = Boolean(cfgAck.locked);
    if (cfgAck.config) state.g9Enabled = Boolean(cfgAck.config.enable_g9_cold_hands);
  }
  const activeAck = cfgAck || state.deviceConfig || { config_hash: (state.deviceInfo && state.deviceInfo.config_hash) || '--', config: {} };
  const cfg = activeAck.config || {};

  const holdVal = Number(cfg.hold_duration_s != null ? cfg.hold_duration_s : 5.0);
  const ledVal = cfg.led_mode || 'WHITE';
  const g9Val = Boolean(cfg.enable_g9_cold_hands);

  const sumHold = document.getElementById('cfg-summary-hold');
  const sumLed = document.getElementById('cfg-summary-led');
  const sumG9 = document.getElementById('cfg-summary-g9');
  const sumHash = document.getElementById('cfg-summary-hash');
  const roNote = document.getElementById('device-settings-readonly-note');
  if (sumHold) sumHold.textContent = `${holdVal.toFixed(1)} s`;
  if (sumLed) sumLed.textContent = formatLedPlain(ledVal);
  if (sumG9) sumG9.textContent = g9Val ? 'Enabled' : 'Off (default)';
  if (sumHash) sumHash.textContent = activeAck.config_hash || '--';
  if (roNote) roNote.hidden = Boolean(state.serviceMode);

  const editWrap = document.getElementById('device-settings-edit');
  if (editWrap) editWrap.hidden = !state.serviceMode;

  const locked = Boolean(state.sessionHasTrials || (cfgAck && cfgAck.locked));
  const lockNotice = document.getElementById('settings-lock-notice');
  if (lockNotice) lockNotice.hidden = !locked;

  const holdEl = document.getElementById('cfg-hold-s');
  const ledEl = document.getElementById('cfg-led-mode');
  const g9El = document.getElementById('cfg-g9');
  const saveBtn = document.getElementById('save-cfg-btn');
  if (holdEl) {
    if (cfg.hold_duration_s != null) holdEl.value = String(cfg.hold_duration_s);
    holdEl.disabled = locked;
  }
  if (ledEl) {
    if (cfg.led_mode != null) ledEl.value = String(cfg.led_mode);
    ledEl.disabled = locked;
  }
  if (g9El) {
    g9El.value = g9Val ? 'true' : 'false';
    g9El.disabled = locked;
  }
  if (saveBtn) saveBtn.disabled = locked;

  if (Array.isArray(historyRows)) {
    const tbody = document.getElementById('cfg-history-tbody');
    if (tbody) {
      tbody.replaceChildren();
      [...historyRows].reverse().forEach((item) => {
        const tr = document.createElement('tr');
        const tdTime = document.createElement('td');
        tdTime.className = 'tabular-nums';
        tdTime.textContent = formatLastSeen(item.changed_at);
        const tdDesc = document.createElement('td');
        tdDesc.textContent = `${Number(item.hold_duration_s).toFixed(1)} s · ${formatLedPlain(item.led_mode)} · ${item.enable_g9_cold_hands ? 'Surface check On' : 'Surface check Off'}`;
        const tdCode = document.createElement('td');
        tdCode.className = 'id-code';
        tdCode.textContent = item.new_config_hash;
        tr.append(tdTime, tdDesc, tdCode);
        tbody.appendChild(tr);
      });
    }
  }
}

export async function refreshConfigHistory() {
  if (!state.serviceMode) return;
  try {
    const [cfgAck, hist] = await Promise.all([
      apiRequest('/api/v1/device/config'),
      apiRequest('/api/v1/device/config/history'),
    ]);
    renderSettingsPanel(cfgAck, hist);
  } catch (_) {}
}

function formatLastSeen(isoStr) {
  if (!isoStr) return 'Never';
  try {
    return new Date(isoStr).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  } catch (_) {
    return isoStr;
  }
}

export function updateDeviceFooter(info) {
  state.deviceInfo = info;
  updateStatusChips();
  const isConnected = Boolean(info.connected);
  const isLost = Boolean(info.lost) && !isConnected;
  const isDemo = Boolean(info.demo_mode) && info.mode !== 'ble' && info.mode !== 'file_replay';

  const demoBanner = document.getElementById('demo-mode-banner');
  if (demoBanner) demoBanner.hidden = !isDemo;
  setModeChip(isDemo);
  setConnectionChip(isConnected ? 'connected' : (isLost ? 'lost' : 'not_connected'));

  const chip = document.getElementById('device-status-chip');
  const icon = document.getElementById('device-status-icon');
  const chipText = document.getElementById('device-status-text');
  if (chip && icon && chipText) {
    if (isConnected) {
      chip.className = 'status-chip status-chip--ok';
      icon.textContent = isDemo ? 'science' : 'bluetooth_connected';
      chipText.textContent = 'Connected';
    } else if (isLost) {
      chip.className = 'status-chip status-chip--err';
      icon.textContent = 'link_off';
      chipText.textContent = 'Lost';
    } else {
      chip.className = 'status-chip status-chip--warn';
      icon.textContent = 'bluetooth_disabled';
      chipText.textContent = 'Not connected';
    }
  }

  const modeLabel = document.getElementById('device-mode-label');
  if (modeLabel) {
    modeLabel.textContent = isConnected
      ? `${info.name || info.mode} (${info.address || 'local'})`
      : (isLost ? 'Lost' : 'Not connected');
  }
  const fwEl = document.getElementById('device-fw-version');
  if (fwEl) fwEl.textContent = isConnected ? info.firmware_version || '--' : '--';
  const healthEl = document.getElementById('device-health-status');
  if (healthEl) {
    healthEl.textContent = isConnected ? (info.device_status || 'OK') : '--';
  }
  const lsEl = document.getElementById('device-last-seen');
  if (lsEl) lsEl.textContent = formatLastSeen(info.last_seen);
  const calDevEl = document.getElementById('svc-cal-device');
  if (calDevEl && !calDevEl.value.trim() && isConnected) {
    calDevEl.value = info.address || info.name || '';
  }

  const connBtn = document.getElementById('device-connect-btn');
  const discBtn = document.getElementById('device-disconnect-btn');
  if (connBtn) connBtn.hidden = isConnected;
  if (discBtn) discBtn.hidden = !isConnected;

  const footerDot = document.getElementById('gateway-status-dot');
  const footerLbl = document.getElementById('gateway-status-label');
  if (footerDot) {
    footerDot.style.background = isConnected ? 'var(--status-ok)' : 'var(--status-warn)';
  }
  if (footerLbl) {
    footerLbl.textContent = isConnected
      ? (isDemo ? 'Connected (Demo)' : `Connected: ${info.name || info.address || 'Sensor'}`)
      : 'Sensor disconnected';
  }
}

export async function scanBluetoothDevices() {
  const scanBtn = document.getElementById('device-scan-btn');
  const sel = document.getElementById('device-select');
  if (scanBtn) scanBtn.disabled = true;
  showBanner('');
  try {
    const res = await apiRequest('/api/v1/device/scan');
    if (sel) {
      sel.replaceChildren();
      const devices = res.devices || [];
      if (devices.length === 0) {
        const opt = document.createElement('option');
        opt.value = '';
        opt.textContent = 'No sensors found nearby — check power and retry Scan';
        sel.appendChild(opt);
      } else {
        devices.forEach((d) => {
          const opt = document.createElement('option');
          opt.value = d.address;
          const rssiText = d.rssi != null ? ` · Signal ${d.rssi} dBm` : '';
          opt.textContent = `${d.name} (${d.address})${rssiText}`;
          sel.appendChild(opt);
        });
      }
    }
  } catch (e) {
    showBanner(e.message || ERRORS.bluetoothOff);
  } finally {
    if (scanBtn) scanBtn.disabled = false;
  }
}

export function applyCalibrationSummary(rep) {
  if (!rep) return;
  const areaEl = document.getElementById('svc-cal-area');
  const r2El = document.getElementById('svc-cal-r2');
  const marginEl = document.getElementById('svc-cal-margin');
  const metaEl = document.getElementById('svc-cal-saved-meta');
  if (areaEl && rep.effective_piston_area_cm2 != null) {
    areaEl.textContent = `${Number(rep.effective_piston_area_cm2).toFixed(2)} cm²`;
  }
  if (r2El && rep.linearity_r2 != null) {
    r2El.textContent = Number(rep.linearity_r2).toFixed(4);
  }
  if (marginEl && rep.valve_margin_hpa != null) {
    const m = Number(rep.valve_margin_hpa);
    marginEl.textContent = `${m >= 0 ? '+' : ''}${m.toFixed(1)} hPa`;
  }
  if (metaEl) {
    metaEl.textContent = `${rep.operator_id || '--'} · ${rep.device_id || '--'} · ${formatLastSeen(rep.timestamp)}`;
  }
  state.lastCalibration = rep;
}

export async function loadSavedCalibration() {
  if (!state.serviceMode) return;
  try {
    const rows = await apiRequest('/api/v1/tools/calibrations');
    if (Array.isArray(rows) && rows.length > 0) {
      const latest = rows[0];
      const report = latest.report || {};
      applyCalibrationSummary({
        ...report,
        operator_id: latest.operator_id,
        device_id: latest.device_id,
        timestamp: latest.timestamp,
      });
    }
  } catch (_) {}
}

export async function connectSelectedDevice(explicitAddress = null) {
  const sel = document.getElementById('device-select');
  const connBtn = document.getElementById('device-connect-btn');
  const demoBtn = document.getElementById('device-demo-btn');
  const address = explicitAddress || (sel ? sel.value : '');
  if (!address) {
    showBanner('Scan and select a sensor before connecting.');
    return null;
  }
  const mode = address === 'DEMO-VIRTUAL' ? 'demo' : 'ble';
  setConnectionChip('connecting');
  if (connBtn) connBtn.disabled = true;
  if (demoBtn) demoBtn.disabled = true;
  try {
    const info = await apiRequest('/api/v1/device/connect', {
      method: 'POST',
      body: JSON.stringify({ mode, address_or_path: address, seed: 42 }),
    });
    updateDeviceFooter(info);
    return info;
  } catch (e) {
    setConnectionChip('not_connected');
    showBanner(e.message || 'Could not connect to sensor.');
    return null;
  } finally {
    if (connBtn) connBtn.disabled = false;
    if (demoBtn) demoBtn.disabled = false;
  }
}

export async function disconnectActiveDevice() {
  const discBtn = document.getElementById('device-disconnect-btn');
  if (discBtn) discBtn.disabled = true;
  try {
    const info = await apiRequest('/api/v1/device/disconnect', { method: 'POST' });
    updateDeviceFooter(info);
  } catch (e) {
    showBanner(e.message);
  } finally {
    if (discBtn) discBtn.disabled = false;
  }
}

export function bindDeviceEvents() {
  const scanBtn = document.getElementById('device-scan-btn');
  const connBtn = document.getElementById('device-connect-btn');
  const discBtn = document.getElementById('device-disconnect-btn');
  const demoBtn = document.getElementById('device-demo-btn');
  if (scanBtn) scanBtn.addEventListener('click', scanBluetoothDevices);
  if (connBtn) connBtn.addEventListener('click', () => connectSelectedDevice());
  if (discBtn) discBtn.addEventListener('click', disconnectActiveDevice);
  if (demoBtn) demoBtn.addEventListener('click', () => connectSelectedDevice('DEMO-VIRTUAL'));

  window.addEventListener('qcrt-settings-sync', () => {
    renderSettingsPanel(null, null);
  });

  const newSessBtn = document.getElementById('new-session-btn');
  if (newSessBtn) {
    newSessBtn.addEventListener('click', async () => {
      state.sessionId = null;
      state.sessionSignature = null;
      state.sessionHasTrials = false;
      try {
        if (/^[A-Za-z0-9_-]{1,32}$/.test(state.subject.subjectCode || '')) {
          await ensureSession(state);
          await refreshConfigHistory();
          showBanner('Started a new session. Settings unlocked.', false);
          return;
        }
      } catch (e) {
        showBanner(e.message);
        return;
      }
      renderSettingsPanel({ ...(state.deviceConfig || {}), locked: false }, null);
      showBanner('Enter or confirm Subject ID on Measure to start a new session.', false);
    });
  }

  const saveCfgBtn = document.getElementById('save-cfg-btn');
  if (saveCfgBtn) {
    saveCfgBtn.addEventListener('click', async () => {
      saveCfgBtn.disabled = true;
      try {
        const g9El = document.getElementById('cfg-g9');
        const holdEl = document.getElementById('cfg-hold-s');
        const ledEl = document.getElementById('cfg-led-mode');
        state.g9Enabled = g9El ? g9El.value === 'true' : false;
        const baseCfg = (state.deviceConfig && state.deviceConfig.config) || {};
        const ack = await apiRequest('/api/v1/device/config', {
          method: 'PUT',
          body: JSON.stringify({
            ...baseCfg,
            hold_duration_s: parseFloat((holdEl && holdEl.value) || '5.0'),
            record_duration_s: baseCfg.record_duration_s != null ? baseCfg.record_duration_s : 10.0,
            led_mode: (ledEl && ledEl.value) || 'WHITE',
            enable_g9_cold_hands: state.g9Enabled,
            session_id: state.sessionId,
          }),
        });
        if (state.deviceInfo) updateDeviceFooter({ ...state.deviceInfo, config_hash: ack.config_hash });
        await refreshConfigHistory();
        showBanner('Measurement settings saved.', false);
      } catch (e) {
        showBanner(e.message);
      } finally {
        renderSettingsPanel(null, null);
      }
    });
  }

  const calRows = [];

  function resetCalibrationOutputs() {
    const areaEl = document.getElementById('svc-cal-area');
    const r2El = document.getElementById('svc-cal-r2');
    const marginEl = document.getElementById('svc-cal-margin');
    const metaEl = document.getElementById('svc-cal-saved-meta');
    if (areaEl) areaEl.textContent = '-- cm²';
    if (r2El) r2El.textContent = '--';
    if (marginEl) marginEl.textContent = '-- hPa';
    if (metaEl) metaEl.textContent = '--';
  }

  function renderCalibrationRows() {
    const tbody = document.getElementById('svc-cal-rows-tbody');
    if (!tbody) return;
    tbody.replaceChildren();
    calRows.forEach((row, idx) => {
      const tr = document.createElement('tr');
      const idxTd = document.createElement('td');
      idxTd.textContent = String(idx + 1);
      const fTd = document.createElement('td');
      fTd.className = 'tabular-nums';
      fTd.textContent = row.forceN.toFixed(2);
      const pTd = document.createElement('td');
      pTd.className = 'tabular-nums';
      pTd.textContent = row.pressureHpa.toFixed(2);
      const actTd = document.createElement('td');
      const delBtn = document.createElement('button');
      delBtn.type = 'button';
      delBtn.className = 'btn btn-secondary';
      delBtn.textContent = 'Remove';
      delBtn.addEventListener('click', () => {
        calRows.splice(idx, 1);
        renderCalibrationRows();
        resetCalibrationOutputs();
      });
      actTd.appendChild(delBtn);
      tr.append(idxTd, fTd, pTd, actTd);
      tbody.appendChild(tr);
    });
  }

  function parsePairLines(rawText) {
    const added = [];
    const lines = String(rawText || '').split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
    let fCol = 0;
    let pCol = 1;
    let startIdx = 0;
    if (lines.length > 0 && /[a-zA-Z]/.test(lines[0])) {
      const hdr = lines[0].split(/[\s,;|\t]+/).map((h) => h.trim().toLowerCase());
      const fi = hdr.findIndex((h) => h.includes('force'));
      const pi = hdr.findIndex((h) => h.includes('press') || h.includes('gauge'));
      if (fi >= 0 && pi >= 0) {
        fCol = fi;
        pCol = pi;
      }
      startIdx = 1;
    }
    for (let i = startIdx; i < lines.length; i += 1) {
      const parts = lines[i].split(/[\s,;|\t]+/).filter(Boolean);
      if (parts.length <= Math.max(fCol, pCol)) continue;
      const f = Number.parseFloat(parts[fCol]);
      const p = Number.parseFloat(parts[pCol]);
      if (Number.isFinite(f) && Number.isFinite(p)) {
        added.push({ forceN: f, pressureHpa: p });
      }
    }
    return added;
  }

  const addRowBtn = document.getElementById('svc-cal-add-row-btn');
  if (addRowBtn) {
    addRowBtn.addEventListener('click', () => {
      const fEl = document.getElementById('svc-cal-force-input');
      const pEl = document.getElementById('svc-cal-pressure-input');
      const fVal = Number.parseFloat(fEl ? fEl.value : '');
      const pVal = Number.parseFloat(pEl ? pEl.value : '');
      if (!Number.isFinite(fVal) || !Number.isFinite(pVal)) {
        showBanner('Enter valid numeric force and gauge pressure values.');
        return;
      }
      if (fVal < 1.0 || fVal > 6.0) {
        showBanner('Force values must be within 1–6 N.');
        return;
      }
      calRows.push({ forceN: fVal, pressureHpa: pVal });
      if (fEl) fEl.value = '';
      if (pEl) pEl.value = '';
      renderCalibrationRows();
      resetCalibrationOutputs();
      showBanner('');
    });
  }

  const pasteBtn = document.getElementById('svc-cal-paste-btn');
  if (pasteBtn) {
    pasteBtn.addEventListener('click', () => {
      const pasteEl = document.getElementById('svc-cal-paste');
      const parsed = parsePairLines(pasteEl ? pasteEl.value : '');
      if (parsed.length === 0) {
        showBanner('No numeric force,pressure pairs detected.');
        return;
      }
      calRows.push(...parsed);
      if (pasteEl) pasteEl.value = '';
      renderCalibrationRows();
      resetCalibrationOutputs();
      showBanner('');
    });
  }

  const csvEl = document.getElementById('svc-cal-csv');
  if (csvEl) {
    csvEl.addEventListener('change', async () => {
      const file = csvEl.files && csvEl.files[0];
      if (!file) return;
      try {
        const text = await file.text();
        let parsed = [];
        try {
          parsed = parseCalibrationText(text).map((r) => ({
            forceN: r.hx711_force_n,
            pressureHpa: r.bmp180_gauge_hpa,
          }));
        } catch (_) {
          parsed = parsePairLines(text);
        }
        if (parsed.length === 0) {
          showBanner('Uploaded CSV contains no valid force,pressure pairs.');
          return;
        }
        calRows.push(...parsed);
        renderCalibrationRows();
        resetCalibrationOutputs();
        showBanner('');
      } finally {
        csvEl.value = '';
      }
    });
  }

  const clearCalBtn = document.getElementById('svc-cal-clear-btn');
  if (clearCalBtn) {
    clearCalBtn.addEventListener('click', () => {
      calRows.length = 0;
      renderCalibrationRows();
      resetCalibrationOutputs();
      showBanner('');
    });
  }

  const calBtn = document.getElementById('run-service-cal-btn');
  if (calBtn) {
    calBtn.addEventListener('click', async () => {
      const opEl = document.getElementById('svc-cal-operator');
      const devEl = document.getElementById('svc-cal-device');
      const operatorId = opEl ? opEl.value.trim() : '';
      const deviceId = devEl ? devEl.value.trim() : '';
      if (!/^[A-Za-z0-9_-]{1,32}$/.test(operatorId)) {
        showBanner('Enter a pseudonymous Operator ID before saving calibration.');
        return;
      }
      if (!deviceId) {
        showBanner('Enter the Device ID before saving calibration.');
        return;
      }
      if (calRows.length < 5) {
        showBanner('Enter at least 5 calibration points across 1–6 N before computing.');
        return;
      }
      const forceMin = Math.min(...calRows.map((r) => r.forceN));
      const forceMax = Math.max(...calRows.map((r) => r.forceN));
      if (forceMin < 1.0 || forceMax > 6.0 || forceMax - forceMin < 2.0) {
        showBanner('Calibration rows must span across 1–6 N (at least 2 N spread).');
        return;
      }
      const rowsPayload = calRows.map((row) => ({
        hx711_force_n: row.forceN,
        bmp180_gauge_hpa: row.pressureHpa,
      }));
      calBtn.disabled = true;
      try {
        const rep = await apiRequest('/api/v1/tools/calibrate', {
          method: 'POST',
          body: JSON.stringify({
            operator_id: operatorId,
            device_id: deviceId,
            force_pressure_rows: rowsPayload,
          }),
        });
        applyCalibrationSummary(rep);
        showBanner('Calibration computed and saved.', false);
      } catch (e) {
        showBanner(e.message);
      } finally {
        calBtn.disabled = false;
      }
    });
  }
}
