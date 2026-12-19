#pragma once

#include <cstdint>

namespace qcrt::hw {

// I2C addresses on the shared 3.3 V bus. UNVERIFIED on hardware: see hardware/confirmations.yaml.
// The MPU6050 address below assumes the MYOSA board ties AD0 high; the code also probes the ALT address.
inline constexpr uint8_t I2C_ADDR_APDS9960    = 0x39;
inline constexpr uint8_t I2C_ADDR_BMP180      = 0x77;
inline constexpr uint8_t I2C_ADDR_MPU6050     = 0x69;  // MYOSA AccelAndGyro board default (AD0 high)
inline constexpr uint8_t I2C_ADDR_MPU6050_ALT = 0x68;  // Generic GY-521 fallback (AD0 low)
inline constexpr uint8_t I2C_ADDR_SSD1306     = 0x3C;
inline constexpr uint8_t I2C_ADDR_SI7021      = 0x40;  // Optional Legacy kit only

// MYOSA ESP32-WROOM-32E GPIO map. UNVERIFIED on hardware: see hardware/confirmations.yaml.
// (onboard LED=GPIO2, buzzer/MTDI=GPIO12; confirm that GPIO4 is not shared with the OLED reset)
inline constexpr int PIN_I2C_SDA = 21;
inline constexpr int PIN_I2C_SCL = 22;
inline constexpr int PIN_BTN     = 4;   // Push button to GND (internal pull-up; verify not wired to OLED_RESET)
inline constexpr int PIN_LED_EN  = 16;  // AO3400 gate via Rg=100 ohm, Rpd=10 kohm

// BLE GATT Service & Characteristics UUIDs (FR-11)
inline constexpr const char* BLE_DEVICE_NAME        = "WANTWO-qCRT";
inline constexpr const char* BLE_SVC_UUID           = "4fafc201-1fb5-459e-8fcc-c5c9c331914b";
inline constexpr const char* BLE_CHAR_CONTROL_UUID  = "4fafc201-1fb5-459e-8fcc-c5c9c331914c";
inline constexpr const char* BLE_CHAR_STATE_UUID    = "4fafc201-1fb5-459e-8fcc-c5c9c331914d";
inline constexpr const char* BLE_CHAR_FRAME_UUID    = "4fafc201-1fb5-459e-8fcc-c5c9c331914e";
inline constexpr const char* BLE_CHAR_RESULT_UUID   = "4fafc201-1fb5-459e-8fcc-c5c9c331914f";
inline constexpr const char* BLE_CHAR_DUMP_UUID     = "4fafc201-1fb5-459e-8fcc-c5c9c3319150";
inline constexpr const char* BLE_CHAR_DEVINFO_UUID  = "4fafc201-1fb5-459e-8fcc-c5c9c3319151";

}  // namespace qcrt::hw
