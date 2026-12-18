#include "myosa_hal.hpp"
#include "pins.hpp"

#ifdef ARDUINO
#include <Arduino.h>
#include <Wire.h>
#include <cmath>
#include <cstring>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/semphr.h>
#include <NimBLEDevice.h>
#include <Preferences.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

// Arduino ESP32 core 4.x releases BLE controller memory in initArduino() unless bleInUse() returns true;
// NimBLE-Arduino 1.4.3 does not set _bleLibraryInUse, so override it here.
extern "C" bool bleInUse(void) {
    return true;
}

namespace qcrt {

namespace {
// APDS9960 Raw Registers (Proposal 3b: 9 cycles x 2.78 ms, AVALID polling)
constexpr uint8_t APDS_REG_ENABLE  = 0x80;
constexpr uint8_t APDS_REG_ATIME   = 0x81;
constexpr uint8_t APDS_REG_CONTROL = 0x8F;
constexpr uint8_t APDS_REG_ID      = 0x92;
constexpr uint8_t APDS_REG_STATUS  = 0x93;
constexpr uint8_t APDS_REG_CDATAL  = 0x94;
constexpr uint8_t APDS_REG_CICLEAR = 0xE6;

// BMP180 Registers
constexpr uint8_t BMP_REG_CAL_START = 0xAA;
constexpr uint8_t BMP_REG_CHIP_ID   = 0xD0;
constexpr uint8_t BMP_CHIP_ID       = 0x55;
constexpr uint8_t BMP_REG_CTRL      = 0xF4;
constexpr uint8_t BMP_REG_DATA      = 0xF6;
constexpr uint8_t BMP_OSS           = 1;  // 7.5 ms conversion -> fits async 25-50 Hz

// MPU6050 Registers
constexpr uint8_t MPU_REG_GYRO_CONFIG  = 0x1B;
constexpr uint8_t MPU_REG_ACCEL_CONFIG = 0x1C;
constexpr uint8_t MPU_REG_PWR_MGMT_1   = 0x6B;
constexpr uint8_t MPU_REG_ACCEL_OUT    = 0x3B;
constexpr uint8_t MPU_REG_WHO_AM_I     = 0x75;

Adafruit_SSD1306 g_oled(128, 64, &Wire, -1);
bool g_oled_ready = false;

NimBLECharacteristic* g_char_state = nullptr;
NimBLECharacteristic* g_char_frame = nullptr;
NimBLECharacteristic* g_char_result = nullptr;
NimBLECharacteristic* g_char_dump = nullptr;
NimBLECharacteristic* g_char_devinfo = nullptr;
SemaphoreHandle_t g_i2c_mutex = nullptr;
QueueHandle_t g_cmd_queue = nullptr;
volatile bool g_ble_connected = false;
volatile uint16_t g_ble_mtu = 23;

uint16_t read_u16_le(const uint8_t* p) {
    return static_cast<uint16_t>(p[0]) | (static_cast<uint16_t>(p[1]) << 8);
}

uint32_t read_u32_le(const uint8_t* p) {
    return static_cast<uint32_t>(p[0]) |
           (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) |
           (static_cast<uint32_t>(p[3]) << 24);
}

float read_f32_le(const uint8_t* p) {
    const uint32_t bits = read_u32_le(p);
    float v = 0.0f;
    std::memcpy(&v, &bits, sizeof(v));
    return v;
}

class QcrtServerCallbacks final : public NimBLEServerCallbacks {
public:
    void onConnect(NimBLEServer* pServer, ble_gap_conn_desc* desc) override {
        g_ble_connected = true;
        if (pServer && desc) {
            pServer->updateConnParams(desc->conn_handle, 12, 24, 0, 200);
        }
    }
    void onMTUChange(uint16_t mtu, ble_gap_conn_desc* desc) override {
        (void)desc;
        g_ble_mtu = mtu;
    }
    void onDisconnect(NimBLEServer* pServer) override {
        (void)pServer;
        g_ble_connected = false;
        g_ble_mtu = 23;
        NimBLEDevice::startAdvertising();
    }
};

class QcrtControlCallbacks final : public NimBLECharacteristicCallbacks {
public:
    void onWrite(NimBLECharacteristic* pCharacteristic) override {
        if (!pCharacteristic || !g_cmd_queue) return;
        const auto val = pCharacteristic->getValue();
        const size_t n = val.size();
        const uint8_t* data = val.data();
        if (n == 0 || !data) return;

        ControlCommand cmd{};
        if (n == 1) {
            cmd.opcode = static_cast<BleOpcode>(data[0]);
            xQueueSend(g_cmd_queue, &cmd, 0);
            return;
        }
        // Full CRC-protected control frame: [ver(1), opcode(1), trial_id(4), hold_s(4), rec_s(4), led(1), ci(1), g9(1), flags(1), crc16(2)] = 20B
        if (n >= 20 && data[0] == PROTOCOL_VERSION) {
            const uint16_t exp_crc = crc16_ccitt(data, 18);
            const uint16_t act_crc = read_u16_le(data + 18);
            if (exp_crc != act_crc) return;
            cmd.opcode = static_cast<BleOpcode>(data[1]);
            cmd.trial_id = read_u32_le(data + 2);
            cmd.hold_duration_s = read_f32_le(data + 6);
            cmd.record_duration_s = read_f32_le(data + 10);
            cmd.led_mode = static_cast<LedMode>(data[14]);
            cmd.ci_method = static_cast<CiMethod>(data[15]);
            cmd.enable_g9_cold_hands = (data[16] != 0u);
            cmd.has_config_payload = (cmd.opcode == BleOpcode::SET_CONFIG);
            xQueueSend(g_cmd_queue, &cmd, 0);
        }
    }
};

QcrtServerCallbacks g_server_cb;
QcrtControlCallbacks g_control_cb;

// BMP180 calibration EEPROM
int16_t ac1 = 408, ac2 = -72, ac3 = -14383, b1 = 6190, b2 = 4, mb = -32768, mc = -8711, md = 2868;
uint16_t ac4 = 32741, ac5 = 32757, ac6 = 23153;

bool i2c_probe(uint8_t addr) {
    Wire.beginTransmission(addr);
    return Wire.endTransmission(true) == 0;
}

bool i2c_cmd(uint8_t addr, uint8_t reg) {
    Wire.beginTransmission(addr);
    Wire.write(reg);
    return Wire.endTransmission(true) == 0;
}

bool i2c_write8(uint8_t addr, uint8_t reg, uint8_t val) {
    Wire.beginTransmission(addr);
    Wire.write(reg);
    Wire.write(val);
    return Wire.endTransmission(true) == 0;
}

bool i2c_read8(uint8_t addr, uint8_t reg, uint8_t& out) {
    Wire.beginTransmission(addr);
    Wire.write(reg);
    if (Wire.endTransmission(true) != 0) return false;
    if (Wire.requestFrom(addr, static_cast<uint8_t>(1)) != 1) return false;
    out = Wire.read();
    return true;
}

bool i2c_read_bytes(uint8_t addr, uint8_t reg, uint8_t* out, size_t n) {
    Wire.beginTransmission(addr);
    Wire.write(reg);
    if (Wire.endTransmission(true) != 0) return false;
    const size_t got = Wire.requestFrom(addr, static_cast<uint8_t>(n));
    if (got < n) return false;
    for (size_t i = 0; i < n; ++i) out[i] = Wire.read();
    return true;
}

bool is_valid_apds_id(uint8_t id) {
    return id == 0xABu || id == 0x9Cu || id == 0xA8u || id == 0x9Eu;
}
}  // namespace

bool MyosaHal::begin(const Config& cfg) {
    if (!g_i2c_mutex) g_i2c_mutex = xSemaphoreCreateMutex();
    if (!g_cmd_queue) g_cmd_queue = xQueueCreate(8, sizeof(ControlCommand));

    pinMode(hw::PIN_BTN, INPUT_PULLUP);
    pinMode(hw::PIN_LED_EN, OUTPUT);
    digitalWrite(hw::PIN_LED_EN, LOW);

    Wire.begin(hw::PIN_I2C_SDA, hw::PIN_I2C_SCL);
    Wire.setClock(400000);

    // APDS9960 raw init: verify ID (0xAB/0x9C/0xA8/0x9E), ATIME = 256 - Nc (Nc=9 => 0xF7), AGAIN=16x (0x02), PON+AEN=0x03
    uint8_t apds_id = 0;
    apds_ready_ = i2c_read8(hw::I2C_ADDR_APDS9960, APDS_REG_ID, apds_id) && is_valid_apds_id(apds_id);
    if (apds_ready_) {
        apds_ready_ =
            i2c_write8(hw::I2C_ADDR_APDS9960, APDS_REG_ENABLE, 0x00) &&
            i2c_write8(hw::I2C_ADDR_APDS9960, APDS_REG_ATIME, static_cast<uint8_t>(256u - cfg.integration_cycles)) &&
            i2c_write8(hw::I2C_ADDR_APDS9960, APDS_REG_CONTROL, 0x02) &&
            i2c_write8(hw::I2C_ADDR_APDS9960, APDS_REG_ENABLE, 0x03);
    }

    // BMP180 chip ID and calibration EEPROM read
    bmp_ready_ = false;
    uint8_t bmp_id = 0;
    uint8_t cal[22] = {0};
    if (i2c_read8(hw::I2C_ADDR_BMP180, BMP_REG_CHIP_ID, bmp_id) && bmp_id == BMP_CHIP_ID &&
        i2c_read_bytes(hw::I2C_ADDR_BMP180, BMP_REG_CAL_START, cal, sizeof(cal))) {
        auto s16 = [&](int idx) { return static_cast<int16_t>((cal[idx] << 8) | cal[idx + 1]); };
        auto u16 = [&](int idx) { return static_cast<uint16_t>((cal[idx] << 8) | cal[idx + 1]); };
        ac1 = s16(0); ac2 = s16(2); ac3 = s16(4); ac4 = u16(6); ac5 = u16(8); ac6 = u16(10);
        b1 = s16(12); b2 = s16(14); mb = s16(16); mc = s16(18); md = s16(20);
        bmp_ready_ = (ac4 != 0u && ac4 != 0xFFFFu && ac5 != 0u && ac5 != 0xFFFFu);
        if (bmp_ready_) {
            float p_init = 0.0f, t_init = 0.0f;
            bool fresh_init = false;
            read_pressure_temp(p_init, t_init, fresh_init);
            delay(6);
            read_pressure_temp(p_init, t_init, fresh_init);
            delay(10);
            read_pressure_temp(p_init, t_init, fresh_init);
        }
    }

    // MPU6050 probe (MYOSA AccelAndGyro uses 0x69; fallback to 0x68), wake, and lock +/-2g & +/-250 dps
    if (i2c_probe(hw::I2C_ADDR_MPU6050)) {
        mpu_addr_ = hw::I2C_ADDR_MPU6050;
    } else if (i2c_probe(hw::I2C_ADDR_MPU6050_ALT)) {
        mpu_addr_ = hw::I2C_ADDR_MPU6050_ALT;
    }
    mpu_ready_ =
        i2c_write8(mpu_addr_, MPU_REG_PWR_MGMT_1, 0x01) &&
        i2c_write8(mpu_addr_, MPU_REG_GYRO_CONFIG, 0x00) &&
        i2c_write8(mpu_addr_, MPU_REG_ACCEL_CONFIG, 0x00);

    // SSD1306 OLED
    g_oled_ready = g_oled.begin(SSD1306_SWITCHCAPVCC, hw::I2C_ADDR_SSD1306);
    if (g_oled_ready) {
        g_oled.clearDisplay();
        g_oled.setTextColor(SSD1306_WHITE);
        g_oled.setTextSize(1);
        g_oled.setCursor(0, 0);
        g_oled.println("WANTWO qCRT READY");
        g_oled.display();
    }

    // NimBLE GATT Setup with MTU 247 + control write & reconnect callbacks (FR-11)
    NimBLEDevice::init(hw::BLE_DEVICE_NAME);
    NimBLEDevice::setMTU(247);
    NimBLEServer* srv = NimBLEDevice::createServer();
    srv->setCallbacks(&g_server_cb);
    NimBLEService* svc = srv->createService(hw::BLE_SVC_UUID);
    NimBLECharacteristic* ctrl = svc->createCharacteristic(
        hw::BLE_CHAR_CONTROL_UUID, NIMBLE_PROPERTY::WRITE | NIMBLE_PROPERTY::WRITE_NR
    );
    ctrl->setCallbacks(&g_control_cb);
    g_char_state = svc->createCharacteristic(hw::BLE_CHAR_STATE_UUID, NIMBLE_PROPERTY::READ | NIMBLE_PROPERTY::NOTIFY);
    g_char_frame = svc->createCharacteristic(hw::BLE_CHAR_FRAME_UUID, NIMBLE_PROPERTY::NOTIFY);
    g_char_result = svc->createCharacteristic(hw::BLE_CHAR_RESULT_UUID, NIMBLE_PROPERTY::READ | NIMBLE_PROPERTY::NOTIFY);
    g_char_dump = svc->createCharacteristic(hw::BLE_CHAR_DUMP_UUID, NIMBLE_PROPERTY::NOTIFY | NIMBLE_PROPERTY::INDICATE);
    g_char_devinfo = svc->createCharacteristic(hw::BLE_CHAR_DEVINFO_UUID, NIMBLE_PROPERTY::READ);
    g_char_devinfo->setValue(
        reinterpret_cast<const uint8_t*>(MANDATORY_DISCLAIMER),
        std::strlen(MANDATORY_DISCLAIMER)
    );
    svc->start();
    NimBLEDevice::getAdvertising()->addServiceUUID(hw::BLE_SVC_UUID);
    NimBLEDevice::getAdvertising()->start();
    Serial.printf(
        "[HAL] apds=%d bmp=%d mpu=%d(0x%02X) oled=%d btn=%d\n",
        apds_ready_ ? 1 : 0,
        bmp_ready_ ? 1 : 0,
        mpu_ready_ ? 1 : 0,
        mpu_addr_,
        g_oled_ready ? 1 : 0,
        digitalRead(hw::PIN_BTN)
    );
    return apds_ready_ && bmp_ready_ && mpu_ready_;
}

bool MyosaHal::lock_i2c(uint32_t timeout_ms) {
    if (!g_i2c_mutex) return true;
    return xSemaphoreTake(g_i2c_mutex, pdMS_TO_TICKS(timeout_ms)) == pdTRUE;
}

void MyosaHal::unlock_i2c() {
    if (g_i2c_mutex) xSemaphoreGive(g_i2c_mutex);
}

bool MyosaHal::pop_control_command(ControlCommand& out_cmd) {
    if (!g_cmd_queue) return false;
    return xQueueReceive(g_cmd_queue, &out_cmd, 0) == pdTRUE;
}

bool MyosaHal::ble_is_connected() const {
    return g_ble_connected;
}

uint16_t MyosaHal::ble_mtu() const {
    return g_ble_mtu;
}

uint64_t MyosaHal::clock_us() {
    return static_cast<uint64_t>(esp_timer_get_time());
}

void MyosaHal::delay_ms(uint32_t ms) {
    vTaskDelay(pdMS_TO_TICKS(ms));
}

bool MyosaHal::read_optical_rgbc(uint16_t out_rgbc[NUM_CHANNELS], bool& out_valid) {
    out_valid = false;
    if (!lock_i2c(25)) return false;
    uint8_t st = 0;
    if (!i2c_read8(hw::I2C_ADDR_APDS9960, APDS_REG_STATUS, st)) {
        unlock_i2c();
        return false;
    }
    if ((st & 0x01u) == 0u) {
        unlock_i2c();
        return true;  // AVALID not ready yet
    }
    if ((st & 0x80u) != 0u) {
        // Clear ALS saturation latch while still reading counts so Gate G6 observes clipping
        i2c_cmd(hw::I2C_ADDR_APDS9960, APDS_REG_CICLEAR);
    }
    uint8_t raw[8] = {0};
    const bool ok = i2c_read_bytes(hw::I2C_ADDR_APDS9960, APDS_REG_CDATAL, raw, sizeof(raw));
    unlock_i2c();
    if (!ok) return false;
    const uint16_t c = static_cast<uint16_t>(raw[0] | (raw[1] << 8));
    const uint16_t r = static_cast<uint16_t>(raw[2] | (raw[3] << 8));
    const uint16_t g = static_cast<uint16_t>(raw[4] | (raw[5] << 8));
    const uint16_t b = static_cast<uint16_t>(raw[6] | (raw[7] << 8));
    out_rgbc[0] = r; out_rgbc[1] = g; out_rgbc[2] = b; out_rgbc[3] = c;
    out_valid = true;
    return true;
}

bool MyosaHal::read_pressure_temp(float& out_pressure_hpa, float& out_temp_c, bool& out_fresh) {
    out_fresh = false;
    const uint64_t now = clock_us();
    if (!lock_i2c(15)) {
        out_pressure_hpa = last_pressure_hpa_;
        out_temp_c = last_temp_c_;
        return true;
    }
    if (bmp_stage_ == BmpStage::IDLE) {
        if (i2c_write8(hw::I2C_ADDR_BMP180, BMP_REG_CTRL, 0x2E)) {
            bmp_stage_ = BmpStage::WAIT_TEMP;
            bmp_ready_us_ = now + 5000ull;
        }
    } else if (bmp_stage_ == BmpStage::WAIT_TEMP && now >= bmp_ready_us_) {
        uint8_t d[2] = {0};
        if (i2c_read_bytes(hw::I2C_ADDR_BMP180, BMP_REG_DATA, d, 2)) {
            bmp_ut_ = static_cast<int32_t>((d[0] << 8) | d[1]);
            const int32_t x1 = static_cast<int32_t>(((static_cast<int64_t>(bmp_ut_) - ac6) * ac5) >> 15);
            const int32_t div = x1 + md;
            if (div != 0) {
                const int32_t x2 = (static_cast<int32_t>(mc) << 11) / div;
                const int32_t b5 = x1 + x2;
                last_temp_c_ = static_cast<float>((b5 + 8) >> 4) * 0.1f;
            }
        }
        if (i2c_write8(hw::I2C_ADDR_BMP180, BMP_REG_CTRL, static_cast<uint8_t>(0x34u + (BMP_OSS << 6)))) {
            bmp_stage_ = BmpStage::WAIT_PRESS;
            bmp_ready_us_ = now + 8000ull;
        } else {
            bmp_stage_ = BmpStage::IDLE;
        }
    } else if (bmp_stage_ == BmpStage::WAIT_PRESS && now >= bmp_ready_us_) {
        uint8_t d[3] = {0};
        if (i2c_read_bytes(hw::I2C_ADDR_BMP180, BMP_REG_DATA, d, 3)) {
            const int32_t up = ((static_cast<int32_t>(d[0]) << 16) | (static_cast<int32_t>(d[1]) << 8) | d[2]) >> (8 - BMP_OSS);
            const int32_t x1t = static_cast<int32_t>(((static_cast<int64_t>(bmp_ut_) - ac6) * ac5) >> 15);
            const int32_t div = x1t + md;
            if (div != 0) {
                const int32_t x2t = (static_cast<int32_t>(mc) << 11) / div;
                const int32_t b5 = x1t + x2t;
                const int32_t b6 = b5 - 4000;
                int32_t x1 = static_cast<int32_t>((static_cast<int64_t>(b2) * ((static_cast<int64_t>(b6) * b6) >> 12)) >> 11);
                int32_t x2 = (static_cast<int32_t>(ac2) * b6) >> 11;
                int32_t x3 = x1 + x2;
                const int32_t b3 = static_cast<int32_t>((((static_cast<int64_t>(ac1) * 4 + x3) << BMP_OSS) + 2) / 4);
                x1 = (static_cast<int32_t>(ac3) * b6) >> 13;
                x2 = static_cast<int32_t>((static_cast<int64_t>(b1) * ((static_cast<int64_t>(b6) * b6) >> 12)) >> 16);
                x3 = ((x1 + x2) + 2) >> 2;
                if (x3 >= -32768) {
                    const uint32_t b4 = static_cast<uint32_t>((static_cast<uint64_t>(ac4) * static_cast<uint32_t>(x3 + 32768)) >> 15);
                    if (b4 != 0u && up >= b3) {
                        const uint64_t b7 = static_cast<uint64_t>(up - b3) * (50000u >> BMP_OSS);
                        int32_t p = (b7 < 0x80000000ull)
                            ? static_cast<int32_t>((b7 * 2u) / b4)
                            : static_cast<int32_t>((b7 / b4) * 2u);
                        x1 = (p >> 8) * (p >> 8);
                        x1 = static_cast<int32_t>((static_cast<int64_t>(x1) * 3038) >> 16);
                        x2 = static_cast<int32_t>((-7357ll * p) >> 16);
                        p = p + ((x1 + x2 + 3791) >> 4);
                        last_pressure_hpa_ = static_cast<float>(p) * 0.01f;
                        out_fresh = true;
                    }
                }
            }
        }
        bmp_stage_ = BmpStage::IDLE;
    }
    unlock_i2c();
    out_pressure_hpa = last_pressure_hpa_;
    out_temp_c = last_temp_c_;
    return true;
}

bool MyosaHal::read_imu(float out_accel_g[3], float out_gyro_dps[3]) {
    uint8_t raw[14] = {0};
    if (!lock_i2c(15)) return false;
    const bool ok = i2c_read_bytes(mpu_addr_, MPU_REG_ACCEL_OUT, raw, sizeof(raw));
    unlock_i2c();
    if (!ok) return false;
    auto s16 = [&](int i) { return static_cast<int16_t>((raw[i] << 8) | raw[i + 1]); };
    out_accel_g[0] = static_cast<float>(s16(0)) / 16384.0f;
    out_accel_g[1] = static_cast<float>(s16(2)) / 16384.0f;
    out_accel_g[2] = static_cast<float>(s16(4)) / 16384.0f;
    out_gyro_dps[0] = static_cast<float>(s16(8)) / 131.0f;
    out_gyro_dps[1] = static_cast<float>(s16(10)) / 131.0f;
    out_gyro_dps[2] = static_cast<float>(s16(12)) / 131.0f;
    return true;
}

void MyosaHal::set_led(LedMode mode, bool on) {
    digitalWrite(hw::PIN_LED_EN, (on && mode != LedMode::OFF) ? HIGH : LOW);
}

bool MyosaHal::button_pressed_edge() {
    const bool cur = (digitalRead(hw::PIN_BTN) == HIGH);
    const uint64_t now = clock_us();
    bool edge = false;
    if (last_btn_state_ && !cur && (now - last_btn_edge_us_) > 200000ull) {
        edge = true;
        last_btn_edge_us_ = now;
    }
    last_btn_state_ = cur;
    return edge;
}

void MyosaHal::oled_update(
    FsmState state,
    float live_force_n,
    float target_min_n,
    float target_max_n,
    const TrialResult* result_or_null
) {
    if (!g_oled_ready || state == FsmState::RECORD) return;  // FR-10: silent in RECORD
    if (!lock_i2c(15)) return;
    static bool has_drawn = false;
    static FsmState last_drawn_state = FsmState::IDLE;
    static uint64_t last_drawn_us = 0;
    const uint64_t now = clock_us();
    const bool state_changed = !has_drawn || (state != last_drawn_state);
    const bool force_view = (state == FsmState::PRESS || state == FsmState::HOLD);
    if (!state_changed && (!force_view || (now - last_drawn_us) < 500000ull)) {
        unlock_i2c();
        return;
    }
    has_drawn = true;
    last_drawn_state = state;
    last_drawn_us = now;
    g_oled.clearDisplay();
    g_oled.setTextSize(1);
    g_oled.setCursor(0, 0);
    g_oled.print("STATE: ");
    g_oled.println(state_name(state));

    if (state == FsmState::PRESS || state == FsmState::HOLD) {
        g_oled.setCursor(0, 18);
        g_oled.print("Force: ");
        g_oled.print(live_force_n, 2);
        g_oled.println(" N");
        g_oled.setCursor(0, 30);
        g_oled.print("Band: ");
        g_oled.print(target_min_n, 1);
        g_oled.print("-");
        g_oled.print(target_max_n, 1);
        g_oled.println(" N");
    } else if (state == FsmState::RESULT && result_or_null) {
        g_oled.setCursor(0, 16);
        if (result_or_null->passed && result_or_null->has_headline) {
            g_oled.print("t90_opt=");
            g_oled.print(result_or_null->t90_optical_s, 2);
            g_oled.print("s ");
            g_oled.println(channel_name(result_or_null->primary_channel));
            g_oled.setCursor(0, 28);
            g_oled.print("fit CI [");
            g_oled.print(result_or_null->fit_ci_low_s, 2);
            g_oled.print(",");
            g_oled.print(result_or_null->fit_ci_high_s, 2);
            g_oled.println("]");
        } else {
            g_oled.print("REJECTED: ");
            g_oled.println(gate_name(result_or_null->primary_failed_gate));
        }
    }
    g_oled.setCursor(0, 54);
    g_oled.print("NON-DIAGNOSTIC");
    g_oled.display();
    unlock_i2c();
}

void MyosaHal::ble_notify_state(const uint8_t* payload, size_t len) {
    if (g_ble_connected && g_char_state && payload && len > 0) {
        g_char_state->setValue(const_cast<uint8_t*>(payload), len);
        g_char_state->notify();
    }
}

void MyosaHal::ble_notify_frame(const uint8_t* payload, size_t len) {
    if (g_ble_connected && g_char_frame && payload && len > 0) {
        g_char_frame->setValue(const_cast<uint8_t*>(payload), len);
        g_char_frame->notify();
    }
}

void MyosaHal::ble_notify_result(const uint8_t* payload, size_t len) {
    if (g_ble_connected && g_char_result && payload && len > 0) {
        g_char_result->setValue(const_cast<uint8_t*>(payload), len);
        g_char_result->notify();
    }
}

void MyosaHal::ble_notify_dump_chunk(const uint8_t* payload, size_t len) {
    if (g_ble_connected && g_char_dump && payload && len > 0) {
        g_char_dump->setValue(const_cast<uint8_t*>(payload), len);
        g_char_dump->notify();
    }
}

bool MyosaHal::nvs_load_offsets(UnitOffsets& out_offsets) {
    Preferences prefs;
    if (!prefs.begin("qcrt_cal", true)) return false;
    const bool valid = prefs.getBool("valid", false);
    if (!valid) {
        prefs.end();
        return false;
    }
    out_offsets.dark_rgbc[0] = prefs.getUShort("dark_r", 0);
    out_offsets.dark_rgbc[1] = prefs.getUShort("dark_g", 0);
    out_offsets.dark_rgbc[2] = prefs.getUShort("dark_b", 0);
    out_offsets.dark_rgbc[3] = prefs.getUShort("dark_c", 0);
    out_offsets.pressure_offset_hpa = prefs.getFloat("p_off", 1013.25f);
    out_offsets.valid = true;
    prefs.end();
    return true;
}

bool MyosaHal::nvs_save_offsets(const UnitOffsets& offsets) {
    Preferences prefs;
    if (!prefs.begin("qcrt_cal", false)) return false;
    prefs.putUShort("dark_r", offsets.dark_rgbc[0]);
    prefs.putUShort("dark_g", offsets.dark_rgbc[1]);
    prefs.putUShort("dark_b", offsets.dark_rgbc[2]);
    prefs.putUShort("dark_c", offsets.dark_rgbc[3]);
    prefs.putFloat("p_off", offsets.pressure_offset_hpa);
    prefs.putBool("valid", offsets.valid);
    prefs.end();
    return true;
}

void MyosaHal::set_boot_status(DeviceHealthStatus status) {
    if (!g_char_devinfo) return;
    const char* status_str = (status == DeviceHealthStatus::OK) ? "OK" : "Check hood";
    char buf[240];
    snprintf(
        buf,
        sizeof(buf),
        "fw=%s;proto=%u;algo=%s;device_status=%s | %s",
        FIRMWARE_VERSION,
        static_cast<unsigned>(PROTOCOL_VERSION),
        ALGO_VERSION,
        status_str,
        MANDATORY_DISCLAIMER
    );
    g_char_devinfo->setValue(
        reinterpret_cast<const uint8_t*>(buf),
        std::strlen(buf)
    );
}

bool MyosaHal::run_i2c_diagnostic(I2cDiagReport& out) {
    out = I2cDiagReport{};
    out.clock_hz = 400000u;
    set_led(LedMode::OFF, false);

    if (!lock_i2c(100)) return false;
    Wire.setClock(out.clock_hz);
    uint8_t id = 0;
    if (i2c_read8(hw::I2C_ADDR_APDS9960, APDS_REG_ID, id)) {
        out.apds_ack = is_valid_apds_id(id);
        out.apds_id = id;
    }
    id = 0;
    if (i2c_read8(hw::I2C_ADDR_BMP180, BMP_REG_CHIP_ID, id)) {
        out.bmp_ack = (id == BMP_CHIP_ID);
        out.bmp_id = id;
    }
    if (i2c_probe(hw::I2C_ADDR_MPU6050)) {
        out.mpu_ack = true;
        out.mpu_addr = hw::I2C_ADDR_MPU6050;
    } else if (i2c_probe(hw::I2C_ADDR_MPU6050_ALT)) {
        out.mpu_ack = true;
        out.mpu_addr = hw::I2C_ADDR_MPU6050_ALT;
    }
    if (out.mpu_ack) {
        uint8_t who = 0;
        if (i2c_read8(out.mpu_addr, MPU_REG_WHO_AM_I, who)) {
            out.mpu_who = who;
        }
    }
    out.oled_ack = i2c_probe(hw::I2C_ADDR_SSD1306);
    unlock_i2c();

    const uint8_t mpu_target = out.mpu_ack ? out.mpu_addr : mpu_addr_;
    uint64_t sum_us = 0;
    uint32_t min_us = 0xFFFFFFFFu;
    uint32_t max_us = 0u;
    uint16_t nacks = 0u;
    constexpr uint16_t kReads = 1000u;
    out.reads_attempted = kReads;

    for (uint16_t i = 0; i < kReads; ++i) {
        if (!lock_i2c(25)) {
            ++nacks;
            continue;
        }
        uint8_t st = 0;
        uint8_t apds_raw[8] = {0};
        uint8_t bmp_raw[3] = {0};
        uint8_t imu_raw[14] = {0};

        const uint64_t t0 = clock_us();
        bool ok = i2c_read8(hw::I2C_ADDR_APDS9960, APDS_REG_STATUS, st);
        if (ok) ok = i2c_read_bytes(hw::I2C_ADDR_APDS9960, APDS_REG_CDATAL, apds_raw, sizeof(apds_raw));
        if (ok) ok = i2c_read_bytes(hw::I2C_ADDR_BMP180, BMP_REG_DATA, bmp_raw, sizeof(bmp_raw));
        if (ok) ok = i2c_read_bytes(mpu_target, MPU_REG_ACCEL_OUT, imu_raw, sizeof(imu_raw));
        const uint32_t dt = static_cast<uint32_t>(clock_us() - t0);
        unlock_i2c();

        if (!ok) {
            ++nacks;
        } else {
            sum_us += dt;
            if (dt < min_us) min_us = dt;
            if (dt > max_us) max_us = dt;
        }
        if ((i & 0x3Fu) == 0x3Fu) {
            vTaskDelay(1);
        }
    }

    const uint16_t good = (kReads > nacks) ? static_cast<uint16_t>(kReads - nacks) : 0u;
    out.nacks = nacks;
    out.read_min_us = (good > 0u) ? min_us : 0u;
    out.read_max_us = (good > 0u) ? max_us : 0u;
    out.read_mean_us = (good > 0u) ? static_cast<uint32_t>(sum_us / good) : 0u;

    // 2.0 s optical AVALID + multi-sensor cadence check at ~36 Hz (M3-01 / NFR-03)
    const uint64_t cad_start = clock_us();
    uint64_t first_sample_us = 0;
    uint64_t prev_sample_us = 0;
    uint64_t last_sample_us = 0;
    uint16_t rgbc[NUM_CHANNELS] = {0};
    float p = 0.0f, tc = 0.0f;
    bool p_fresh = false;
    float acc[3] = {0}, gyr[3] = {0};
    while ((clock_us() - cad_start) < 2000000ull) {
        bool valid = false;
        if (read_optical_rgbc(rgbc, valid) && valid) {
            const uint64_t sample_ts = clock_us();
            read_pressure_temp(p, tc, p_fresh);
            read_imu(acc, gyr);
            if (out.cadence_frames == 0u) {
                first_sample_us = sample_ts;
            } else if ((sample_ts - prev_sample_us) > 41667ull) {
                ++out.cadence_missed;
            }
            prev_sample_us = sample_ts;
            last_sample_us = sample_ts;
            ++out.cadence_frames;
        }
        vTaskDelay(pdMS_TO_TICKS(5));
    }
    if (out.cadence_frames > 1u && last_sample_us > first_sample_us) {
        out.cadence_hz = static_cast<float>(out.cadence_frames - 1u) /
                         (static_cast<float>(last_sample_us - first_sample_us) * 1e-6f);
    }
    return true;
}

bool MyosaHal::run_20s_stress_diagnostic(StressDiagReport& out) {
    out = StressDiagReport{};
    out.duration_ms = 20000u;

    double d_sum[NUM_CHANNELS] = {0}, d_sq[NUM_CHANNELS] = {0};
    double l_sum[NUM_CHANNELS] = {0}, l_sq[NUM_CHANNELS] = {0};
    double p_sum = 0.0, p_sq = 0.0, t_sum = 0.0;
    double ax_sum = 0.0, ay_sum = 0.0, az_sum = 0.0;
    double a2_sum = 0.0, g2_sum = 0.0;
    uint32_t mpu_cnt = 0u, pt_cnt = 0u;

    uint16_t rgbc[NUM_CHANNELS] = {0};
    float p_hpa = 0.0f, temp_c = 0.0f;
    float acc[3] = {0.0f, 0.0f, 0.0f};
    float gyr[3] = {0.0f, 0.0f, 0.0f};

    // Start 2.0 s dark phase with LED OFF, then 18.0 s lit phase (total 20.0 s)
    const LedMode white_led = static_cast<LedMode>(0);
    set_led(white_led, false);
    const uint64_t t_start = clock_us();
    uint64_t first_us = 0, prev_us = 0, last_us = 0;
    bool led_active = false;
    TickType_t last_wake = xTaskGetTickCount();
    const TickType_t period_ticks = pdMS_TO_TICKS(28);

    while ((clock_us() - t_start) < 20000000ull) {
        vTaskDelayUntil(&last_wake, period_ticks);
        const uint64_t elapsed_us = clock_us() - t_start;
        if (!led_active && elapsed_us >= 2000000ull) {
            led_active = true;
            set_led(white_led, true);
        }

        bool opt_valid = false;
        if (!read_optical_rgbc(rgbc, opt_valid)) {
            ++out.i2c_errors;
            continue;
        }
        if (!opt_valid) {
            vTaskDelay(pdMS_TO_TICKS(3));
            if (!read_optical_rgbc(rgbc, opt_valid)) {
                ++out.i2c_errors;
                continue;
            }
        }
        if (!opt_valid) {
            ++out.missed_samples;
            continue;
        }

        const uint64_t now_us = clock_us();
        if (out.frames_total == 0u) {
            first_us = now_us;
        } else if ((now_us - prev_us) > 41667ull) {
            ++out.missed_samples;
        }
        prev_us = now_us;
        last_us = now_us;
        ++out.frames_total;

        if (!led_active) {
            ++out.dark_frames;
            for (size_t k = 0; k < NUM_CHANNELS; ++k) {
                const double v = static_cast<double>(rgbc[k]);
                d_sum[k] += v;
                d_sq[k] += v * v;
            }
        } else {
            ++out.lit_frames;
            for (size_t k = 0; k < NUM_CHANNELS; ++k) {
                const double v = static_cast<double>(rgbc[k]);
                l_sum[k] += v;
                l_sq[k] += v * v;
            }
        }

        bool p_fresh = false;
        if (!read_pressure_temp(p_hpa, temp_c, p_fresh)) {
            ++out.i2c_errors;
        } else {
            ++pt_cnt;
            p_sum += static_cast<double>(p_hpa);
            p_sq += static_cast<double>(p_hpa) * static_cast<double>(p_hpa);
            t_sum += static_cast<double>(temp_c);
        }

        if (!read_imu(acc, gyr)) {
            ++out.i2c_errors;
        } else {
            ++mpu_cnt;
            ax_sum += acc[0];
            ay_sum += acc[1];
            az_sum += acc[2];
            a2_sum += static_cast<double>(acc[0] * acc[0] + acc[1] * acc[1] + acc[2] * acc[2]);
            g2_sum += static_cast<double>(gyr[0] * gyr[0] + gyr[1] * gyr[1] + gyr[2] * gyr[2]);
        }
    }

    set_led(white_led, false);
    if (out.frames_total > 1u && last_us > first_us) {
        out.cadence_hz = static_cast<float>(out.frames_total - 1u) /
                         (static_cast<float>(last_us - first_us) * 1e-6f);
    }
    auto calc_std = [](double sum, double sq, uint32_t cnt, float& mean_out, float& std_out) {
        if (cnt == 0u) return;
        const double m = sum / static_cast<double>(cnt);
        const double var = (sq / static_cast<double>(cnt)) - (m * m);
        mean_out = static_cast<float>(m);
        std_out = static_cast<float>(var > 0.0 ? std::sqrt(var) : 0.0);
    };
    for (size_t k = 0; k < NUM_CHANNELS; ++k) {
        calc_std(d_sum[k], d_sq[k], out.dark_frames, out.dark_mean[k], out.dark_std[k]);
        calc_std(l_sum[k], l_sq[k], out.lit_frames, out.lit_mean[k], out.lit_std[k]);
    }
    calc_std(p_sum, p_sq, pt_cnt, out.press_mean_hpa, out.press_std_hpa);
    if (pt_cnt > 0u) {
        out.temp_mean_c = static_cast<float>(t_sum / static_cast<double>(pt_cnt));
    }
    if (mpu_cnt > 0u) {
        const double inv = 1.0 / static_cast<double>(mpu_cnt);
        const double mx = ax_sum * inv, my = ay_sum * inv, mz = az_sum * inv;
        const double acc_var = (a2_sum * inv) - (mx * mx + my * my + mz * mz);
        out.accel_rms_g = static_cast<float>(acc_var > 0.0 ? std::sqrt(acc_var) : 0.0);
        out.gyro_rms_dps = static_cast<float>(std::sqrt(g2_sum * inv));
    }
    out.free_heap_bytes = static_cast<uint32_t>(esp_get_free_heap_size());
    out.min_free_heap_bytes = static_cast<uint32_t>(esp_get_minimum_free_heap_size());
    return true;
}

}  // namespace qcrt

#endif  // ARDUINO
