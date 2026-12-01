#include <Arduino.h>
#include <WiFi.h>
#include <Wire.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <Preferences.h>
#include "DHT20.h"
#include "LiquidCrystal_I2C.h"
#include "RS485Sensor.h"
#include "slave_config.h"
#include "espnow_protocol.h"

// Biến trạng thái ghép đôi & mạng
static Preferences pref;
static uint8_t master_mac[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
static uint8_t broadcast_mac[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
static char active_network_id[16] = DEFAULT_NETWORK_ID;
static uint8_t active_wifi_channel = 1;
static bool is_paired = false;

// Trạng thái chấp hành & chân GPIO đang được gắn thiết bị (tự dò theo cổng Grove YoloUNO)
static bool current_fan_state = false;
static uint8_t current_fan_speed = 0; // 0 - 100% (PWM)
static bool current_pump_state = false;
static bool current_lcd_state = true;
static uint8_t active_fan_pin = PIN_RELAY_FAN;
static uint8_t active_pump_pin = PIN_RELAY_PUMP;
static uint8_t active_pump_pin_2 = 0; // Chân thứ 2 trên cổng Grove (cho module 2 cổng USB_OUTPUT1/USB_OUTPUT2)

// Trạng thái cảm biến & khả năng phần cứng tự phát hiện
static uint8_t detected_caps = 0;
static float slave_temp = 0.0f;
static float slave_humi = 0.0f;
static float slave_soil = 0.0f;

// Đối tượng I2C (khởi tạo động khi phát hiện thiết bị)
static DHT20 dht20(&Wire);
static bool dht20_initialized = false;
static LiquidCrystal_I2C *lcd_ptr = nullptr;
static uint8_t detected_lcd_addr = 0;
static RS485Sensor slave_rs485;

// Chu kỳ Heartbeat & quét phần cứng (mỗi 3 giây)
#define HEARTBEAT_INTERVAL_MS   3000

static uint32_t last_master_ping_ms = 0;
static uint32_t last_heartbeat_send_ms = 0;
static uint32_t last_pair_req_ms = 0;
static uint32_t button_press_start_ms = 0;
static bool button_held = false;

// Điều khiển đầu ra 0/1 (hỗ trợ Active HIGH cho module OhStem/Grove và Active LOW cho Relay)
void set_relay(uint8_t pin, bool turn_on) {
#if RELAY_ACTIVE_LOW
    digitalWrite(pin, turn_on ? LOW : HIGH);
#else
    digitalWrite(pin, turn_on ? HIGH : LOW);
#endif
}

// Điều khiển Quạt bằng PWM (0 - 100%) trên chân SIG
void set_fan_pwm(uint8_t speed_pct) {
    speed_pct = constrain(speed_pct, 0, 100);
    current_fan_speed = speed_pct;
    current_fan_state = (speed_pct > 0);
    int duty = map(speed_pct, 0, 100, 0, 255);
#if RELAY_ACTIVE_LOW
    duty = 255 - duty;
#endif
    analogWrite(active_fan_pin, duty);
}

// Kiểm tra thiết bị I2C có phản hồi ACK tại địa chỉ addr không
bool probe_i2c_addr(uint8_t addr) {
    Wire.beginTransmission(addr);
    return (Wire.endTransmission() == 0);
}

// Kiểm tra module cảm biến độ ẩm đất (Analog) có đang cắm vào chân ADC không
// Dùng kỹ thuật Pull-Up vs Pull-Down ngắn: chân thả nổi sẽ dao động > 2000 ADC
bool probe_analog_soil_present() {
    pinMode(PIN_SOIL_ANALOG, INPUT_PULLUP);
    delayMicroseconds(150);
    int v_pu = analogRead(PIN_SOIL_ANALOG);

    pinMode(PIN_SOIL_ANALOG, INPUT_PULLDOWN);
    delayMicroseconds(150);
    int v_pd = analogRead(PIN_SOIL_ANALOG);

    pinMode(PIN_SOIL_ANALOG, INPUT);
    return ((v_pu - v_pd) < 2000);
}

// Kiểm tra một chân GPIO cụ thể có đang cắm module (có sụt áp khi kéo lên nhẹ)
bool probe_single_pin_present(uint8_t pin) {
#if !RELAY_ACTIVE_LOW
    pinMode(pin, INPUT_PULLUP);
    delayMicroseconds(150);
  #if defined(CONFIG_IDF_TARGET_ESP32S3)
    int adc_val = analogRead(pin);
    bool present = (adc_val < 3850); // Chân hở hoàn toàn ~4095; có module cắm sẽ sụt áp
  #else
    bool present = (digitalRead(pin) == LOW);
  #endif
    pinMode(pin, OUTPUT);
    set_relay(pin, false);
    return present;
#else
    return true;
#endif
}

// Tự dò chân cắm Quạt / Bơm trên các cổng Grove của YoloUNO (D3-D4: GPIO 6,7,8; D5-D6: GPIO 8,9,10)
bool detect_actuator_pin(const uint8_t *candidates, size_t count, uint8_t &active_pin, bool is_on, uint8_t exclude_pin) {
    if (is_on) {
        return true;
    }
#if !RELAY_ACTIVE_LOW
    if (active_pin != exclude_pin && probe_single_pin_present(active_pin)) {
        return true;
    }
    for (size_t i = 0; i < count; i++) {
        uint8_t p = candidates[i];
        if (p == exclude_pin) continue;
        if (probe_single_pin_present(p)) {
            active_pin = p;
            return true;
        }
    }
    return false;
#else
    return true;
#endif
}

// Tự động quét phần cứng đang cắm trên Slave (Plug & Play)
void detect_hardware_and_read_sensors() {
    uint8_t caps = 0;

    // 1. Quét DHT20 (0x38)
    if (probe_i2c_addr(DHT20_I2C_ADDR)) {
        caps |= CAP_DHT20;
        if (!dht20_initialized) {
            dht20.begin();
            dht20_initialized = true;
            delay(50);
        }
        dht20.read();
        float t = dht20.getTemperature();
        float h = dht20.getHumidity();
        if (!isnan(t) && !isnan(h) && t > 5.0f && t < 65.0f && h > 5.0f && h <= 100.0f) {
            slave_temp = t;
            slave_humi = h;
        }
    } else {
        dht20_initialized = false;
        slave_temp = 0.0f;
        slave_humi = 0.0f;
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
            if (current_lcd_state) lcd_ptr->backlight();
            else lcd_ptr->noBacklight();
        }
    } else {
        if (lcd_ptr != nullptr) {
            delete lcd_ptr;
            lcd_ptr = nullptr;
            detected_lcd_addr = 0;
        }
    }

    // 3. Quét Cảm biến độ ẩm đất (Analog)
    // Cảm biến 2 càng OhStem: khô = điện áp thấp (~0-100), ẩm/ướt = điện áp cao (~2500-3500)
    if (probe_analog_soil_present()) {
        caps |= CAP_SOIL;
        int raw = analogRead(PIN_SOIL_ANALOG);
        float moisture = map(raw, 100, 3200, 0, 100);
        slave_soil = constrain(moisture, 0.0f, 100.0f);
    } else {
        slave_soil = 0.0f;
    }

    // 4. Quét Quạt & Máy bơm (tự dò cổng Grove D3-D4 và D5-D6 trên YoloUNO)
#if defined(CONFIG_IDF_TARGET_ESP32S3)
    const uint8_t fan_candidates[] = {6, 7, 4, 8};    // Cổng D3-D4 (GPIO 6/7/8) & GPIO 4
    const uint8_t pump_candidates[] = {8, 9, 5, 10};  // Cổng D5-D6 (GPIO 8/9/10) & GPIO 5
#else
    const uint8_t fan_candidates[] = {PIN_RELAY_FAN};
    const uint8_t pump_candidates[] = {PIN_RELAY_PUMP};
#endif
    if (detect_actuator_pin(fan_candidates, sizeof(fan_candidates), active_fan_pin, current_fan_state, 255)) {
        caps |= CAP_FAN;
    }
    if (detect_actuator_pin(pump_candidates, sizeof(pump_candidates), active_pump_pin, current_pump_state, active_fan_pin)) {
        caps |= CAP_PUMP;
        // Hỗ trợ module 2 cổng USB (USB_OUTPUT1 & USB_OUTPUT2) dùng chung 1 dây Grove 4-pin
        uint8_t pair_pin = active_pump_pin + 1;
        if (pair_pin != active_fan_pin && pair_pin <= 10) {
            active_pump_pin_2 = pair_pin;
            pinMode(active_pump_pin_2, OUTPUT);
            set_relay(active_pump_pin_2, current_pump_state);
        } else {
            active_pump_pin_2 = 0;
        }
    }

    // 5. Quét Cảm biến RS485 qua UART (tự nhận diện Soil 7-in-1 / 4-in-1 / 2-in-1 / Air TH / UART Text)
    slave_rs485.poll();
    if (slave_rs485.getData().detected) {
        caps |= CAP_RS485;
    }

    detected_caps = caps;
}

void update_slave_lcd() {
    if (!(detected_caps & CAP_LCD) || lcd_ptr == nullptr) return;

    if (current_lcd_state) {
        lcd_ptr->backlight();
    } else {
        lcd_ptr->noBacklight();
    }

    char row0[17];
    char row1[17];
    if (detected_caps & CAP_DHT20) {
        snprintf(row0, sizeof(row0), "T:%.1fC H:%.1f%%   ", slave_temp, slave_humi);
    } else {
        snprintf(row0, sizeof(row0), "SLAVE:%-10s", SLAVE_DEVICE_ID);
    }

    if (detected_caps & CAP_SOIL) {
        snprintf(row1, sizeof(row1), "Soil:%3.0f%% F%d P%d ",
                 slave_soil, current_fan_state ? 1 : 0, current_pump_state ? 1 : 0);
    } else {
        snprintf(row1, sizeof(row1), "Fan:%d Pump:%d    ",
                 current_fan_state ? 1 : 0, current_pump_state ? 1 : 0);
    }

    lcd_ptr->setCursor(0, 0);
    lcd_ptr->print(row0);
    lcd_ptr->setCursor(0, 1);
    lcd_ptr->print(row1);
}

// Đăng ký Peer vào ESP-NOW
void register_peer(const uint8_t *mac) {
    if (!esp_now_is_peer_exist(mac)) {
        esp_now_peer_info_t peer_info = {};
        memcpy(peer_info.peer_addr, mac, 6);
        peer_info.channel = 0;
        peer_info.encrypt = false;
        esp_now_add_peer(&peer_info);
    }
}

void on_data_sent(const uint8_t *mac, esp_now_send_status_t status) {
}

// Gửi bản tin Heartbeat định kỳ kèm capabilities & số liệu cảm biến về Master Node
void send_heartbeat_to_master() {
    struct_greenhouse_msg msg = {};
    msg.msg_type = MSG_HEARTBEAT;
    msg.caps_mask = detected_caps;
    strncpy(msg.network_id, active_network_id, sizeof(msg.network_id));
    strncpy(msg.device_id, SLAVE_DEVICE_ID, sizeof(msg.device_id));
    msg.temp = slave_temp;
    msg.humi = slave_humi;
    msg.soil = slave_soil;
    msg.fan = current_fan_state;
    msg.fan_speed = current_fan_speed;
    msg.pump = current_pump_state;
    msg.lcd = current_lcd_state;
    const RS485Data &rs = slave_rs485.getData();
    msg.rs485_type  = rs.detected ? (uint8_t)rs.type : 0;
    msg.rs485_temp  = rs.temp;
    msg.rs485_moist = rs.moist;
    msg.rs485_ec    = rs.ec;
    msg.rs485_ph    = rs.ph;
    msg.rs485_n     = rs.n;
    msg.rs485_p     = rs.p;
    msg.rs485_k     = rs.k;
    msg.timestamp = millis();

    if (is_paired) {
        esp_now_send(master_mac, (uint8_t *)&msg, sizeof(msg));
        Serial.printf("[Slave] Heartbeat | Caps=0x%02X | T=%.1fC H=%.1f%% Soil=%.0f%% | Fan=%d Pump=%d LCD=%d\n",
                      detected_caps, slave_temp, slave_humi, slave_soil,
                      current_fan_state ? 1 : 0, current_pump_state ? 1 : 0, current_lcd_state ? 1 : 0);
    } else {
        esp_now_send(broadcast_mac, (uint8_t *)&msg, sizeof(msg));
    }
}

// Bắn yêu cầu xin ghép đôi (Broadcast PAIR_REQ kèm caps_mask, tự dò kênh 1..13)
void send_pair_request() {
    esp_wifi_set_channel(active_wifi_channel, WIFI_SECOND_CHAN_NONE);

    struct_greenhouse_msg req = {};
    req.msg_type = MSG_PAIR_REQ;
    req.caps_mask = detected_caps;
    strncpy(req.network_id, DEFAULT_NETWORK_ID, sizeof(req.network_id));
    strncpy(req.device_id, SLAVE_DEVICE_ID, sizeof(req.device_id));
    req.timestamp = millis();

    esp_err_t res = esp_now_send(broadcast_mac, (uint8_t *)&req, sizeof(req));
    Serial.printf("[Slave] Đang gửi PAIR_REQ (CH=%u, Caps=0x%02X, res=%d)...\n",
                  active_wifi_channel, detected_caps, (int)res);

    // Chuyển kênh tiếp theo (1..13) cho lần gửi kế tiếp nếu chưa ghép đôi
    active_wifi_channel = (active_wifi_channel % 13) + 1;
}

// Callback khi có gói tin ESP-NOW gửi đến
void on_data_recv(const uint8_t *mac, const uint8_t *incoming_data, int len) {
    if (len != sizeof(struct_greenhouse_msg)) return;

    struct_greenhouse_msg msg;
    memcpy(&msg, incoming_data, sizeof(msg));

    // 1. Nhận phản hồi ghép đôi từ Master (PAIR_ACK)
    if (msg.msg_type == MSG_PAIR_ACK) {
        uint8_t primary_ch = 1;
        wifi_second_chan_t second_ch = WIFI_SECOND_CHAN_NONE;
        esp_wifi_get_channel(&primary_ch, &second_ch);
        active_wifi_channel = primary_ch;

        memcpy(master_mac, mac, 6);
        strncpy(active_network_id, msg.network_id, sizeof(active_network_id));
        is_paired = true;

        pref.putBool("paired", true);
        pref.putBytes("master_mac", master_mac, 6);
        pref.putString("net_id", active_network_id);
        pref.putUChar("wifi_ch", active_wifi_channel);

        register_peer(master_mac);

        current_fan_speed = msg.fan ? (msg.fan_speed > 0 && msg.fan_speed <= 100 ? msg.fan_speed : 100) : 0;
        current_fan_state = (current_fan_speed > 0);
        current_pump_state = msg.pump;
        current_lcd_state = msg.lcd;
        set_fan_pwm(current_fan_speed);
        set_relay(active_pump_pin, current_pump_state);
        if (active_pump_pin_2 > 0) set_relay(active_pump_pin_2, current_pump_state);
        last_master_ping_ms = millis();

        Serial.printf("[Slave] GHÉP ĐÔI THÀNH CÔNG VỚI MASTER %02X:%02X:%02X:%02X:%02X:%02X\n",
                      mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
        return;
    }

    // 2. Telemetry broadcast từ Master -> keep-alive
    if (msg.msg_type == MSG_TELEMETRY) {
        if (strncmp(msg.network_id, active_network_id, 16) == 0) {
            last_master_ping_ms = millis();
        }
        return;
    }

    // 3. Lệnh điều khiển (nhắm riêng Slave này hoặc "ALL")
    if (msg.msg_type == MSG_CMD_ACTUATOR) {
        bool is_target = (strcmp(msg.target_id, "ALL") == 0 || strcmp(msg.target_id, SLAVE_DEVICE_ID) == 0);
        bool is_valid_source = (is_paired && memcmp(mac, master_mac, 6) == 0) || (strncmp(msg.network_id, active_network_id, 16) == 0);

        if (is_target && is_valid_source) {
            last_master_ping_ms = millis();

            current_fan_speed = msg.fan ? (msg.fan_speed > 0 && msg.fan_speed <= 100 ? msg.fan_speed : 100) : 0;
            current_fan_state = (current_fan_speed > 0);
            current_pump_state = msg.pump;
            current_lcd_state = msg.lcd;

            set_fan_pwm(current_fan_speed);
            set_relay(active_pump_pin, current_pump_state);
            if (active_pump_pin_2 > 0) set_relay(active_pump_pin_2, current_pump_state);
            update_slave_lcd();

            Serial.printf("[Slave] NHẬN LỆNH: Fan=%d%% | Pump=%d | LCD=%d\n",
                          current_fan_speed, current_pump_state ? 1 : 0, current_lcd_state ? 1 : 0);

            send_heartbeat_to_master();
        }
    }
}

void setup() {
    Serial.begin(115200);
    delay(800);

    Serial.println("\n==================================================");
    Serial.println("   SMART GREENHOUSE - SLAVE AUTO-DETECT NODE      ");
    Serial.printf("   Device ID: %s | Role: %s\n", SLAVE_DEVICE_ID, SLAVE_ROLE);
    Serial.println("==================================================");

    pinMode(PIN_RELAY_FAN, OUTPUT);
    pinMode(PIN_RELAY_PUMP, OUTPUT);
    pinMode(PIN_STATUS_LED, OUTPUT);
    pinMode(PIN_BUTTON_PAIR, INPUT_PULLUP);

    set_relay(PIN_RELAY_FAN, false);
    set_relay(PIN_RELAY_PUMP, false);
    digitalWrite(PIN_STATUS_LED, LOW);

    Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
    Wire.setClock(100000);
    Wire.setTimeOut(1000);

    // Khởi tạo cổng UART nối với mạch chuyển RS485-UART
    slave_rs485.begin(Serial2, PIN_RS485_RX, PIN_RS485_TX);

    // Quét phần cứng lần đầu ngay khi khởi động
    detect_hardware_and_read_sensors();
    update_slave_lcd();
    Serial.printf("[Auto-Detect] Initial Caps=0x%02X (DHT20=%d LCD=%d Fan=%d Pump=%d Soil=%d)\n",
                  detected_caps,
                  (detected_caps & CAP_DHT20) ? 1 : 0,
                  (detected_caps & CAP_LCD) ? 1 : 0,
                  (detected_caps & CAP_FAN) ? 1 : 0,
                  (detected_caps & CAP_PUMP) ? 1 : 0,
                  (detected_caps & CAP_SOIL) ? 1 : 0);

    pref.begin("slave_cfg", false);
    is_paired = pref.getBool("paired", false);
    if (is_paired) {
        pref.getBytes("master_mac", master_mac, 6);
        String net = pref.getString("net_id", DEFAULT_NETWORK_ID);
        strncpy(active_network_id, net.c_str(), sizeof(active_network_id));
        active_wifi_channel = pref.getUChar("wifi_ch", 1);
        if (active_wifi_channel < 1 || active_wifi_channel > 13) active_wifi_channel = 1;
    }

    WiFi.mode(WIFI_STA);
    WiFi.disconnect();
    esp_wifi_set_channel(active_wifi_channel, WIFI_SECOND_CHAN_NONE);
    Serial.printf("[Wi-Fi] Slave MAC: %s | CH=%u\n", WiFi.macAddress().c_str(), active_wifi_channel);

    if (esp_now_init() != ESP_OK) {
        Serial.println("[ESP-NOW] Init Failed!");
        return;
    }

    esp_now_register_recv_cb(on_data_recv);
    esp_now_register_send_cb(on_data_sent);
    register_peer(broadcast_mac);

    if (is_paired) {
        register_peer(master_mac);
    }

    last_master_ping_ms = millis();
}

void loop() {
    uint32_t now = millis();

    // 1. Nút BOOT: nhấn giữ 3s để hủy ghép đôi và tìm Master mới
    if (digitalRead(PIN_BUTTON_PAIR) == LOW) {
        if (button_press_start_ms == 0) {
            button_press_start_ms = now;
        } else if (now - button_press_start_ms >= 3000 && !button_held) {
            button_held = true;
            Serial.println("[RESET] Hủy ghép đôi! Quét tìm Master mới...");
            is_paired = false;
            pref.putBool("paired", false);
            for (int i = 0; i < 5; i++) {
                digitalWrite(PIN_STATUS_LED, HIGH); delay(80);
                digitalWrite(PIN_STATUS_LED, LOW); delay(80);
            }
        }
    } else {
        button_press_start_ms = 0;
        button_held = false;
    }

    // 2. Chưa ghép đôi -> gửi PAIR_REQ mỗi 1.5s
    if (!is_paired) {
        digitalWrite(PIN_STATUS_LED, (now / 150) % 2);
        if (now - last_pair_req_ms >= 1500) {
            last_pair_req_ms = now;
            detect_hardware_and_read_sensors();
            update_slave_lcd();
            send_pair_request();
        }
    } else {
        digitalWrite(PIN_STATUS_LED, (current_fan_state || current_pump_state) ? HIGH : ((now / 1000) % 2));

        // 3. Quét thiết bị, đọc cảm biến, cập nhật LCD & gửi Heartbeat mỗi 3s
        if (now - last_heartbeat_send_ms >= HEARTBEAT_INTERVAL_MS) {
            last_heartbeat_send_ms = now;
            detect_hardware_and_read_sensors();
            update_slave_lcd();
            send_heartbeat_to_master();
        }

        // 4. Failsafe Watchdog 45s
        if (now - last_master_ping_ms > FAILSAFE_TIMEOUT_MS) {
            if (current_fan_state || current_pump_state) {
                current_fan_state = false;
                current_fan_speed = 0;
                current_pump_state = false;
                set_fan_pwm(0);
                set_relay(active_pump_pin, false);
                if (active_pump_pin_2 > 0) set_relay(active_pump_pin_2, false);
                update_slave_lcd();
                Serial.println("[FAILSAFE] Mất kết nối Master > 45s -> Ngắt Quạt & Bơm!");
            }
        }
    }

    delay(20);
}
