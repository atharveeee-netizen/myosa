# APSCON Demonstration Workflow & Signal Model Reference

> Relocated out of the clinical UI during `U-04` so operator screens remain focused and free of mathematical formulas or competition scripts.

## 1. Signal Processing & Fitting Equations

- **Eq. (1) Pneumatic Coupling:** $\Delta P = F / A_p \approx 5\text{ N} / 7.1\text{ cm}^2 \approx 70\text{ hPa}$, source reservoir $p_s \approx 50\text{ kPa}$, mechanical relief ceiling at $80\text{ hPa}$.
- **Eq. (2) Release Instant (Gate G3):** $t_0 = \min\{t : \Delta P(t) < 0.5\,\Delta P_{\text{hold}}\}$, verified within $|t_0 - t_{\text{rel}}| \le 0.30\text{ s}$.
- **Eq. (4–6) Normalized Optical Recovery & $t_{90,\text{optical}}$:** $n_k(t) = A_k \exp(-t / \tau_k) + c_k \implies t_{90,\text{optical}} = \tau_k \ln 10$.
- **Eq. (7–8) Fit Quality Acceptance (Gate G8) & Uncertainty Interval:** $R^2 \ge 0.90$ and $|t_{90,\text{par}} - t_{90,\text{int}}| / t_{90,\text{int}} \le 0.25$ with 200-iteration moving-block bootstrap and residual bootstrap cross-checks.
- **Eq. (9) Paired Method Agreement:** Bland–Altman bias ($\bar{d}$) and 95% Limits of Agreement ($\bar{d} \pm 1.96\,\text{SD}$), alongside ICC(2,1) / ICC(3,1) multi-channel consistency.

## 2. APSCON 2-Minute Tabletop Demo Script

1. Press Start to step through `IDLE` and `BASELINE` while capturing LED-off dark frames (`G5`).
2. Press into the 42–70 hPa live pressure band, hold for 5 s (`G1`, `G2`), release cleanly (`G3`), and hold still during the 10 s optical recovery recording (`G4`).
3. Analysis finishes and reports `t90_optical` alongside its 95% uncertainty interval and mandatory non-diagnostic disclaimer.
4. Inject a deliberate fault (under-pressure `G1` or table tap `G4`) to show automatic rejection naming the violated quality gate while suppressing the headline refill figure.
