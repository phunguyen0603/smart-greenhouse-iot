#include "hardware_manager.h"
#include <Wire.h>
#include <Adafruit_NeoPixel.h>
#include "DHT20.h"
#include "LiquidCrystal_I2C.h"
#include "ExtI2CSensors.h"
#include "espnow_protocol.h"
#include "espnow_slave.h"
#include "slave_config.h"

static SlaveHardwareState hw_state = {
    0,      // detected_caps
    0.0f,   // temp
    0.0f,   // humi
    0.0f,   // soil
    0.0f,   // lux
    0.0f,   // co2
    false,  // fan_state
    0,      // fan_speed
    false,  // pump_state
    true,   // lcd_state
    false   // light_state
};

static uint8_t active_fan_pin = PIN_RELAY_FAN;
static uint8_t active_fan_pin_2 = PIN_FAN_PAIR;
static uint8_t active_pump_pin = PIN_RELAY_PUMP;
static uint8_t active_pump_pin_2 = PIN_PUMP_PAIR;

static DHT20 dht20(&Wire);
static bool dht20_initialized = false;
static LiquidCrystal_I2C *lcd_ptr = nullptr;
static uint8_t detected_lcd_addr = 0;
static RS485Sensor slave_rs485;
static ExtI2CSensors slave_ext_i2c;
static Adafruit_NeoPixel slave_grow_light(GROW_LIGHT_COUNT, PIN_GROW_LIGHT, NEO_GRB + NEO_KHZ800);
static volatile bool lcd_dirty = false;
static bool light_was_detected_boot = false;
static bool grow_light_initialized = false;

static void set_relay(uint8_t pin, bool turn_on) {
#if RELAY_ACTIVE_LOW
    digitalWrite(pin, turn_on ? LOW : HIGH);
#else
    digitalWrite(pin, turn_on ? HIGH : LOW);
#endif
}

static void set_grow_light(bool turn_on, bool force = false) {
    if (!force && grow_light_initialized && hw_state.light_state == turn_on) {
        return;
    }
    hw_state.light_state = turn_on;
    uint32_t color = turn_on ? slave_grow_light.Color(255, 40, 120) : slave_grow_light.Color(0, 0, 0);
    for (uint16_t i = 0; i < GROW_LIGHT_COUNT; i++) {
        slave_grow_light.setPixelColor(i, color);
    }
    slave_grow_light.show();
}

static void set_fan_pwm(uint8_t speed_pct) {
    speed_pct = constrain(speed_pct, 0, 100);
    hw_state.fan_speed = speed_pct;
    hw_state.fan_state = (speed_pct > 0);
    if (active_fan_pin_2 > 0 && active_fan_pin_2 != active_fan_pin) {
        ledcDetachPin(active_fan_pin_2);
        pinMode(active_fan_pin_2, OUTPUT);
        set_relay(active_fan_pin_2, false);
    }
    if (speed_pct == 0) {
        ledcDetachPin(active_fan_pin);
        pinMode(active_fan_pin, OUTPUT);
        set_relay(active_fan_pin, false);
    } else if (speed_pct >= 100) {
        ledcDetachPin(active_fan_pin);
        pinMode(active_fan_pin, OUTPUT);
        set_relay(active_fan_pin, true);
    } else {
        int duty = map(speed_pct, 0, 100, 0, 255);
#if RELAY_ACTIVE_LOW
        duty = 255 - duty;
#endif
        analogWrite(active_fan_pin, duty);
    }
    Serial.printf("[Slave] FAN PWM pin=%u pair=%u speed=%u%%\n", active_fan_pin, active_fan_pin_2, speed_pct);
}

static bool probe_i2c_addr(uint8_t addr) {
    Wire.beginTransmission(addr);
    return (Wire.endTransmission() == 0);
}

// Kiểm tra cảm biến độ ẩm đất (Analog) bằng Pull-Up vs Pull-Down
// (analogRead trên ESP32-S3 ngắt trở kéo nội bộ)
static bool probe_analog_soil_present() {
    pinMode(PIN_SOIL_ANALOG, INPUT_PULLUP);
    delayMicroseconds(250);
    int d_pu = digitalRead(PIN_SOIL_ANALOG);

    pinMode(PIN_SOIL_ANALOG, INPUT_PULLDOWN);
    delayMicroseconds(250);
    int d_pd = digitalRead(PIN_SOIL_ANALOG);

    pinMode(PIN_SOIL_ANALOG, INPUT);
    return (d_pu == d_pd);
}

// Kiểm tra chân GPIO có đang gắn module hay để trống (floating: PULLUP=HIGH, PULLDOWN=LOW)
static bool probe_digital_module_present(uint8_t pin) {
#if !RELAY_ACTIVE_LOW
    ledcDetachPin(pin);
    pinMode(pin, INPUT_PULLUP);
    delayMicroseconds(250);
    int d_pu = digitalRead(pin);

    pinMode(pin, INPUT_PULLDOWN);
    delayMicroseconds(250);
    int d_pd = digitalRead(pin);

    pinMode(pin, OUTPUT);
    set_relay(pin, false);
    return (d_pu == d_pd);
#else
    return true;
#endif
}

void hardware_init() {
    pinMode(PIN_RELAY_FAN, OUTPUT);
    set_relay(PIN_RELAY_FAN, false);
    if (PIN_FAN_PAIR > 0) {
        pinMode(PIN_FAN_PAIR, OUTPUT);
        set_relay(PIN_FAN_PAIR, false);
    }
    pinMode(PIN_RELAY_PUMP, OUTPUT);
    set_relay(PIN_RELAY_PUMP, false);
    if (PIN_PUMP_PAIR > 0) {
        pinMode(PIN_PUMP_PAIR, OUTPUT);
        set_relay(PIN_PUMP_PAIR, false);
    }
    pinMode(PIN_STATUS_LED, OUTPUT);
    pinMode(PIN_BUTTON_PAIR, INPUT_PULLUP);
    digitalWrite(PIN_STATUS_LED, LOW);

    light_was_detected_boot = probe_digital_module_present(PIN_GROW_LIGHT);
    slave_grow_light.begin();
    slave_grow_light.setBrightness(200);
    grow_light_initialized = true;
    set_grow_light(false, true);

    Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
    Wire.setClock(100000);
    Wire.setTimeOut(1000);

    // Khởi tạo cổng UART nối với mạch chuyển RS485-UART
    slave_rs485.begin(Serial2, PIN_RS485_RX, PIN_RS485_TX);

    hardware_scan_and_read();
    hardware_update_lcd();
    Serial.printf("[Auto-Detect] Initial Caps=0x%04X (DHT20=%d LCD=%d Fan=%d Pump=%d Soil=%d RS485=%d GrowLight=%d FanPin=%u PumpPins=%u,%u)\n",
                  hw_state.detected_caps,
                  (hw_state.detected_caps & CAP_DHT20) ? 1 : 0,
                  (hw_state.detected_caps & CAP_LCD) ? 1 : 0,
                  (hw_state.detected_caps & CAP_FAN) ? 1 : 0,
                  (hw_state.detected_caps & CAP_PUMP) ? 1 : 0,
                  (hw_state.detected_caps & CAP_SOIL) ? 1 : 0,
                  (hw_state.detected_caps & CAP_RS485) ? 1 : 0,
                  (hw_state.detected_caps & CAP_GROW_LIGHT) ? 1 : 0,
                  active_fan_pin,
                  active_pump_pin,
                  active_pump_pin_2);
}

void hardware_scan_and_read() {
    uint16_t caps = 0;

    // 1. Quét DHT20 (0x38)
    if (probe_i2c_addr(DHT20_I2C_ADDR)) {
        caps |= CAP_DHT20;
        if (!dht20_initialized) {
            dht20.begin(PIN_I2C_SDA, PIN_I2C_SCL);
            dht20_initialized = true;
            delay(50);
        }
        dht20.read();
        float t = dht20.getTemperature();
        float h = dht20.getHumidity();
        if (!isnan(t) && !isnan(h) && t > 5.0f && t < 65.0f && h > 5.0f && h <= 100.0f) {
            hw_state.temp = t;
            hw_state.humi = h;
        }
    } else {
        dht20_initialized = false;
        hw_state.temp = 0.0f;
        hw_state.humi = 0.0f;
    }

    // 2. Quét LCD 16x2 (0x21, 0x27, 0x3F)
    uint8_t lcd_candidates[] = {LCD_I2C_ADDR_PRIMARY, LCD_I2C_ADDR_ALT1, LCD_I2C_ADDR_ALT2};
    uint8_t found_lcd = 0;
    for (uint8_t addr : lcd_candidates) {
        if (probe_i2c_addr(addr)) {
            found_lcd = addr;
            break;
        }
    }
    if (found_lcd != 0) {
        caps |= CAP_LCD;
        if (lcd_ptr == nullptr || detected_lcd_addr != found_lcd) {
            if (lcd_ptr != nullptr) {
                delete lcd_ptr;
            }
            detected_lcd_addr = found_lcd;
            lcd_ptr = new LiquidCrystal_I2C(detected_lcd_addr, 16, 2);
            lcd_ptr->begin();
            if (hw_state.lcd_state) lcd_ptr->backlight();
            else lcd_ptr->noBacklight();
        }
    } else if (lcd_ptr != nullptr) {
        delete lcd_ptr;
        lcd_ptr = nullptr;
        detected_lcd_addr = 0;
    }

    // 3. Quét Cảm biến độ ẩm đất (Analog)
    if (probe_analog_soil_present()) {
        caps |= CAP_SOIL;
        int raw = analogRead(PIN_SOIL_ANALOG);
        float moisture = map(raw, 100, 3200, 0, 100);
        hw_state.soil = constrain(moisture, 0.0f, 100.0f);
    } else {
        hw_state.soil = 0.0f;
    }

    // 4. Quét Quạt (D3-D4: GPIO 6,7), Bơm (D5-D6: GPIO 8,9), Đèn Grow Light (D7: GPIO 10)
    //    Mỗi ngoại vi khóa cứng vào đúng cổng Grove riêng, tuyệt đối không mượn chéo chân.
    static bool fan_was_detected = false;
    static bool pump_was_detected = false;
#if defined(CONFIG_IDF_TARGET_ESP32S3)
    if (hw_state.fan_state) {
        caps |= CAP_FAN;
    } else {
        if (probe_digital_module_present(PIN_RELAY_FAN)) {
            active_fan_pin = PIN_RELAY_FAN;
            active_fan_pin_2 = PIN_FAN_PAIR;
            fan_was_detected = true;
        } else if (probe_digital_module_present(PIN_FAN_PAIR)) {
            active_fan_pin = PIN_FAN_PAIR;
            active_fan_pin_2 = PIN_RELAY_FAN;
            fan_was_detected = true;
        } else {
            active_fan_pin = PIN_RELAY_FAN;
            active_fan_pin_2 = PIN_FAN_PAIR;
            fan_was_detected = false;
        }
        if (fan_was_detected) {
            caps |= CAP_FAN;
        }
    }

    active_pump_pin = PIN_RELAY_PUMP;
    active_pump_pin_2 = PIN_PUMP_PAIR;
    if (hw_state.pump_state) {
        caps |= CAP_PUMP;
    } else {
        pump_was_detected = probe_digital_module_present(PIN_RELAY_PUMP) || probe_digital_module_present(PIN_PUMP_PAIR);
        if (pump_was_detected) {
            caps |= CAP_PUMP;
        }
    }

    if (light_was_detected_boot || hw_state.light_state) {
        caps |= CAP_GROW_LIGHT;
    }
#else
    if (hw_state.fan_state || probe_digital_module_present(PIN_RELAY_FAN)) {
        fan_was_detected = true;
        caps |= CAP_FAN;
    } else {
        fan_was_detected = false;
    }
    if (hw_state.pump_state || probe_digital_module_present(PIN_RELAY_PUMP)) {
        pump_was_detected = true;
        caps |= CAP_PUMP;
    } else {
        pump_was_detected = false;
    }
    if (light_was_detected_boot || hw_state.light_state) {
        caps |= CAP_GROW_LIGHT;
    }
#endif

    // 5. Quét Cảm biến RS485 qua UART
    slave_rs485.poll();
    if (slave_rs485.getData().detected) {
        caps |= CAP_RS485;
    }

    // 6. Quét cảm biến I2C mở rộng (BH1750 Lux, SCD4x CO2)
    slave_ext_i2c.poll(Wire);
    const ExtI2CData &ext = slave_ext_i2c.getData();
    if (ext.has_light) {
        caps |= CAP_LIGHT;
        hw_state.lux = ext.lux;
    } else {
        hw_state.lux = 0.0f;
    }
    if (ext.has_co2) {
        caps |= CAP_CO2;
        hw_state.co2 = ext.co2_ppm;
    } else {
        hw_state.co2 = 0.0f;
    }

    hw_state.detected_caps = caps;
}

void hardware_update_lcd() {
    if (!(hw_state.detected_caps & CAP_LCD) || lcd_ptr == nullptr) return;

    if (hw_state.lcd_state) {
        lcd_ptr->backlight();
    } else {
        lcd_ptr->noBacklight();
    }

    char row0[17];
    char row1[17];
    const RS485Data &rs = slave_rs485.getData();
    if (hw_state.detected_caps & CAP_DHT20) {
        snprintf(row0, sizeof(row0), "T:%.1fC H:%.1f%%   ", hw_state.temp, hw_state.humi);
    } else if (rs.detected && rs.type == RS485_AIR_TH) {
        snprintf(row0, sizeof(row0), "T:%.1fC H:%.1f%%   ", rs.temp, rs.moist);
    } else {
        snprintf(row0, sizeof(row0), "%-16s", espnow_slave_get_device_id());
    }

    if (hw_state.detected_caps & CAP_SOIL) {
        snprintf(row1, sizeof(row1), "Soil:%3.0f%% F%d P%d ",
                 hw_state.soil, hw_state.fan_state ? 1 : 0, hw_state.pump_state ? 1 : 0);
    } else {
        snprintf(row1, sizeof(row1), "Fan:%d Pump:%d    ",
                 hw_state.fan_state ? 1 : 0, hw_state.pump_state ? 1 : 0);
    }

    lcd_ptr->setCursor(0, 0);
    lcd_ptr->print(row0);
    lcd_ptr->setCursor(0, 1);
    lcd_ptr->print(row1);
}

void hardware_mark_lcd_dirty() {
    lcd_dirty = true;
}

void hardware_flush_lcd_if_dirty() {
    if (lcd_dirty) {
        lcd_dirty = false;
        hardware_update_lcd();
    }
}

void hardware_apply_actuators(uint8_t fan_speed_pct, bool pump_on, bool lcd_on, bool light_on) {
    hw_state.pump_state = pump_on;
    hw_state.lcd_state = lcd_on;
    set_fan_pwm(fan_speed_pct);
    pinMode(active_pump_pin, OUTPUT);
    set_relay(active_pump_pin, hw_state.pump_state);
    if (active_pump_pin_2 > 0) {
        pinMode(active_pump_pin_2, OUTPUT);
        set_relay(active_pump_pin_2, hw_state.pump_state);
    }
    set_grow_light(light_on);
}

void hardware_apply_entity(uint8_t entity_type, uint8_t channel, float value) {
    switch (entity_type) {
        case ENT_FAN:
            if (channel == 0) {
                set_fan_pwm((uint8_t)constrain((int)value, 0, 100));
            }
            break;
        case ENT_PUMP:
        case ENT_VALVE:
            if (channel == 0) {
                hw_state.pump_state = (value > 0.5f);
                pinMode(active_pump_pin, OUTPUT);
                set_relay(active_pump_pin, hw_state.pump_state);
                if (active_pump_pin_2 > 0) {
                    pinMode(active_pump_pin_2, OUTPUT);
                    set_relay(active_pump_pin_2, hw_state.pump_state);
                }
            } else if (channel == 1 && active_pump_pin_2 > 0) {
                pinMode(active_pump_pin_2, OUTPUT);
                set_relay(active_pump_pin_2, value > 0.5f);
            }
            break;
        case ENT_LCD:
            if (channel == 0) {
                hw_state.lcd_state = (value > 0.5f);
            }
            break;
        case ENT_LIGHT:
            if (channel == 0) {
                set_grow_light(value > 0.5f);
            }
            break;
        default:
            break;
    }
}

void hardware_failsafe_shutdown() {
    if (hw_state.fan_state || hw_state.pump_state || hw_state.light_state) {
        hardware_apply_actuators(0, false, hw_state.lcd_state, false);
        hardware_update_lcd();
        Serial.println("[FAILSAFE] Mất kết nối Master > 45s -> Ngắt Quạt, Bơm & Đèn!");
    }
}

void hardware_set_status_led(bool on) {
    digitalWrite(PIN_STATUS_LED, on ? HIGH : LOW);
}

void hardware_blink_reset_led() {
    for (int i = 0; i < 5; i++) {
        digitalWrite(PIN_STATUS_LED, HIGH);
        delay(80);
        digitalWrite(PIN_STATUS_LED, LOW);
        delay(80);
    }
}

const SlaveHardwareState &hardware_get_state() {
    return hw_state;
}

const RS485Data &hardware_get_rs485() {
    return slave_rs485.getData();
}
