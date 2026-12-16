# OpenDesign Contract (.spec/Design.md)

**Note:** External frontend UI will be generated separately in Google Stitch against `contracts/openapi.yaml`. This file defines tokens for diagnostic plots, OLED prompts, and API payload semantics.

## 1. Visual & OLED Readout Tokens
- **OLED Display (`128x64` monochrome SSD1306):**
  - Top bar (`y=0..11`): FSM state name (`IDLE`, `PRESS`, `HOLD`, `RESULT`, `FAIL:<GATE>`) and BLE icon.
  - Center (`y=16..46`): Live gauge force bar `[3.0..5.0 N]` during `PRESS`/`HOLD`, or `t90_optical = X.XX s` and `95% fit CI [lo, hi]` in `RESULT`.
  - Footer (`y=52..63`): Abbreviated non-diagnostic notice (`NON-DIAGNOSTIC INDICATOR`) and `primary_channel` tag.
  - **Silent rule (`FR-10`):** Zero I²C OLED writes during `RECORD` so bus contention cannot drop `36 Hz` optical frames.

## 2. Dashboard / Stitch Contract Semantics
- Surface `mandatory_disclaimer` prominently beside every numeric `t90_optical_s` readout.
- Display failed gate badge (`G1`..`G9`) with human-readable cause whenever `passed == false` and suppress headline `t90_optical_s`.
