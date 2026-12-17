/**
 * Temporary Analysis & Calibration handlers prior to U-04 navigation pruning.
 */

import { apiRequest } from '../api.js';
import { showBanner, state } from '../state.js';
import { STRINGS } from '../strings.js';

export async function runEvaluationBatch(nTrials) {
  const btn = document.getElementById('run-bench-btn');
  const lbl = document.getElementById('run-bench-label');
  if (!btn || !lbl) return;
  btn.disabled = true;
  lbl.textContent = STRINGS.runningBatch;
  try {
    const rep = await apiRequest('/api/v1/tools/bench', {
      method: 'POST',
      body: JSON.stringify({ trials: nTrials }),
    });
    state.benchLoaded = true;
    document.getElementById('ana-tau-err').textContent = `${rep.mean_rel_tau_error_pct.toFixed(2)}%`;
    document.getElementById('ana-tau-sub').textContent = `p95: ${rep.p95_rel_tau_error_pct.toFixed(2)}% (< 5.0%) · N=${rep.passed_trials}`;
    document.getElementById('ana-ci-cov').textContent = `${rep.ci_block_coverage_pct.toFixed(1)}%`;
    document.getElementById('ana-ci-sub').textContent = `Block: ${rep.ci_block_coverage_pct.toFixed(1)}% · Resid: ${rep.ci_residual_coverage_pct.toFixed(1)}%`;
    if (rep.icc) {
      document.getElementById('ana-icc').textContent = rep.icc.icc_2_1.toFixed(3);
      document.getElementById('ana-icc-sub').textContent = `ICC(3,1): ${rep.icc.icc_3_1.toFixed(3)} · 4-ch`;
    }
    if (rep.bland_altman) {
      const ba = rep.bland_altman;
      const sign = ba.bias_d_bar >= 0 ? '+' : '';
      document.getElementById('ana-ba-bias').textContent = `${sign}${ba.bias_d_bar.toFixed(2)} s`;
      document.getElementById('ana-ba-loa').textContent = `95% LoA [${ba.loa_lower.toFixed(2)}, ${ba.loa_upper.toFixed(2)}] s`;
      document.getElementById('ba-header-bias').textContent = `d̄ = ${sign}${ba.bias_d_bar.toFixed(3)} s`;
      document.getElementById('ba-upper-txt').textContent = `+1.96 SD (${ba.loa_upper.toFixed(2)} s)`;
      document.getElementById('ba-bias-txt').textContent = `Bias (${sign}${ba.bias_d_bar.toFixed(2)} s)`;
      document.getElementById('ba-lower-txt').textContent = `-1.96 SD (${ba.loa_lower.toFixed(2)} s)`;

      const span = Math.max(0.25, Math.max(Math.abs(ba.loa_upper - ba.bias_d_bar), Math.abs(ba.bias_d_bar - ba.loa_lower)) * 1.35);
      const ptsG = document.getElementById('ba-points');
      const mkSvgCircle = (cx, cy, r) => {
        const c = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
        c.setAttribute('cx', String(cx));
        c.setAttribute('cy', String(cy));
        c.setAttribute('r', String(r));
        return c;
      };
      ptsG.replaceChildren(...rep.bland_altman_points.map((p) => {
        const cx = 55 + Math.max(0, Math.min(1, (p.mean - 2.0) / 12.0)) * 345;
        const cy = 105 - Math.max(-1, Math.min(1, (p.diff - ba.bias_d_bar) / span)) * 62;
        return mkSvgCircle(cx.toFixed(1), cy.toFixed(1), 3);
      }));
    }

    const xs = [80, 165, 250, 335, 420, 500];
    const pts = rep.tau_error_curve.map((pt, i) => {
      const y = 180 - Math.min(1.0, pt.mean_rel_err_pct / 6.5) * 155;
      return [xs[i], y];
    });
    document.getElementById('tau-err-polyline').setAttribute('points', pts.map((p) => `${p[0]},${p[1].toFixed(1)}`).join(' '));
    const tauDotsEl = document.getElementById('tau-err-dots');
    tauDotsEl.replaceChildren(...pts.map((p) => {
      const c = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
      c.setAttribute('cx', String(p[0]));
      c.setAttribute('cy', p[1].toFixed(1));
      c.setAttribute('r', '4');
      return c;
    }));

    const abBody = document.getElementById('ablation-tbody');
    abBody.replaceChildren();
    rep.ablation_rows.forEach((r, idx) => {
      const tr = document.createElement('tr');
      if (idx === 0) tr.className = 'bg-light-surface-container-low';
      const mkCell = (text, cls) => {
        const td = document.createElement('td');
        td.className = cls;
        td.textContent = text;
        return td;
      };
      tr.append(
        mkCell(String(r.configuration), 'px-4 py-2.5 font-mono text-mono-md text-light-on-surface font-semibold'),
        mkCell(String(r.mst_cohort), 'px-4 py-2.5 font-mono text-mono-md'),
        mkCell(String(r.primary_channel), 'px-4 py-2.5 font-mono text-mono-md'),
        mkCell(String(Math.round(r.contrast_counts)), 'px-4 py-2.5 font-mono text-mono-md tabular-nums'),
        mkCell(r.r2.toFixed(3), 'px-4 py-2.5 font-mono text-mono-md tabular-nums'),
        mkCell(`${r.rel_tau_err_pct.toFixed(2)}%`, 'px-4 py-2.5 font-mono text-mono-md tabular-nums'),
      );
      abBody.appendChild(tr);
    });
  } catch (e) {
    showBanner(`Evaluation failed: ${e.message}`);
  } finally {
    btn.disabled = false;
    lbl.textContent = STRINGS.runBatchDefault;
  }
}

export async function runBenchCalibration() {
  const fpRows = [
    { hx711_force_n: 1.0, bmp180_gauge_hpa: 14.1 },
    { hx711_force_n: 2.0, bmp180_gauge_hpa: 28.2 },
    { hx711_force_n: 3.0, bmp180_gauge_hpa: 42.3 },
    { hx711_force_n: 4.0, bmp180_gauge_hpa: 56.4 },
    { hx711_force_n: 5.0, bmp180_gauge_hpa: 70.5 },
  ];
  try {
    const rep = await apiRequest('/api/v1/tools/calibrate', {
      method: 'POST',
      body: JSON.stringify({
        force_pressure_rows: fpRows,
        thermal_rows: [
          { tmp117_temp_c: 25.0, bmp180_gauge_hpa: 0.0 },
          { tmp117_temp_c: 27.0, bmp180_gauge_hpa: 6.8 },
          { tmp117_temp_c: 29.0, bmp180_gauge_hpa: 13.6 },
        ],
      }),
    });
    state.lastCalibration = rep;
    document.getElementById('cal-header-stats').textContent = `A_p = ${rep.effective_piston_area_cm2.toFixed(2)} cm² · R² = ${rep.linearity_r2.toFixed(4)}`;
    document.getElementById('cal-area-val').textContent = `${rep.effective_piston_area_cm2.toFixed(2)} cm² (Nom 7.1)`;
    document.getElementById('cal-drift-val').textContent = `${rep.thermal_drift_hpa_per_k.toFixed(2)} hPa / K (Zeroed)`;
    document.getElementById('cal-margin-val').textContent = `+${rep.valve_margin_hpa.toFixed(1)} hPa above G1`;
    const fToX = (f) => 48 + (f / 6.0) * 522;
    const pToY = (p) => 175 - (Math.min(rep.valve_nominal_hpa, Math.max(0, p)) / rep.valve_nominal_hpa) * 150;
    const linePts = [0, 1, 2, 3, 4, 5, 5.7, 6].map((f) => {
      const p = Math.min(rep.valve_nominal_hpa, rep.slope_hpa_per_n * f + rep.intercept_hpa);
      return `${fToX(f).toFixed(1)},${pToY(p).toFixed(1)}`;
    }).join(' ');
    document.getElementById('cal-line').setAttribute('points', linePts);
    const calDots = document.getElementById('cal-dots');
    calDots.replaceChildren(...fpRows.map((pt) => {
      const c = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
      c.setAttribute('cx', fToX(pt.hx711_force_n).toFixed(1));
      c.setAttribute('cy', pToY(pt.bmp180_gauge_hpa).toFixed(1));
      c.setAttribute('r', '3.5');
      return c;
    }));
  } catch (e) {
    showBanner(`Calibration failed: ${e.message}`);
  }
}

export function bindLegacyEvents() {
  const benchBtn = document.getElementById('run-bench-btn');
  if (benchBtn) benchBtn.addEventListener('click', () => runEvaluationBatch(500));
  const calBtn = document.getElementById('run-cal-btn');
  if (calBtn) calBtn.addEventListener('click', runBenchCalibration);
  const saveCalBtn = document.getElementById('save-cal-btn');
  if (saveCalBtn) {
    saveCalBtn.addEventListener('click', async () => {
      if (!state.lastCalibration) await runBenchCalibration();
      const blob = new Blob([JSON.stringify(state.lastCalibration, null, 2)], { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'wantwo_qcrt_calibration_report.txt';
      a.click();
    });
  }
}
