# WANTWO qCRT UI Design System (`docs/UI.md`)

## 1. Visual Language & Theme

- **Light clinical theme:** High-legibility neutral light surfaces (`--bg: #f8fafc`, `--surface: #ffffff`, `--surface-muted: #f1f5f9`) paired with slate borders (`--border: #cbd5e1`) and high-contrast ink (`--text: #0f172a`, `--text-muted: #475569`).
- **Single brand accent:** Clinical teal (`--accent: #0f766e`) reserved for primary CTAs, active navigation state, focus rings, and the live pressure fill indicator.
- **Strict status palette:** Green (`--status-ok`), amber (`--status-warn`), and red (`--status-err`) appear **exclusively** on status chips, validation banners, and the target pressure zone — never without both an icon and a plain-language text label. Refill time values are **never** color-coded against a clinical cutoff.

## 2. Typography & Readout Hierarchy

| Role | Token | Size | Rules |
| --- | --- | --- | --- |
| Base UI & forms | `--font-sans` (`Recursive`, system sans) | `>= 14px` (`15px–16px` default) | Minimum 14px everywhere visible to operators |
| Headings & result number | `--font-display` (`Archivo`, sans) | `64px` (`.result-value`) | Tabular numerals (`font-variant-numeric: tabular-nums`) |
| Device / subject IDs | `--font-mono` (`Source Code Pro`) | `14px` (`.id-code`) | Reserved for pseudonymous subject IDs, Bluetooth addresses, timestamps, and hashes |

## 3. Accessibility & Layout Rules

- **Touch targets:** All interactive controls (`.btn`, `.nav-item`, `.field-input`, `.field-select`, `<summary>`) enforce `min-height: 44px` and `min-width: 44px`.
- **Keyboard focus:** Visible `:focus-visible` outline (`2px solid var(--accent)`, `2px` offset) across all focusable elements.
- **Contrast:** Text and interactive surfaces meet WCAG 2.1 AA (`>= 4.5:1` for body copy and controls).
- **Responsive breakpoints:** Tested cleanly at `768px` (tablet stacked single-column main grid) and `1280px` (desktop split panel with navigation header, 360px side panel, and primary workspace).
- **Offline self-hosting:** Fonts load exclusively from `/assets/fonts/fonts.css` with zero external CDN requests.

## 4. Base Component Inventory (`frontend/css/app.css`)

- **Buttons (`.btn`, `.btn-primary`, `.btn-secondary`, `.btn-danger`):** Primary action, secondary utility, and cancel/destructive controls.
- **Cards (`.card`, `.card-header`, `.card-title`, `.card-subtitle`):** Neutral bordered containers grouping subject setup, live trial guidance, and recorded results.
- **Status Chip (`.status-chip`, `--ok`, `--warn`, `--err`):** Pill indicator combining an icon and plain-language label.
- **Banners (`.banner`, `--demo`, `--warn`, `--err`):** Full-width persistent status strip (e.g., `"Demo mode: simulated data"` in amber).
- **Gauge (`.gauge`, `.gauge-zone`, `.gauge-fill`, `.gauge-readout`):** Real-time contact pressure bar showing the 42–70 hPa green hold band.
- **Chart Frame (`.chart-frame`):** Bordered container framing the normalized optical recovery plot.
- **Toast (`.toast`):** Transient non-blocking confirmation or status message.
- **Disclosure (`.disclosure`, `.disclosure-body`):** Collapsible `<details>` container for channel details and advanced export options.
- **Data Table (`.table-wrap`, `.data-table`):** Horizontally scrollable clinical records table with tabular numeric alignment.
