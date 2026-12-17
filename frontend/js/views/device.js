/**
 * Device status, mode switching, and parameter updates.
 */

import { apiRequest } from '../api.js';
import { showBanner, state } from '../state.js';
import { STRINGS } from '../strings.js';

export function syncModeButtons(activeMode) {
  const normalized = (activeMode === 'ble' || activeMode === 'file_replay') ? activeMode : 'demo';
  document.querySelectorAll('.mode-btn').forEach((b) => {
    const active = b.dataset.mode === normalized;
    b.className = active
      ? 'mode-btn px-2.5 py-1 rounded-sm bg-light-primary text-light-on-primary font-label text-label-sm transition-colors duration-state-change'
      : 'mode-btn px-2.5 py-1 rounded-sm text-light-on-surface-variant hover:text-light-on-surface font-label text-label-sm transition-colors duration-state-change';
  });
}

export function updateDeviceFooter(info) {
  state.deviceInfo = info;
  const ledSelect = document.getElementById('cfg-led-mode');
  const ledMode = ledSelect ? ledSelect.value : 'WHITE';
  const isDemo = info.mode !== 'ble' && info.mode !== 'file_replay';
  const demoBanner = document.getElementById('demo-mode-banner');
  if (demoBanner) demoBanner.hidden = !isDemo;
  const uiMode = isDemo ? 'demo' : info.mode;

  const modeLabel = document.getElementById('device-mode-label');
  if (modeLabel) modeLabel.textContent = `Mode: ${uiMode} · fw ${info.firmware_version}`;
  const hwLabel = document.getElementById('hardware-cfg-label');
  if (hwLabel) hwLabel.textContent = `cfg: ${info.config_hash} · ${ledMode}`;
  const cfgHash = document.getElementById('cfg-hash-label');
  if (cfgHash) cfgHash.textContent = info.config_hash;

  const statusLabel = STRINGS.modeStatusLabels[uiMode] || STRINGS.modeStatusLabels.demo;
  document.querySelectorAll('.i2c-status').forEach((el) => {
    el.textContent = statusLabel;
  });
  syncModeButtons(info.mode);
}

export function bindDeviceEvents() {
  document.querySelectorAll('.mode-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const mode = btn.dataset.mode;
      let addr = null;
      if (mode === 'ble') addr = prompt('Enter MYOSA BLE MAC address:', 'AA:BB:CC:DD:EE:FF');
      if (mode === 'file_replay') addr = prompt('Enter replay file path:', 'capture.dat');
      if (mode !== 'demo' && !addr) {
        if (state.deviceInfo) syncModeButtons(state.deviceInfo.mode);
        return;
      }
      try {
        const info = await apiRequest('/api/v1/device/connect', {
          method: 'POST',
          body: JSON.stringify({ mode, address_or_path: addr, seed: 42 }),
        });
        updateDeviceFooter(info);
        const label = STRINGS.modeNames[info.mode] || STRINGS.modeNames.demo;
        showBanner(`Connected device mode: ${label}`);
      } catch (e) {
        if (state.deviceInfo) syncModeButtons(state.deviceInfo.mode);
        showBanner(`Device connect failed: ${e.message}`);
      }
    });
  });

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
        showBanner(`Configuration updated (${ack.config_hash})`);
      } catch (e) {
        showBanner(`Config error: ${e.message}`);
      }
    });
  }

  const calBtn = document.getElementById('run-service-cal-btn');
  if (calBtn) {
    calBtn.addEventListener('click', async () => {
      try {
        const rep = await apiRequest('/api/v1/tools/calibrate', {
          method: 'POST',
          body: JSON.stringify({
            force_pressure_rows: [
              { hx711_force_n: 1.0, bmp180_gauge_hpa: 14.1 },
              { hx711_force_n: 3.0, bmp180_gauge_hpa: 42.3 },
              { hx711_force_n: 5.0, bmp180_gauge_hpa: 70.5 },
            ],
          }),
        });
        document.getElementById('svc-cal-area').textContent = `${rep.effective_piston_area_cm2.toFixed(2)} cm²`;
        document.getElementById('svc-cal-r2').textContent = rep.linearity_r2.toFixed(4);
        document.getElementById('svc-cal-margin').textContent = `+${rep.valve_margin_hpa.toFixed(1)} hPa`;
      } catch (e) {
        showBanner(`Service calibration unavailable: ${e.message}`);
      }
    });
  }
}
