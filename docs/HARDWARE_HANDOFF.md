# Hardware handoff: first bring-up

One page for the person building and testing the unit. Software and the app are already tested on a simulator.
**Nothing about the real hardware has been verified yet.** Your job is to check it and report what you find.

## Safety
- **Not for use on people.** Test on the bench only until an approved protocol says otherwise.
- Power from a **power bank only**. Never connect it to mains while a finger could be on it.
- The LED runs from the **5 V rail through a MOSFET**, never from the 3.3 V regulator.
- Keep the hood closed during optical readings. Check nothing gets hot (the LED window should stay barely warm).
- Disclaimer shown by the product: Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.

## Wiring (from the proposal's Figure 4: check it against your board before powering)
| Part | Connects to | Notes |
|---|---|---|
| APDS9960, BMP180, MPU6050, SSD1306 | MYOSA I2C port: SDA = GPIO 21, SCL = GPIO 22, 3.3 V, GND | Addresses expected: 0x39, 0x77, 0x69 (or 0x68), 0x3C |
| Start button | GPIO 4 to GND | Internal pull-up. Check GPIO 4 is not shared with the OLED reset |
| LED driver | GPIO 16 to the gate of an AO3400 through 100 ohm, 10 kohm gate to GND | LED from the 5 V rail with a 100 ohm series resistor (about 20 mA) |

The pin numbers above come from `firmware/include/pins.hpp`. If your hardware differs, tell us; do not just rewire and say nothing.

## Steps
1. Wire the unit and check every connection before power.
2. Flash the firmware: [FLASHING.md](FLASHING.md).
3. Run the guided bring-up capture:
   `python scripts/bringup_capture.py --port COM5 --unit UNIT-01`
   It checks that all sensors answer, that the I2C bus is clean at 400 kHz, the optical baseline, a 20 s stress run
   and the on-device analysis time. The limits it applies are provisional starting points.
4. Fill in `hardware/confirmations.yaml`: for each item set `status: CONFIRMED`, `observed_value`, `confirmed_by`
   and `date`. If the hardware differs from the code, use `CORRECTED` and describe what you found.
   Check your file with `python scripts/check_confirmations.py --summary`.
5. Pneumatics, no people: hang known masses on the indenter, record the chamber pressure, then run
   `python scripts/bench_dead_weight.py masses.csv --out dead_weight_report.json`
   (CSV columns `mass_g,pressure_pa[,direction]`, include a 0 g row). This measures the real piston area.
   Also record the relief valve opening pressure.
6. Start the app (`qcrt serve`), open the Device screen, scan and connect. Run a measurement on a test object.
   If Bluetooth gives trouble, report what the app shows.

## What to send back
- The whole `hardware_logs/...` folder from step 3.
- Your edited `hardware/confirmations.yaml`.
- The dead-weight CSV and report, and the relief valve value.
- Photos of the wiring and the hood.
- Anything that surprised you, even if it seems minor.

## Common problems
| Problem | Likely cause |
|---|---|
| A sensor shows `apds=0`, `bmp=0` or `mpu=0` | Loose cable, wrong address, or module not on the bus |
| `nacks` above 0 at 400 kHz | Long or loose I2C leads, too many pull-ups. Try shorter leads |
| Boot check says `Check hood` | Stray light or hood not closed |
| Display blank | Wrong address or reset pin. Trials still run without it |
| Pressure reads about 1000 hPa and never changes | Chamber not sealed or sensor not in the chamber |
