# WANTWO qCRT Operator User Guide

> **Mandatory Notice:** Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.

## 1. Taking a Measurement

1. **Connect the Bluetooth sensor:** Open the **Device** tab, power on the MYOSA optical sensor, select **Scan**, pick the discovered unit, and select **Connect**. Confirm the status chip displays **Connected**.
2. **Complete Subject Setup:** On the **Measure** tab, enter a pseudonymous **Subject ID** (letters, numbers, `-`, or `_` only — never enter names), choose the measured **Hand** and **Finger**, add an optional note if needed, and check the **Participant consent confirmed** box.
3. **Prepare the fingertip:** Place the fingertip squarely inside the optical mount and gently close the light-blocking hood so ambient room light is excluded. Rest the hand flat and relaxed on the bench or table.
4. **Follow guided stages:** Select **Start** and follow the live guidance prompts:
   - **Baseline:** Hold still with no finger pressure while baseline dark levels are sampled.
   - **Press:** Press smoothly until the live pressure bar enters the green target zone (**42–70 hPa**).
   - **Hold:** Hold steady inside the green zone for the countdown duration (default **5.0 s**).
   - **Release:** Lift the finger cleanly off the pad in a single upright motion without disturbing the hand rest.
   - **Record & Calculate:** Keep completely still for **10 s** while the optical recovery curve is recorded and analysed.

## 2. Understanding the Output

- **Refill time (`t90_optical`):** Optical recovery time for the selected highest-contrast optical channel to return 90% toward baseline, displayed in seconds.
- **Likely range:** 95% uncertainty interval estimated around the recovery fit.
- **Quality badge:** Shows **Good** or **Fair** when all quality checks pass, or **Rejected** with one or more plain-language corrective instructions (for example, holding steadier pressure, avoiding hand motion, or closing the hood against stray light).
- **Details disclosure:** Expand **Details** below the chart to inspect individual optical channel fits (`C`, `G`, `R`, `B`), goodness-of-fit ($R^2$), and the active configuration identifier, or to export CSV records.

## 3. Cleaning & Maintenance

- Power off or disconnect the sensor before cleaning.
- Wipe the clear silicone dome / window and the interior finger cradle gently using a **70% isopropyl alcohol lint-free wipe**; allow to air-dry completely before the next participant.
- Never submerge the enclosure, spray cleaner directly into the optical window seams, or scrub the crossed-polarizer films with abrasive material.

## 4. What This Measurement Is Not

- WANTWO qCRT is a **non-diagnostic perfusion indicator** for structured research and engineering observation.
- It does **not** diagnose sepsis, circulatory shock, or peripheral arterial disease.
- It displays **no normal/abnormal clinical classification** and **no clinical time cutoffs**. Always interpret physiological state according to clinical judgment and standard medical protocols.
