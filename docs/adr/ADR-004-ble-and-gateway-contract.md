# ADR-004: Versioned BLE Protocol and Optional Local Gateway

- **Status:** Accepted
- **Findings Addressed:** F11, F12, FR-11, FR-22, FR-23
- **Context:** Field demonstrations must work standalone using the ESP32 + OLED + phone BLE log, while lab validation and a future Google Stitch UI require structured persistence and HTTP/WS APIs.
- **Decision:**
  1. Use packed binary BLE GATT payloads (`protocol_version = 1`) guarded by CRC-16/CCITT-FALSE and chunked `TRIAL_DUMP` recovery on notification drops.
  2. Isolate the FastAPI + SQLite gateway in `python/qcrt/gateway/` behind the frozen `contracts/openapi.yaml` v1.0 contract.
  3. Enforce `consent_verified == true` before exporting non-simulated sessions.
