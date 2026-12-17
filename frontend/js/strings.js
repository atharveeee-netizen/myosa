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
    rationale: 'Validates baseline preload <= 7 hPa and hold force inside 3.0–5.0 N.',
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
    name: 'Release Timing',
    threshold: '<= 0.30 s clean release',
    rationale: 'Confirms a crisp release with continuous post-release optical contact.',
  },
  {
    bit: 0x008,
    id: 'G4',
    name: 'Motion Check',
    threshold: 'Still hand & level sensor',
    rationale: 'Detects movement, tremor, or bumps that affect the optical signal.',
  },
  {
    bit: 0x010,
    id: 'G5',
    name: 'Baseline Stray Light',
    threshold: 'Closed hood dark level',
    rationale: 'Checks stray light with the light source off before recording.',
  },
  {
    bit: 0x020,
    id: 'G6',
    name: 'Brightness Check',
    threshold: 'Below sensor ceiling',
    rationale: 'Ensures optical readings remain unclipped throughout the test.',
  },
  {
    bit: 0x040,
    id: 'G7',
    name: 'Blanch Contrast',
    threshold: 'Minimum colour change',
    rationale: 'Verifies enough skin blanching contrast to measure recovery reliably.',
  },
  {
    bit: 0x080,
    id: 'G8',
    name: 'Curve Fit Quality',
    threshold: 'Consistent recovery curve',
    rationale: 'Verifies that the optical recovery curve follows an expected refill shape.',
  },
  {
    bit: 0x100,
    id: 'G9',
    name: 'Surface Temperature',
    threshold: 'Optional >= 28.0 C',
    rationale: 'Optional temperature check; off by default.',
  },
];

export const VIEW_META = {
  measure: { title: 'Measure', badge: 'READY', tag: 'STANDBY' },
  records: { title: 'Records', badge: 'SAVED SESSIONS', tag: 'PSEUDONYMISED' },
  device: { title: 'Device', badge: 'HARDWARE', tag: 'BLUETOOTH' },
  help: { title: 'Help', badge: 'GUIDE', tag: 'OPERATOR INFO' },
};

export const STRINGS = {
  demoBanner: 'Demo mode: simulated data',
  gatewayConnected: 'Gateway Connected',
  gatewayOffline: 'Gateway Offline',
  gatewayOfflineHint: 'Start the local gateway to connect a sensor and take measurements.',
  runningTrial: 'Running...',
  startTrial: 'Start',
  modeNames: {
    ble: 'Bluetooth',
    file_replay: 'Replay',
    demo: 'Demo',
  },
  modeStatusLabels: {
    ble: 'BLUETOOTH',
    file_replay: 'FILE REPLAY',
    demo: 'DEMO MODE',
  },
};
