#include "sensor_lcd_task.h"
#include <Wire.h>
#include <Adafruit_NeoPixel.h>
#include "DHT20.h"
#include "LiquidCrystal_I2C.h"
#include "global.h"
#include "espnow_transport.h"

/** Resolve air temp & humidity from an online paired ESP-NOW Slave (when Master has no air sensor). */
static bool resolve_slave_climate_fallback(float &out_temp, float &out_humi) {
    uint32_t now_ms = millis();
    int count = (glob_slave_count > MAX_SLAVES) ? MAX_SLAVES : glob_slave_count;
    for (int i = 0; i < count; i++) {
        const SlaveNodeInfo &s = glob_slaves[i];
        if (!s.is_paired || s.last_seen_ms == 0 || (now_ms - s.last_seen_ms) > 30000) {
            continue;
        }
        bool s_has_dht = ((s.caps_mask & CAP_DHT20) != 0) &&
                         s.temp >= 5.0f && s.temp < 65.0f &&
                         s.humi >= 5.0f && s.humi <= 100.0f;
        if (s_has_dht) {
            out_temp = s.temp;
            out_humi = s.humi;
            return true;
        }
        bool rs_air_like = (s.rs485_type == RS485_AIR_TH) ||
                           (s.rs485_type == RS485_SOIL_2IN1 &&
                            (s.caps_mask & CAP_DHT20) == 0 &&
                            s.rs485_ec <= 0.0f && s.rs485_ph <= 0.1f &&
                            s.rs485_n == 0 && s.rs485_p == 0 && s.rs485_k == 0);
        if (((s.caps_mask & CAP_RS485) != 0) && rs_air_like &&
            s.rs485_temp >= 5.0f && s.rs485_temp < 65.0f &&
            s.rs485_moist >= 5.0f && s.rs485_moist <= 100.0f) {
            out_temp = s.rs485_temp;
            out_humi = s.rs485_moist;
            return true;
        }
    }
    return false;
}

static DHT20 dht20(&Wire);
static bool dht20_initialized = false;
static LiquidCrystal_I2C *lcd_ptr = nullptr;
static uint8_t detected_lcd_addr = 0;
static RS485Sensor master_rs485;
static ExtI2CSensors master_ext_i2c;
static Adafruit_NeoPixel grow_light(GROW_LIGHT_COUNT, GROW_LIGHT_PIN, NEO_GRB + NEO_KHZ800);

static uint8_t active_fan_pin = PIN_FAN_DEFAULT;
static uint8_t active_fan_pin_2 = 7;
static uint8_t active_pump_pin = PIN_PUMP_DEFAULT;
static uint8_t active_pump_pin_2 = 9;
static bool light_was_detected_boot = false;

#define FILTER_WINDOW 5
#define EMA_ALPHA     0.25f

static float get_median(float arr[], int n) {
    float sorted[FILTER_WINDOW];
    for (int i = 0; i < n; i++) sorted[i] = arr[i];

    for (int i = 0; i < n - 1; i++) {
        for (int j = 0; j < n - i - 1; j++) {
            if (sorted[j] > sorted[j + 1]) {
                float tmp = sorted[j];
                sorted[j] = sorted[j + 1];
                sorted[j + 1] = tmp;
            }
        }
    }
    return sorted[n / 2];
}

static bool probe_i2c_addr(uint8_t addr) {
    Wire.beginTransmission(addr);
    return (Wire.endTransmission() == 0);
}

static bool probe_analog_soil_present() {
    // Use digitalRead with internal pull-up/pull-down because analogRead() on ESP32-S3
    // detaches the digital pull resistors and leaves an unplugged pin floating.
    pinMode(PIN_SOIL_ANALOG, INPUT_PULLUP);
    delayMicroseconds(250);
    int d_pu = digitalRead(PIN_SOIL_ANALOG);

    pinMode(PIN_SOIL_ANALOG, INPUT_PULLDOWN);
    delayMicroseconds(250);
    int d_pd = digitalRead(PIN_SOIL_ANALOG);

    pinMode(PIN_SOIL_ANALOG, INPUT);
    return (d_pu == d_pd);
}

static bool probe_digital_module_present(uint8_t pin) {
    // Detach any prior LEDC PWM routing before reading pull-up/pull-down state.
    ledcDetachPin(pin);
    // Floating unplugged pin reads HIGH with PULLUP and LOW with PULLDOWN.
    // A connected module pulls the line consistently (d_pu == d_pd).
    pinMode(pin, INPUT_PULLUP);
    delayMicroseconds(250);
    int d_pu = digitalRead(pin);

    pinMode(pin, INPUT_PULLDOWN);
    delayMicroseconds(250);
    int d_pd = digitalRead(pin);

    pinMode(pin, OUTPUT);
    digitalWrite(pin, LOW);
    return (d_pu == d_pd);
}

void master_apply_fan_pwm(uint8_t speed_pct) {
    speed_pct = constrain(speed_pct, 0, 100);
    uint8_t pin = active_fan_pin;
    uint8_t pin2 = active_fan_pin_2;
    if (glob_data_mutex && xSemaphoreTake(glob_data_mutex, pdMS_TO_TICKS(50)) == pdTRUE) {
        glob_fan_speed = speed_pct;
        glob_fan_state = (speed_pct > 0);
        pin = active_fan_pin;
        pin2 = active_fan_pin_2;
        xSemaphoreGive(glob_data_mutex);
    } else {
        glob_fan_speed = speed_pct;
        glob_fan_state = (speed_pct > 0);
    }
    if (pin2 > 0 && pin2 != pin) {
        ledcDetachPin(pin2);
        pinMode(pin2, OUTPUT);
        digitalWrite(pin2, LOW);
    }
    if (speed_pct == 0) {
        ledcDetachPin(pin);
        pinMode(pin, OUTPUT);
        digitalWrite(pin, LOW);
    } else if (speed_pct >= 100) {
        ledcDetachPin(pin);
        pinMode(pin, OUTPUT);
        digitalWrite(pin, HIGH);
    } else {
        int duty = map(speed_pct, 0, 100, 0, 255);
        analogWrite(pin, duty);
    }
}

void master_apply_pump(bool turn_on) {
    uint8_t p1 = active_pump_pin;
    uint8_t p2 = active_pump_pin_2;
    if (glob_data_mutex && xSemaphoreTake(glob_data_mutex, pdMS_TO_TICKS(50)) == pdTRUE) {
        glob_pump_state = turn_on;
        p1 = active_pump_pin;
        p2 = active_pump_pin_2;
        xSemaphoreGive(glob_data_mutex);
    } else {
        glob_pump_state = turn_on;
    }
    pinMode(p1, OUTPUT);
    digitalWrite(p1, turn_on ? HIGH : LOW);
    if (p2 > 0) {
        pinMode(p2, OUTPUT);
        digitalWrite(p2, turn_on ? HIGH : LOW);
    }
}

void master_apply_lcd(bool turn_on) {
    if (glob_data_mutex && xSemaphoreTake(glob_data_mutex, pdMS_TO_TICKS(50)) == pdTRUE) {
        glob_lcd_state = turn_on;
        xSemaphoreGive(glob_data_mutex);
    } else {
        glob_lcd_state = turn_on;
    }
    if (lcd_ptr != nullptr) {
        if (turn_on) lcd_ptr->backlight();
        else lcd_ptr->noBacklight();
    }
}

void master_apply_light(bool turn_on) {
    if (glob_data_mutex && xSemaphoreTake(glob_data_mutex, pdMS_TO_TICKS(50)) == pdTRUE) {
        glob_light_state = turn_on;
        xSemaphoreGive(glob_data_mutex);
    } else {
        glob_light_state = turn_on;
    }
    digitalWrite(LED_PIN, turn_on ? HIGH : LOW);
    // Horticulture Full-Spectrum Grow Light (Red 660nm + Blue 450nm -> Pink-Magenta)
    uint32_t color = turn_on ? grow_light.Color(255, 40, 120) : grow_light.Color(0, 0, 0);
    for (uint16_t i = 0; i < GROW_LIGHT_COUNT; i++) {
        grow_light.setPixelColor(i, color);
    }
    grow_light.show();
}

void setup_sensor_lcd() {
    Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);
    Wire.setClock(100000);
    Wire.setTimeOut(1500);

    light_was_detected_boot = probe_digital_module_present(GROW_LIGHT_PIN);
    grow_light.begin();
    grow_light.setBrightness(200);
    master_apply_light(glob_light_state);

    master_rs485.begin(Serial2, RS485_RX_PIN, RS485_TX_PIN);

    // Probe initial LCD if present
    uint8_t lcd_candidates[] = {LCD_I2C_ADDR, LCD_I2C_ALT1, LCD_I2C_ALT2};
    for (uint8_t addr : lcd_candidates) {
        if (probe_i2c_addr(addr)) {
            detected_lcd_addr = addr;
            lcd_ptr = new LiquidCrystal_I2C(detected_lcd_addr, 16, 2);
            lcd_ptr->begin();
            lcd_ptr->backlight();
            lcd_ptr->clear();
            lcd_ptr->setCursor(0, 0);
            lcd_ptr->print("Smart Greenhouse");
            lcd_ptr->setCursor(0, 1);
            lcd_ptr->print("Auto-Detecting..");
            break;
        }
    }

    if (probe_i2c_addr(DHT20_I2C_ADDR)) {
        dht20.begin();
        dht20_initialized = true;
    }
    vTaskDelay(pdMS_TO_TICKS(800));
}

void sensor_lcd_task(void *pvParameters) {
    setup_sensor_lcd();

    float temp_raw_buf[FILTER_WINDOW];
    float humi_raw_buf[FILTER_WINDOW];

    static float ema_temp = -1.0f;
    static float ema_humi = -1.0f;
    static float prev_temp = 25.0f;
    static float prev_humi = 75.0f;

    while (1) {
        // 0. Poll RS485 Modbus / UART sensor on Master (Auto-detects type)
        master_rs485.poll();
        const RS485Data &rs = master_rs485.getData();
        if (glob_data_mutex && xSemaphoreTake(glob_data_mutex, pdMS_TO_TICKS(50)) == pdTRUE) {
            glob_rs485_data = rs;
            xSemaphoreGive(glob_data_mutex);
        } else {
            glob_rs485_data = rs;
        }

        uint16_t caps = 0;
        if (rs.detected) {
            caps |= CAP_RS485;
        }

        // 0b. Poll extended I2C sensors (BH1750 Lux 0x23/0x5C, SCD4x CO2 0x62)
        master_ext_i2c.poll(Wire);
        const ExtI2CData &ext = master_ext_i2c.getData();
        if (ext.has_light) caps |= CAP_LIGHT;
        if (ext.has_co2) caps |= CAP_CO2;

        // 1. Detect & read DHT20 (0x38)
        bool has_dht = probe_i2c_addr(DHT20_I2C_ADDR);
        float cur_temp = 0.0f;
        float cur_humi = 0.0f;
        float cur_vpd = 0.0f;

        if (has_dht) {
            caps |= CAP_DHT20;
            if (!dht20_initialized) {
                dht20.begin();
                dht20_initialized = true;
                vTaskDelay(pdMS_TO_TICKS(50));
            }
            int valid_count = 0;
            for (int i = 0; i < FILTER_WINDOW; i++) {
                dht20.read();
                float t = dht20.getTemperature();
                float h = dht20.getHumidity();
                if (!isnan(t) && !isnan(h) && t > 5.0f && t < 65.0f && h > 5.0f && h <= 100.0f) {
                    temp_raw_buf[valid_count] = t;
                    humi_raw_buf[valid_count] = h;
                    valid_count++;
                }
                vTaskDelay(pdMS_TO_TICKS(100));
            }
            if (valid_count > 0) {
                float med_t = get_median(temp_raw_buf, valid_count);
                float med_h = get_median(humi_raw_buf, valid_count);
                if (ema_temp < 5.0f) {
                    ema_temp = med_t;
                    ema_humi = med_h;
                    prev_temp = med_t;
                    prev_humi = med_h;
                } else {
                    ema_temp = EMA_ALPHA * med_t + (1.0f - EMA_ALPHA) * ema_temp;
                    ema_humi = EMA_ALPHA * med_h + (1.0f - EMA_ALPHA) * ema_humi;
                }
                cur_temp = ema_temp;
                cur_humi = ema_humi;
                cur_vpd = calculate_vpd(cur_temp, cur_humi);
            }
        } else {
            dht20_initialized = false;
            ema_temp = -1.0f;
            ema_humi = -1.0f;
        }

        // 2. Detect & manage LCD 16x2 (0x21, 0x27, 0x3F)
        uint8_t lcd_candidates[] = {LCD_I2C_ADDR, LCD_I2C_ALT1, LCD_I2C_ALT2};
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
                if (lcd_ptr != nullptr) delete lcd_ptr;
                detected_lcd_addr = found_lcd;
                lcd_ptr = new LiquidCrystal_I2C(detected_lcd_addr, 16, 2);
                lcd_ptr->begin();
                if (glob_lcd_state) lcd_ptr->backlight();
                else lcd_ptr->noBacklight();
            }
        } else if (lcd_ptr != nullptr) {
            delete lcd_ptr;
            lcd_ptr = nullptr;
            detected_lcd_addr = 0;
        }

        // 3. Detect & read Soil Moisture Sensor (Analog A0 / GPIO 1)
        float cur_soil = 0.0f;
        if (probe_analog_soil_present()) {
            caps |= CAP_SOIL;
            int raw = analogRead(PIN_SOIL_ANALOG);
            float moisture = map(raw, 100, 3200, 0, 100);
            cur_soil = constrain(moisture, 0.0f, 100.0f);
        }

        // 4. Detect Fan (D3-D4: GPIO 6,7), Pump (D5-D6: GPIO 8,9), Grow Light (D7: GPIO 10)
        //    Each Grove port is strictly isolated with zero cross-pin fallback.
        bool fan_on_now = glob_fan_state;
        bool pump_on_now = glob_pump_state;
        bool lcd_on_now = glob_lcd_state;
        bool light_on_now = glob_light_state;
        int cur_ai_state = glob_ai_state;

        static bool fan_was_detected = false;
        static bool pump_was_detected = false;

        if (fan_on_now) {
            caps |= CAP_FAN;
        } else {
            if (probe_digital_module_present(6)) {
                active_fan_pin = 6;
                active_fan_pin_2 = 7;
                fan_was_detected = true;
            } else if (probe_digital_module_present(7)) {
                active_fan_pin = 7;
                active_fan_pin_2 = 6;
                fan_was_detected = true;
            } else {
                active_fan_pin = PIN_FAN_DEFAULT;
                active_fan_pin_2 = 7;
                fan_was_detected = false;
            }
            if (fan_was_detected) {
                caps |= CAP_FAN;
            }
        }

        active_pump_pin = PIN_PUMP_DEFAULT;
        active_pump_pin_2 = 9;
        if (pump_on_now) {
            caps |= CAP_PUMP;
        } else {
            pump_was_detected = probe_digital_module_present(8) || probe_digital_module_present(9);
            if (pump_was_detected) {
                caps |= CAP_PUMP;
            }
        }

        if (light_was_detected_boot || light_on_now) {
            caps |= CAP_GROW_LIGHT;
        }

        // Resolve air climate: 1) Master DHT20 -> 2) Master RS485 Air -> 3) Online paired Slave fallback
        // (Does NOT set CAP_DHT20/CAP_RS485 on glob_master_caps so Master avoids fake sensor attribution.)
        float out_temp = 0.0f;
        float out_humi = 0.0f;
        bool has_air = false;
        if (has_dht && cur_temp >= 5.0f && cur_humi >= 5.0f) {
            out_temp = cur_temp;
            out_humi = cur_humi;
            has_air = true;
        } else if (rs.detected && rs.type == RS485_AIR_TH && rs.temp >= 5.0f && rs.moist >= 5.0f) {
            out_temp = rs.temp;
            out_humi = rs.moist;
            has_air = true;
        } else {
            has_air = resolve_slave_climate_fallback(out_temp, out_humi);
        }
        float out_vpd = has_air ? ((has_dht && cur_temp >= 5.0f) ? cur_vpd : calculate_vpd(out_temp, out_humi)) : 0.0f;

        // 5. Publish telemetry & capabilities safely under FreeRTOS Mutex
        static bool has_prev_air = false;
        if (glob_data_mutex && xSemaphoreTake(glob_data_mutex, pdMS_TO_TICKS(50)) == pdTRUE) {
            glob_master_caps = caps;
            glob_soil_moisture = cur_soil;
            glob_lux = ext.has_light ? ext.lux : 0.0f;
            glob_co2 = ext.has_co2 ? ext.co2_ppm : 0.0f;
            if (has_air) {
                if (!has_prev_air) {
                    prev_temp = out_temp;
                    prev_humi = out_humi;
                    has_prev_air = true;
                }
                glob_delta_temp = out_temp - prev_temp;
                glob_delta_humi = out_humi - prev_humi;
                glob_temperature = out_temp;
                glob_humidity = out_humi;
                glob_vpd = out_vpd;
                prev_temp = out_temp;
                prev_humi = out_humi;
            } else {
                has_prev_air = false;
                glob_delta_temp = 0.0f;
                glob_delta_humi = 0.0f;
                glob_temperature = 0.0f;
                glob_humidity = 0.0f;
                glob_vpd = 0.0f;
            }
            cur_ai_state = glob_ai_state;
            lcd_on_now = glob_lcd_state;
            xSemaphoreGive(glob_data_mutex);
        }

        // 6. Update LCD 16x2 Display if detected
        if ((caps & CAP_LCD) && lcd_ptr != nullptr) {
            if (lcd_on_now) lcd_ptr->backlight();
            else lcd_ptr->noBacklight();

            char row0[17];
            char row1[17];
            if (has_air) {
                snprintf(row0, sizeof(row0), "T:%.1fC  H:%.1f%%  ", out_temp, out_humi);
                const char *tag = (cur_ai_state == STATE_HEAT_STRESS_DRY) ? "DRY" : ((cur_ai_state == STATE_DISEASE_MOLD_RISK) ? "MLD" : "OPT");
                if (caps & CAP_SOIL) {
                    snprintf(row1, sizeof(row1), "S:%2.0f%% V:%.1f %s ", cur_soil, out_vpd, tag);
                } else {
                    snprintf(row1, sizeof(row1), "VPD:%.2f AI:%s  ", out_vpd, tag);
                }
            } else {
                snprintf(row0, sizeof(row0), "MASTER Cap:0x%04X", caps);
                if (caps & CAP_SOIL) {
                    snprintf(row1, sizeof(row1), "Soil:%3.0f%% F%d P%d ", cur_soil, fan_on_now ? 1 : 0, pump_on_now ? 1 : 0);
                } else {
                    snprintf(row1, sizeof(row1), "Fan:%d%% Pump:%d  ", glob_fan_speed, pump_on_now ? 1 : 0);
                }
            }
            lcd_ptr->setCursor(0, 0);
            lcd_ptr->print(row0);
            lcd_ptr->setCursor(0, 1);
            lcd_ptr->print(row1);
        }

        vTaskDelay(pdMS_TO_TICKS(1500));
    }
}
