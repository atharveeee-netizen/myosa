/**
 * Centralized UI strings for WANTWO qCRT (ready for localization).
 */

export const MANDATORY_DISCLAIMER_TEXT =
  'Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.';

export const GATE_META = [
  {
    bit: 0x001,
    id: 'G1',
    name: 'Press Band',
    threshold: '42–70 hPa (3.0–5.0 N)',
    rationale: 'Validates baseline preload <= 7 hPa and hold force inside 3.0–5.0 N with margin below 80 hPa relief valve.',
  },
  {
    bit: 0x002,
    id: 'G2',
    name: 'Hold Complete',
    threshold: '>= 5.0 s & >= 85% in-band',
    rationale: 'Confirms continuous blanching hold without premature pressure drop.',
  },
  {
    bit: 0x004,
    id: 'G3',
    name: 'Release t0',
    threshold: '|t0 - t_rel| <= 0.30 s',
    rationale: 'Identifies crisp release instant from 50% pressure drop and verifies post-release contact.',
  },
  {
    bit: 0x008,
    id: 'G4',
    name: 'Motion Veto',
    threshold: 'Accel <= 0.08g, Gyro <= 15 dps',
    rationale: 'Rejects hand tremor, tilt > 25 deg, or table taps that corrupt optical recovery.',
  },
  {
    bit: 0x010,
    id: 'G5',
    name: 'Dark Frames',
    threshold: '<= 5% of 9,225 counts',
    rationale: 'Brackets baseline and recording with LED-off dark frames to subtract ambient light.',
  },
  {
    bit: 0x020,
    id: 'G6',
    name: 'No Clipping',
    threshold: '< 80% of 9,225 counts',
    rationale: 'Prevents APDS9960 saturation at 9 integration cycles (1025 x 9 full scale).',
  },
  {
    bit: 0x040,
    id: 'G7',
    name: 'Contrast dI',
    threshold: '>= 120 counts',
    rationale: 'Verifies sufficient blanching contrast above baseline intensity.',
  },
  {
    bit: 0x080,
    id: 'G8',
    name: 'Fit Quality',
    threshold: 'R2 >= 0.90 & |par-int| <= 25%',
    rationale: 'Checks exponential fit goodness and agreement with model-free interpolated t90.',
  },
  {
    bit: 0x100,
    id: 'G9',
    name: 'Cold Hands',
    threshold: 'Optional >= 28.0 C',
    rationale: 'Optional temperature check; disabled by default.',
  },
];

export const VIEW_META = {
  runner: { title: 'Live Trial Runner', badge: 'READY · MST-04', tag: 'DEVICE STANDBY · v1.0' },
  history: { title: 'Trial History & Exports', badge: 'LOCAL SESSION', tag: 'PSEUDONYMISED EXPORT' },
  analysis: { title: 'Analysis & Ablations', badge: 'ACCURACY METRICS', tag: 'EVALUATION SUITE' },
  calibration: { title: 'Device & Calibration Console', badge: 'PRESSURE CALIBRATION', tag: 'VALVE MARGIN TRACKED' },
  'how-it-works': { title: 'How WANTWO qCRT Works', badge: 'CLOSED-LOOP ARCHITECTURE', tag: 'OPTICAL REFILL MONITOR' },
};

export const STRINGS = {
  demoBanner: 'Demo mode: simulated data',
  gatewayConnected: 'Gateway Connected',
  gatewayOffline: 'Gateway Offline',
  gatewayOfflineHint: 'Start gateway with `qcrt serve` to run live trials.',
  runningTrial: 'Running...',
  startTrial: 'Start Trial',
  runningBatch: 'Running batch...',
  runBatchDefault: 'Run Evaluation Batch',
  modeNames: {
    ble: 'Bluetooth',
    file_replay: 'Replay',
    demo: 'Demo',
  },
  modeStatusLabels: {
    ble: 'BLE HARDWARE',
    file_replay: 'FILE REPLAY',
    demo: 'DEMO MODE',
  },
};
