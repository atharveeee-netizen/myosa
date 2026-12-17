/**
 * Bluetooth device discovery, connection control, and measurement settings.
 */

import { apiRequest } from '../api.js';
import { showBanner, state } from '../state.js';
import { ERRORS } from '../strings.js';
import { parseCalibrationText } from '../calibration_input.js';
import { updateStatusChips } from '../status.js';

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
  const isDemo = Boolean(info.demo_mode) && info.mode !== 'ble' && info.mode !== 'file_replay';

  const demoBanner = document.getElementById('demo-mode-banner');
  if (demoBanner) demoBanner.hidden = !isDemo;

  const chip = document.getElementById('device-status-chip');
  const icon = document.getElementById('device-status-icon');
  const chipText = document.getElementById('device-status-text');
  if (chip && icon && chipText) {
    if (isConnected) {
      chip.className = 'status-chip status-chip--ok';
      icon.textContent = isDemo ? 'science' : 'bluetooth_connected';
      chipText.textContent = isDemo ? 'Demo sensor active' : 'Connected';
    } else {
      chip.className = 'status-chip status-chip--warn';
      icon.textContent = 'bluetooth_disabled';
      chipText.textContent = 'Disconnected';
    }
  }

  const modeLabel = document.getElementById('device-mode-label');
  if (modeLabel) {
    modeLabel.textContent = isConnected
      ? `${info.name || info.mode} (${info.address || 'local'})`
      : 'Disconnected';
  }
  const fwEl = document.getElementById('device-fw-version');
  if (fwEl) fwEl.textContent = isConnected ? info.firmware_version || '--' : '--';
  const lsEl = document.getElementById('device-last-seen');
  if (lsEl) lsEl.textContent = formatLastSeen(info.last_seen);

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

export async function connectSelectedDevice(explicitAddress = null) {
  const sel = document.getElementById('device-select');
  const address = explicitAddress || (sel ? sel.value : '');
  if (!address) {
    showBanner('Scan and select a sensor before connecting.');
    return null;
  }
  const mode = address === 'DEMO-VIRTUAL' ? 'demo' : 'ble';
  try {
    const info = await apiRequest('/api/v1/device/connect', {
      method: 'POST',
      body: JSON.stringify({ mode, address_or_path: address, seed: 42 }),
    });
    updateDeviceFooter(info);
    return info;
  } catch (e) {
    showBanner(e.message || 'Could not connect to sensor.');
    return null;
  }
}

export async function disconnectActiveDevice() {
  try {
    const info = await apiRequest('/api/v1/device/disconnect', { method: 'POST' });
    updateDeviceFooter(info);
  } catch (e) {
    showBanner(e.message);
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

  const saveCfgBtn = document.getElementById('save-cfg-btn');
  if (saveCfgBtn) {
    saveCfgBtn.addEventListener('click', async () => {
      try {
        const g9El = document.getElementById('cfg-g9');
        const holdEl = document.getElementById('cfg-hold-s');
        const ledEl = document.getElementById('cfg-led-mode');
        state.g9Enabled = g9El ? g9El.value === 'true' : false;
        const ack = await apiRequest('/api/v1/device/config', {
          method: 'PUT',
          body: JSON.stringify({
            hold_duration_s: parseFloat((holdEl && holdEl.value) || '5.0'),
            record_duration_s: 10.0,
            led_mode: (ledEl && ledEl.value) || 'WHITE',
            enable_g9_cold_hands: state.g9Enabled,
          }),
        });
        if (state.deviceInfo) updateDeviceFooter({ ...state.deviceInfo, config_hash: ack.config_hash });
        showBanner('Measurement settings saved.', false);
      } catch (e) {
        showBanner(e.message);
      }
    });
  }

  const calBtn = document.getElementById('run-service-cal-btn');
  const calInput = document.getElementById('svc-cal-input');
  const calFile = document.getElementById('svc-cal-file');
  const resetCalResults = () => {
    document.getElementById('svc-cal-area').textContent = '-- cm²';
    document.getElementById('svc-cal-r2').textContent = '--';
    document.getElementById('svc-cal-margin').textContent = '-- hPa';
  };

  if (calFile && calInput) {
    calFile.addEventListener('change', async () => {
      const file = calFile.files && calFile.files[0];
      if (!file) return;
      try {
        calInput.value = await file.text();
        resetCalResults();
      } catch (_) {
        showBanner('The file could not be read.');
      }
    });
  }

  if (calBtn) {
    calBtn.addEventListener('click', async () => {
      resetCalResults();
      let rows;
      try {
        rows = parseCalibrationText(calInput ? calInput.value : '');
      } catch (e) {
        showBanner(e.message);
        return;
      }
      try {
        const rep = await apiRequest('/api/v1/tools/calibrate', {
          method: 'POST',
          body: JSON.stringify({ force_pressure_rows: rows }),
        });
        document.getElementById('svc-cal-area').textContent = `${rep.effective_piston_area_cm2.toFixed(2)} cm²`;
        document.getElementById('svc-cal-r2').textContent = rep.linearity_r2.toFixed(4);
        document.getElementById('svc-cal-margin').textContent = `${rep.valve_margin_hpa >= 0 ? '+' : ''}${rep.valve_margin_hpa.toFixed(1)} hPa`;
        state.lastCalibration = rep;
        showBanner('Calibration computed from the readings you entered.', false);
      } catch (e) {
        showBanner(e.message);
      }
    });
  }
}
