# Data Models & Schemas (.spec/Schema.md)

## 1. SensorFrame (32 bytes BLE / C Struct)
| Field | Type | Description |
| --- | --- | --- |
| `seq_no` | `uint32` | Monotonic frame sequence index |
| `timestamp_us` | `uint64` | Microsecond monotonic timestamp |
| `pressure_hpa` | `float32` | Ambient-zeroed chamber gauge pressure (`hPa`) |
| `temp_c` | `float32` | BMP180 / optional SI7021 temperature (`C`) |
| `r`, `g`, `b`, `c` | `uint16[4]` | APDS9960 16-bit raw counts (`FS = 9225` at `Nc=9`) |
| `accel_mg` | `float32[3]` | MPU6050 acceleration (`g`) |
| `gyro_dps` | `float32[3]` | MPU6050 angular velocity (`deg/s`) |
| `flags` | `uint16` | `LED_ON`, `MISSED_SAMPLE`, `PRESSURE_FRESH`, `COLD_HANDS_VALID` |

## 2. TrialResult JSON Schema (Gateway `/api/v1/trials/{id}`)
- `trial_id`, `session_id`, `subject_code`, `source_type` (`simulated` | `bench` | `ble`), `consent_verified` (`bool`)
- `passed` (`bool`), `failed_gate_mask` (`int`), `primary_failed_gate` (`string | null`)
- `primary_channel` (`"R"|"G"|"B"|"C"|null`), `t90_optical_s` (`float | null`), `fit_ci_low_s`, `fit_ci_high_s`, `ci_method` (`"residual"|"moving_block"`)
- `channels`: `{R, G, B, C}` each with `tau_s`, `t90_optical_s`, `t90_interp_s`, `r2`, `amplitude`, `offset`, `contrast_counts`, `ci_residual`, `ci_moving_block`, `passed`
- `config_hash` (`uint32` hex), `firmware_version`, `protocol_version`, `mandatory_disclaimer`

## 3. OpenViking Memory URI Mapping
- `viking://projects/myosa-qcrt/state`
- `viking://projects/myosa-qcrt/bench-reports`
- `viking://projects/myosa-qcrt/golden-vectors`
