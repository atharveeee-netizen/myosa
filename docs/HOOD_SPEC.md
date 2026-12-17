# WANTWO qCRT Optical Hood & Probe Mount Specification (`FR-42`)

> **Mandatory Notice:** Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.

**Baseline Reference:** `WANTWO_MYOSA_EOI_Proposal.pdf` (Sections 3a–3b, Eq. 1, Table 2, Fig. 3, Fig. 4) and `docs/TRD.md` (§2.1, §3.2, §4.1).  
**Rule of Non-Assumption:** Parameters fixed in the submitted EOI appear below as locked requirements. Any standoff distance, angular incidence, septum height, or mechanical tolerance not yet specified in the EOI is explicitly deferred to **Section 7 (Open Questions for Mentor)** rather than assumed prior to CAD sign-off and M3 kit fit-check.

---

## 1. Fixed Pneumatic & Mechanical Dimensions (EOI Baseline)

| Parameter | Locked Specification | Source / Coupling Rule |
| --- | --- | --- |
| Enclosure finish & mounting | **3D-printed matte-black hood**, clamp-on and solderless; zero modification to MYOSA boards | EOI Fig. 3, §3b |
| Indenter contact tip area ($A_i$) | Rigid **`1.0 cm²`** ($1.0 \times 10^{-4}\text{ m}^2$) flat tip over rolling-diaphragm piston | EOI §3a Eq. 1 (`p_s ≈ 50 kPa` at `5 N`) |
| Rolling-diaphragm effective area ($A_p$) | **`7.1 cm²`** ($7.1 \times 10^{-4}\text{ m}^2$) over sealed pneumatic chamber housing `BMP180` (`0x77`) | EOI §3a Eq. 1 (`ΔP = F / 0.071`) |
| Chamber pressure relief valve | Passive mechanical vent set at **`+80 hPa` gauge** (`≈ 5.7 N`) | Keeps `BMP180` below `1100 hPa` limit up to `1020 hPa` ambient (`~9.6 hPa` margin above `5.0 N` / `70.42 hPa` `G1` upper limit) |
| IMU sensor rigid mount | `MPU6050` (`0x69` primary / `0x68` fallback) fixed rigidly onto the probe hood chassis | EOI Table 2; enables `G4` level (`tilt <= 25°`) and motion veto calibration |
| Interconnect harness | 4-wire JST `3.3 V` I²C extension (`3V3`, `GND`, `SDA`, `SCL`, `400 kHz` target at M3) | EOI Fig. 4, `docs/TRD.md` §4.1 |
| DC LED excitation | High-CRI white (`WHITE`, default) or `525 nm` green (`GREEN_525NM`) LED powered from `5 V` USB breakout (`Rs = 100 Ω`, `~20 mA` DC) via `AO3400` N-MOSFET (`LED_EN` gate) | EOI §3b, Finding `F3` (pure DC eliminates integration beat artifacts) |

---

## 2. Fixed Optical Angles & Path Elements (EOI Baseline)

| Element | Locked Specification | Acceptance Metric |
| --- | --- | --- |
| Emitter polarizer angle | Linear polarizer film fixed at **`0°`** across the LED aperture (`LED 0°`) | Aligned mechanically to emitter bezel fiducial mark |
| Receiver polarizer angle | Orthogonal linear polarizer film fixed at **`90°`** over `APDS9960` (`0x39`) RGBC aperture (`APDS9960 90°`) | Cross-extinction minimum verified optically against emitter `0°` polarization axis |
| Contact optical window | **`2 mm` optically clear acrylic (PMMA)** planar window separating skin / finger cradle from internal optics & polarizers | Scratch-free transmittance across `R/G/B/C`; cleanable dry/70% IPA interface |
| Integration headroom | `APDS9960` `Nc = 9` cycles (`9 × 2.78 ms = 25.0 ms`) at `fs = 36 Hz` (`2.8 ms` frame headroom); effective full scale `FS_eff = 9225` counts | `G6`: blanched peak `< 0.80 × FS_eff` (`< 7380` counts); `G7`: `I_rel - I_base >= 120` counts |

---

## 3. Light-Tightness Requirement & Verification Gate

The matte-black 3D-printed hood and finger opening must form an enclosed, matte-black optical cavity blocking ambient room illumination during `BASELINE` dark checks and `RECORD`:

1. **Quantitative In-Trial Dark Gate (`G5`):** Mean LED-off dark reading across bracketing dark windows must satisfy:
   $$\bar{I}_{\text{dark}} \le 0.05 \times \text{FS}_{\text{eff}} = \mathbf{461\text{ counts}} \quad (\text{at } N_c = 9,\ \text{FS}_{\text{eff}} = 9225)$$
2. **Startup Boot Self-Check (`H-08`):** Prior to entering FSM `IDLE`, `BootCheck::run()` measures dark leakage (`LED_EN = OFF`) and stores per-unit baseline NVS offsets in `qcrt_nvs`. If boot dark counts exceed `0.05 × FS_eff` (`461` counts at `Nc = 9`), firmware exposes **`device_status = "Check hood"`** in `DEVICE_INFO` and `[BOOT_CHECK]`, blocking unverified measurements until the hood seal is inspected.
3. **OLED Interference Suppression (`FR-10`):** During `RECORD` (`10 s`), the `SSD1306` (`0x3C`) display is silenced to eliminate both I²C bus latency and stray OLED photon emission near the optical path.
4. **Ambient Recording:** Every pilot session logs room illuminance (`ambient_light_lux`) alongside `hood_id` so residual light leakage correlates can be audited offline.

---

## 4. Polarizer Alignment Marks & Assembly Verification

To prevent accidental parallel (`0° / 0°`) assembly during replaceable-film servicing across student labs:

- **Mechanical Alignment Marks:**
  - The 3D-printed emitter polarizer pocket carries a raised/embossed **`0°` alignment notch** along the hood longitudinal axis.
  - The `APDS9960` receiver polarizer bezel carries an orthogonal **`90°` alignment notch** perpendicular (confirm angular tolerance with mentor in §7) to the emitter axis.
  - Film coupons trimmed from sheet linear polarizers must carry an indelible silver/paint witness tick on their transmission axis aligned visibly with the printed `0°` or `90°` notch before seating.
- **Crossed-Extinction Acceptance Check (Bench Verification):**
  - Before closing the probe head, hold a spare film or shine the `0°` DC LED directly onto the receiver film at close range with `LED_EN = ON` and a neutral matte target removed.
  - Verify minimum dark/background transmission is achieved at the `90°` orientation mark relative to rotating the filter by `45°` or `90°` back toward parallel (`0°`), then record pass/fail in the unit build log (§6).

---

## 5. Optical Window Material & Cleaning Method

- **Window Material:** Clear **`2 mm` cast/extruded optical acrylic (PMMA)** disc/plate (`docs/HOOD_SPEC.md` §2, EOI Fig. 4). No unshielded polarizer film may be placed on the bare skin-contact face without an abrasion barrier unless explicitly approved by the mentor (§7).
- **Approved Cleaning Method (matches `docs/USER_GUIDE.md` §3):**
  1. Power off or disconnect the MYOSA unit before cleaning.
  2. Wipe the external `2 mm` optical acrylic window surface and interior matte-black finger cradle gently with a **70% isopropyl alcohol lint-free wipe**.
  3. Allow to air-dry completely before inserting the next participant's finger.
  4. **Prohibitions:** Never submerge the probe head (`APDS9960` / `BMP180` / `MPU6050` housings are non-hermetic electronics), never spray liquid cleaner directly into window perimeter seams, and never scrub polarizer films with abrasive wipes or acetone/solvents.

---

## 6. Per-Unit & Per-Session Logging Requirements

Every fabricated optical hood assembly must receive a unique pseudonymous hardware tag (`hood_id`, e.g., `HOOD-01`) logged both in the workshop build ledger and in every software session/export record:

| Context | Logged Field | Where Stored | Requirement |
| --- | --- | --- | --- |
| Software session & export | `hood_id` | SQLite `sessions.hood_id`, CSV/Parquet (`EXPORT_SCHEMA_VERSION = "1.1.0"`), `/api/v1/sessions` | Mandatory for pilot sessions (`docs/DATA_DICTIONARY.md`) |
| Illumination mode | `led_mode` | `sessions.led_mode` (`WHITE`, `GREEN_525NM`, `OFF`) & hardware config | Matches EOI `F3` / §3b LED driver config |
| Room illumination | `ambient_light_lux` | `sessions.ambient_light_lux` (float, lux) | Tracks stray-light environment alongside `G5` |
| Operator & firmware provenance | `operator_id`, `algo_version`, `firmware_version`, `config_hash` | Session metadata & every evaluated `Trial` / export | Ensures per-hood firmware & `NVS` offset provenance |
| Boot hood check | `device_status`, NVS `dark_*` | `DEVICE_INFO`, `[BOOT_CHECK]` serial line, ESP32 `qcrt_nvs` | Verifies dark leakage (`OK` vs `Check hood`) |
| Workshop unit build ledger | `hood_id`, window lot & measured thickness (`mm`), polarizer film lot & crossed-extinction pass, indenter/diaphragm seal test (`+80 hPa` vent check), print material & infill %, sign-off date | Physical / lab notebook indexed by `hood_id` | Required before pilot deployment |

---

## 7. Open Questions for Mentor (Pre-CAD Freeze)

The following geometric and optical choices are **deliberately left open** for faculty mentor review before freezing STL geometry and fabrication drawings:

1. **Optical Standoff Distance & Lateral LED–Sensor Pitch (mm):** What axial distance from the `2 mm` acrylic window surface to the `APDS9960` photodiode plane, and what center-to-center spacing (`mm`) between the LED emitter and `APDS9960` aperture, maximize blanch signal modulation (`G7 >= 120` counts across MST 1–10) while keeping `G6 < 0.80 × FS_eff` (`< 7380` counts)?
2. **Emitter / Detector Viewing Angles & Internal Baffle Septum:** Should the LED axis illuminate obliquely (e.g., angled toward the center of the `1.0 cm²` indenter zone) or perpendicular through an internal opaque matte-black septum wall, and what minimum septum clearance below the `2 mm` acrylic window prevents direct LED-to-photodiode internal crosstalk?
3. **Stack Ordering of Acrylic Window vs. `0° / 90°` Polarizers:** Confirm exact axial stack order from skin inward (e.g., Skin -> `2 mm` acrylic protective window -> air gap / septum -> `0°` emitter polarizer & `90°` `APDS9960` polarizer) so birefringence in stressed extruded PMMA does not partially depolarize crossed extinction under a `3 N–5 N` press load.
4. **Permissible Polarizer Angular Tolerance (`±°`):** What alignment tolerance around the nominal `0° / 90°` fiducial notches is acceptable for hand-trimmed linear polarizer film coupons without measurably degrading glare suppression?
5. **Finger-Aperture Elastomer Seal vs. Preload Interaction (`G1` vs. `G5`):** What compliant silicone/foam cuff lip geometry seals adult vs. pediatric finger circumferences to satisfy `G5 <= 461` counts in clinic lighting without exerting static preload exceeding `G1`'s `<= 7.0 hPa` baseline ceiling?
6. **PMMA Crazing vs. Borosilicate Alternative under 70% IPA:** Over repeated clinic wiping with `70%` isopropyl alcohol (`docs/USER_GUIDE.md`), does cast PMMA retain optical clarity across a pilot batch, or should the replaceable window socket accept thin borosilicate glass (e.g., `1–2 mm`) if solvent micro-crazing appears?
7. **LED Optical Part Selection for `F3` Ablation:** Lock exact part numbers, viewing half-angles, and radiant flux binning for both the high-CRI white LED (`WHITE`) and `525 nm` green LED (`GREEN_525NM`) to equalize initial baseline exposure at `Nc = 9` without gain re-ranging mid-study.
