/**
 * Parsing and checking of reference readings typed or loaded by a service technician.
 * Nothing in this module supplies readings of its own: results only ever come from
 * values the technician enters.
 */

export const MIN_READINGS = 5;
export const MIN_FORCE_SPAN_N = 3;
const MAX_FORCE_N = 10;
const MAX_PRESSURE_HPA = 150;

function isNumeric(token) {
  return token !== '' && Number.isFinite(Number(token));
}

/**
 * Turn pasted or loaded text into reading rows.
 * One reading per line: force in newtons, then pressure in hectopascals.
 * Commas, semicolons, tabs and spaces are all accepted as separators.
 * A first line that is not numeric is treated as a column heading and skipped.
 * Throws an Error with a plain-language message when the readings cannot be used.
 */
export function parseCalibrationText(text) {
  const lines = String(text || '')
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter((l) => l !== '' && !l.startsWith('#'));

  const rows = [];
  lines.forEach((line, index) => {
    const parts = line.split(/[\s,;]+/).filter((p) => p !== '');
    if (index === 0 && parts.length >= 2 && !isNumeric(parts[0])) return;
    if (parts.length < 2 || !isNumeric(parts[0]) || !isNumeric(parts[1])) {
      throw new Error(`Line ${index + 1} is not a valid reading. Enter force in N, then pressure in hPa.`);
    }
    const force = Number(parts[0]);
    const pressure = Number(parts[1]);
    if (force <= 0 || force > MAX_FORCE_N) {
      throw new Error(`Line ${index + 1}: force must be above 0 and at most ${MAX_FORCE_N} N.`);
    }
    if (pressure < 0 || pressure > MAX_PRESSURE_HPA) {
      throw new Error(`Line ${index + 1}: pressure must be between 0 and ${MAX_PRESSURE_HPA} hPa.`);
    }
    rows.push({ hx711_force_n: force, bmp180_gauge_hpa: pressure });
  });

  if (rows.length < MIN_READINGS) {
    throw new Error(`Enter at least ${MIN_READINGS} readings. You have ${rows.length}.`);
  }
  const forces = rows.map((r) => r.hx711_force_n);
  const span = Math.max(...forces) - Math.min(...forces);
  if (span < MIN_FORCE_SPAN_N) {
    throw new Error(`Readings must cover a force range of at least ${MIN_FORCE_SPAN_N} N.`);
  }
  return rows;
}
