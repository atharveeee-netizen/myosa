/**
 * Centralized UI strings for WANTWO qCRT (ready for localization).
 */

export const MANDATORY_DISCLAIMER_TEXT =
  'Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.';

export const GATE_META = [
  {
    bit: 0x001,
    id: 'G1',
    name: 'Press Target',
    message: 'The press was outside the target zone. Press until the bar is in the green zone.',
  },
  {
    bit: 0x002,
    id: 'G2',
    name: 'Hold Duration',
    message: 'The press was not held long enough. Keep steady pressure until prompted.',
  },
  {
    bit: 0x004,
    id: 'G3',
    name: 'Release Motion',
    message: 'The release was not clean. Lift the finger straight up in one motion.',
  },
  {
    bit: 0x008,
    id: 'G4',
    name: 'Motion Stability',
    message: 'The hand moved or the device was not level. Rest the hand and keep still.',
  },
  {
    bit: 0x010,
    id: 'G5',
    name: 'Sensor Baseline',
    message: 'The sensor baseline check failed. Close the hood fully and block stray light.',
  },
  {
    bit: 0x020,
    id: 'G6',
    name: 'Signal Brightness',
    message: 'The signal was too bright. Check the hood and finger placement.',
  },
  {
    bit: 0x040,
    id: 'G7',
    name: 'Colour Change',
    message: 'The colour change was too small to measure. Check placement and warm the hand.',
  },
  {
    bit: 0x080,
    id: 'G8',
    name: 'Recovery Fit',
    message: 'The recovery curve did not fit well. Please repeat the measurement.',
  },
  {
    bit: 0x100,
    id: 'G9',
    name: 'Surface Temperature',
    optional: true,
    message: 'Skin surface temperature was below the configured threshold. Warm the hand before repeating.',
  },
];

export const MEASURE_STATES = {
  no_device: {
    chip: 'No sensor connected',
    tone: 'warn',
    icon: 'bluetooth_disabled',
    title: 'Connect a sensor to start',
    hint: 'Open the Device tab to scan and connect your Bluetooth optical sensor.',
  },
  ready: {
    chip: 'Ready',
    tone: 'ok',
    icon: 'check_circle',
    title: 'Ready to measure',
    hint: 'Close the hood over the fingertip, keep the hand relaxed, and select Start.',
  },
  resting: {
    chip: 'Resting baseline',
    tone: 'ok',
    icon: 'hourglass_top',
    title: 'Keep still for baseline',
    hint: 'Do not press yet while dark and resting levels are checked.',
  },
  pressing: {
    chip: 'Press now',
    tone: 'ok',
    icon: 'touch_app',
    title: 'Press into the green zone',
    hint: 'Press smoothly until the pressure bar reaches the green target zone (42–70 hPa).',
  },
  holding: {
    chip: 'Hold steady',
    tone: 'ok',
    icon: 'timer',
    title: 'Hold steady pressure',
    hint: 'Keep the pressure bar inside the green zone until the countdown finishes.',
  },
  releasing: {
    chip: 'Release now',
    tone: 'ok',
    icon: 'pan_tool',
    title: 'Lift finger cleanly',
    hint: 'Lift your finger straight up in one smooth motion while keeping the fingertip inside the hood.',
  },
  recording: {
    chip: 'Recording',
    tone: 'ok',
    icon: 'show_chart',
    title: 'Recording recovery',
    hint: 'Keep the hand completely still while optical recovery is recorded.',
  },
  analysing: {
    chip: 'Calculating',
    tone: 'ok',
    icon: 'calculate',
    title: 'Calculating refill time',
    hint: 'Checking signal quality and computing refill time range.',
  },
  result: {
    chip: 'Result ready',
    tone: 'ok',
    icon: 'verified',
    title: 'Measurement complete',
    hint: 'Review the refill time, likely range, and quality badge below.',
  },
  rejected: {
    chip: 'Rejected',
    tone: 'err',
    icon: 'warning',
    title: 'Measurement could not be accepted',
    hint: 'See the guidance below and select Repeat when ready.',
  },
  error: {
    chip: 'Connection problem',
    tone: 'err',
    icon: 'error',
    title: 'Measurement interrupted',
    hint: 'Check the sensor connection and select Repeat when ready.',
  },
  incomplete: {
    chip: 'Incomplete',
    tone: 'err',
    icon: 'sync_problem',
    title: 'Data transfer incomplete',
    hint: 'Data transfer was incomplete. Please repeat the measurement.',
  },
};

export const VIEW_META = {
  measure: { title: 'Measure' },
  records: { title: 'Records' },
  device: { title: 'Device' },
  help: { title: 'Help' },
};

export const CONNECTION_CHIPS = {
  not_connected: { label: 'Not connected', tone: 'warn', icon: 'bluetooth_disabled' },
  connecting: { label: 'Connecting', tone: 'warn', icon: 'bluetooth_searching' },
  connected: { label: 'Connected', tone: 'ok', icon: 'bluetooth_connected' },
  lost: { label: 'Lost', tone: 'err', icon: 'link_off' },
};

export const TRIAL_CHIPS = {
  ready: { label: 'Ready', tone: 'ok', icon: 'check_circle' },
  resting: { label: 'Resting', tone: 'ok', icon: 'hourglass_top' },
  pressing: { label: 'Pressing', tone: 'ok', icon: 'touch_app' },
  holding: { label: 'Holding', tone: 'ok', icon: 'timer' },
  releasing: { label: 'Releasing', tone: 'ok', icon: 'pan_tool' },
  recording: { label: 'Recording', tone: 'ok', icon: 'show_chart' },
  analysing: { label: 'Calculating', tone: 'ok', icon: 'calculate' },
  result: { label: 'Result', tone: 'ok', icon: 'verified' },
  failed: { label: 'Failed', tone: 'err', icon: 'warning' },
};

export const STRINGS = {
  demoBanner: 'Demo mode: simulated data',
  modeDemoLabel: 'Demo',
  gatewayConnected: 'Connected',
  gatewayOffline: 'Service offline',
  gatewayOfflineHint: 'Start the local gateway to connect a sensor and take measurements.',
  runningTrial: 'Measuring...',
  startTrial: 'Start',
  qualityGood: 'Good',
  qualityFair: 'Fair',
  qualityRejected: 'Rejected',
  needsReviewLabel: 'Needs review',
  reviewOkLabel: 'Agreed',
  reviewWarningTitle: 'Needs review: sensor and app results differ',
};

export const ERRORS = {
  bluetoothOff: 'Bluetooth is turned off or unavailable.',
  deviceLost: 'Connection to the sensor was lost.',
  timeout: 'The measurement timed out before finishing.',
  nothingRecorded: 'Nothing recorded yet',
  consentRequired: 'Confirm participant consent before measuring or exporting Bluetooth recordings.',
  noDevice: 'Connect a Bluetooth optical sensor before starting.',
  reconnecting: 'Sensor disconnected — attempting to reconnect...',
  reconnected: 'Sensor reconnected.',
  serverUnavailable: 'Could not reach the local measurement service. Make sure it is running.',
};
