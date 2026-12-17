# WANTWO qCRT Deployment Guide (`Windows Laptop` & `Raspberry Pi`)

> All assets are bundled offline in `frontend/assets/` and `frontend/css/`. Once installed, the application makes zero outbound network requests.

## 1. Windows Laptop Deployment (Windows 10 / 11)

1. **Prerequisites:**
   - Install **Python 3.11 or 3.12**.
   - Ensure Bluetooth is enabled in **Windows Settings -> Bluetooth & devices**.
   - Install Visual C++ Build Tools (if building `core/` locally from source; otherwise prebuilt DLLs in `build/` are used).
2. **Install application:**
   ```powershell
   git clone https://github.com/atharveeee-netizen/myosa.git
   cd myosa
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -e "./python[ble,dev]"
   python scripts/build_core.py
   ```
3. **Launch hardware-first clinical UI:**
   ```powershell
   python -m qcrt.cli serve --host 127.0.0.1 --port 8000
   ```
   Open Microsoft Edge or Chrome at `http://127.0.0.1:8000/`.
4. **Optional modes:**
   - Simulator walkthrough (displays persistent amber demo banner): `python -m qcrt.cli serve --demo`
   - Bench calibration tool under **Device**: `python -m qcrt.cli serve --service`

---

## 2. Raspberry Pi Deployment (Raspberry Pi OS Bookworm / 64-bit)

1. **System packages & Bluetooth permissions:**
   ```bash
   sudo apt-get update
   sudo apt-get install -y python3 python3-venv python3-pip g++ bluetooth bluez libbluetooth-dev
   sudo usermod -aG bluetooth "$USER"
   sudo systemctl enable --now bluetooth
   ```
   Log out and back in so the `bluetooth` group applies (allowing non-root `bleak` BLE GATT scanning and connections).
2. **Build native C++ core and install Python gateway:**
   ```bash
   git clone https://github.com/atharveeee-netizen/myosa.git
   cd myosa
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -e "./python[ble]"
   python3 scripts/build_core.py
   ```
3. **Run in hardware mode (kiosk / local network bench setup):**
   ```bash
   python3 -m qcrt.cli serve --host 127.0.0.1 --port 8000
   ```
   Open Chromium in offline kiosk mode (`chromium-browser --kiosk http://127.0.0.1:8000/`).
   To bind to a LAN interface, add an authenticated TLS reverse proxy (Caddy/nginx) in front of `127.0.0.1:8000`.
