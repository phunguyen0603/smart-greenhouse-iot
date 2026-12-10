#include <Arduino.h>
#include "global.h"
#include "sensor_lcd_task.h"
#include "tinyml_task.h"
#include "webserver_task.h"
#include "espnow_transport.h"
#include "ota_service.h"

static TaskHandle_t g_uplink_task_handle = nullptr;

void master_trigger_immediate_uplink() {
    static uint32_t last_trigger_ms = 0;
    uint32_t now = millis();
    if (g_uplink_task_handle != nullptr && (now - last_trigger_ms >= 80)) {
        last_trigger_ms = now;
        xTaskNotifyGive(g_uplink_task_handle);
    }
}

static String build_rs485_uplink_json(bool detected, uint8_t type_id, float temp, float moist, float ec, float ph, uint16_t n, uint16_t p, uint16_t k) {
    if (!detected || type_id == 0) {
        return "";
    }
    String s = ",\"rs485\":{\"detected\":true,\"type\":" + String((int)type_id)
        + ",\"name\":\"" + String(RS485Sensor::getTypeName((RS485SensorType)type_id)) + "\""
        + ",\"temp\":" + String(temp, 1)
        + ",\"moist\":" + String(moist, 1);
    if (type_id == RS485_SOIL_7IN1 || type_id == RS485_SOIL_4IN1 || ec > 0.0f || ph > 0.1f) {
        s += ",\"ec\":" + String(ec, 0) + ",\"ph\":" + String(ph, 1);
    }
    if (type_id == RS485_SOIL_7IN1 || n > 0 || p > 0 || k > 0) {
        s += ",\"n\":" + String(n) + ",\"p\":" + String(p) + ",\"k\":" + String(k);
    }
    s += "}";
    return s;
}

void serial_uplink_task(void *pvParameters) {
    while (1) {
        float t = glob_temperature, h = glob_humidity, dt = glob_delta_temp, dh = glob_delta_humi, vpd = glob_vpd, soil = glob_soil_moisture;
        float lux = glob_lux, co2 = glob_co2;
        int ai_st = glob_ai_state;
        float ai_cf = glob_ai_confidence;
        uint32_t inf_us = glob_inference_time_us;
        uint16_t m_caps = glob_master_caps;
        uint8_t fan_spd = glob_fan_speed;
        bool fan = glob_fan_state, pump = glob_pump_state, lcd_on = glob_lcd_state, light = glob_light_state;
        RS485Data rs = glob_rs485_data;

        if (glob_data_mutex && xSemaphoreTake(glob_data_mutex, pdMS_TO_TICKS(50)) == pdTRUE) {
            t = glob_temperature; h = glob_humidity; dt = glob_delta_temp; dh = glob_delta_humi; vpd = glob_vpd; soil = glob_soil_moisture;
            lux = glob_lux; co2 = glob_co2;
            ai_st = glob_ai_state; ai_cf = glob_ai_confidence; inf_us = glob_inference_time_us;
            m_caps = glob_master_caps; fan_spd = glob_fan_speed;
            fan = glob_fan_state; pump = glob_pump_state; lcd_on = glob_lcd_state; light = glob_light_state;
            rs = glob_rs485_data;
            xSemaphoreGive(glob_data_mutex);
        }

        // Output clean JSON on USB CDC Serial for PC Gateway (T08) including per-slave ESP-NOW info
        String slaves_json = "[";
        uint32_t now_ms = millis();
        for (int i = 0; i < glob_slave_count; i++) {
            if (i > 0) slaves_json += ",";
            char mac_str[18];
            snprintf(mac_str, sizeof(mac_str), "%02X:%02X:%02X:%02X:%02X:%02X",
                     glob_slaves[i].mac[0], glob_slaves[i].mac[1], glob_slaves[i].mac[2],
                     glob_slaves[i].mac[3], glob_slaves[i].mac[4], glob_slaves[i].mac[5]);
            bool online = (glob_slaves[i].last_seen_ms > 0 && (now_ms - glob_slaves[i].last_seen_ms) <= 30000);
            bool slave_rs485_ok = ((glob_slaves[i].caps_mask & CAP_RS485) != 0) && (glob_slaves[i].rs485_type > 0);
            String slave_rs485_json = build_rs485_uplink_json(
                slave_rs485_ok,
                glob_slaves[i].rs485_type,
                glob_slaves[i].rs485_temp,
                glob_slaves[i].rs485_moist,
                glob_slaves[i].rs485_ec,
                glob_slaves[i].rs485_ph,
                glob_slaves[i].rs485_n,
                glob_slaves[i].rs485_p,
                glob_slaves[i].rs485_k);
            String slave_ext_json = "";
            if ((glob_slaves[i].caps_mask & CAP_LIGHT) != 0) {
                slave_ext_json += ",\"lux\":" + String(glob_slaves[i].lux, 1);
            }
            if ((glob_slaves[i].caps_mask & CAP_CO2) != 0) {
                slave_ext_json += ",\"co2\":" + String(glob_slaves[i].co2, 0);
            }
            slaves_json += "{\"id\":\"" + String(glob_slaves[i].device_id) + "\","
                           "\"mac\":\"" + String(mac_str) + "\","
                           "\"online\":" + String(online ? "true" : "false") + ","
                           "\"caps\":" + String(glob_slaves[i].caps_mask) + ","
                           "\"temp\":" + String(glob_slaves[i].temp, 1) + ","
                           "\"humi\":" + String(glob_slaves[i].humi, 1) + ","
                           "\"soil\":" + String(glob_slaves[i].sensor_val, 1) + ","
                           "\"fan\":" + String(glob_slaves[i].fan_status ? "true" : "false") + ","
                           "\"fan_speed\":" + String(glob_slaves[i].fan_speed) + ","
                           "\"pump\":" + String(glob_slaves[i].pump_status ? "true" : "false") + ","
                           "\"lcd\":" + String(glob_slaves[i].lcd_status ? "true" : "false") + ","
                           "\"light\":" + String(glob_slaves[i].light_status ? "true" : "false") + slave_ext_json + slave_rs485_json + "}";
        }
        slaves_json += "]";

        String rs485_json = build_rs485_uplink_json(
            rs.detected,
            (uint8_t)rs.type,
            rs.temp,
            rs.moist,
            rs.ec,
            rs.ph,
            rs.n,
            rs.p,
            rs.k);
        String master_ext_json = "";
        if ((m_caps & CAP_LIGHT) != 0) {
            master_ext_json += ",\"lux\":" + String(lux, 1);
        }
        if ((m_caps & CAP_CO2) != 0) {
            master_ext_json += ",\"co2\":" + String(co2, 0);
        }

        static char json_buf[2048];
        int n = snprintf(
            json_buf,
            sizeof(json_buf),
            "{\"temp\":%.2f,\"humidity\":%.2f,\"delta_temp\":%.2f,\"delta_humi\":%.2f,\"vpd\":%.3f,\"soil\":%.1f,\"master_caps\":%u,\"ai_state\":%d,\"ai_state_str\":\"%s\",\"ai_conf\":%.2f,\"infer_us\":%lu,\"fan\":%s,\"fan_speed\":%u,\"pump\":%s,\"lcd\":%s,\"light\":%s,\"slaves\":%d,\"slaves_info\":%s%s%s}\n",
            t, h, dt, dh, vpd, soil, m_caps,
            ai_st, getStateString((ClimateHealthState)ai_st),
            ai_cf, inf_us,
            fan ? "true" : "false",
            fan_spd,
            pump ? "true" : "false",
            lcd_on ? "true" : "false",
            light ? "true" : "false",
            glob_slave_count,
            slaves_json.c_str(),
            master_ext_json.c_str(),
            rs485_json.c_str());
        if (n > 0) {
            size_t len = (n < (int)sizeof(json_buf)) ? (size_t)n : (sizeof(json_buf) - 1);
            Serial.write((const uint8_t *)json_buf, len);
        }
        ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(2000));
    }
}

void setup() {
#if defined(ARDUINO_USB_CDC_ON_BOOT) && ARDUINO_USB_CDC_ON_BOOT
    Serial.setTxBufferSize(2048);
    Serial.setRxBufferSize(1024);
#endif
    Serial.begin(115200);
    Serial.setTimeout(50);
    delay(1000);
    Serial.println("\n==================================================");
    Serial.println("   SMART GREENHOUSE MONITORING SYSTEM (HK261)    ");
    Serial.println("   Platform: ESP32-S3 YoloUNO | CoreIOT Cloud    ");
    Serial.printf("   Firmware Version: %s\n", FIRMWARE_VERSION);
    Serial.println("==================================================");

    pinMode(LED_PIN, OUTPUT);
    digitalWrite(LED_PIN, glob_light_state ? HIGH : LOW);

    glob_data_mutex = xSemaphoreCreateMutex();

    // Create FreeRTOS Multitasking Tasks (Stack sizes in bytes for ESP32 FreeRTOS)
    xTaskCreatePinnedToCore(sensor_lcd_task,     "SensorLCD", 4096, NULL, 2, NULL, 1);
    xTaskCreatePinnedToCore(tinyml_task,         "TinyML",    8192, NULL, 1, NULL, 1);
    xTaskCreatePinnedToCore(webserver_task,      "WebServer", 4096, NULL, 1, NULL, 0);
    xTaskCreatePinnedToCore(espnow_task,         "ESP-NOW",   4096, NULL, 1, NULL, 0);
    xTaskCreatePinnedToCore(ota_task,            "OTA",       4096, NULL, 1, NULL, 0);
    xTaskCreatePinnedToCore(serial_uplink_task,  "SerialUp",  4096, NULL, 1, &g_uplink_task_handle, 0);
}

void loop() {
    // Check for Serial commands from Gateway PC
    if (Serial.available()) {
        String cmd = Serial.readStringUntil('\n');
        cmd.trim();
        if (cmd == "FAN_ON") {
            master_apply_fan_pwm(100);
            master_trigger_immediate_uplink();
            Serial.println("[CMD] Master Fan switched ON (100%)");
        } else if (cmd == "FAN_OFF") {
            master_apply_fan_pwm(0);
            master_trigger_immediate_uplink();
            Serial.println("[CMD] Master Fan switched OFF (0%)");
        } else if (cmd.startsWith("FAN_PWM|")) {
            int spd = constrain(cmd.substring(8).toInt(), 0, 100);
            master_apply_fan_pwm((uint8_t)spd);
            master_trigger_immediate_uplink();
            Serial.printf("[CMD] Master Fan PWM set to %d%%\n", spd);
        } else if (cmd == "PUMP_ON") {
            master_apply_pump(true);
            master_trigger_immediate_uplink();
            Serial.println("[CMD] Master Pump switched ON");
        } else if (cmd == "PUMP_OFF") {
            master_apply_pump(false);
            master_trigger_immediate_uplink();
            Serial.println("[CMD] Master Pump switched OFF");
        } else if (cmd == "LCD_ON") {
            master_apply_lcd(true);
            master_trigger_immediate_uplink();
            Serial.println("[CMD] Master LCD switched ON");
        } else if (cmd == "LCD_OFF") {
            master_apply_lcd(false);
            master_trigger_immediate_uplink();
            Serial.println("[CMD] Master LCD switched OFF");
        } else if (cmd == "LED_ON") {
            master_apply_light(true);
            master_trigger_immediate_uplink();
            Serial.println("[CMD] Grow Light (D7 4-LED RGB) switched ON");
        } else if (cmd == "LED_OFF") {
            master_apply_light(false);
            master_trigger_immediate_uplink();
            Serial.println("[CMD] Grow Light (D7 4-LED RGB) switched OFF");
        } else if (cmd.startsWith("MESH_CMD|")) {
            // Format: MESH_CMD|<fan|pump|all_off>|<val>
            int p1 = cmd.indexOf('|');
            int p2 = cmd.indexOf('|', p1 + 1);
            if (p1 > 0 && p2 > p1) {
                String target = cmd.substring(p1 + 1, p2);
                int state_val = cmd.substring(p2 + 1).toInt();
                espnow_send_mesh_command(target.c_str(), state_val);
                Serial.printf("[CMD] Mesh Command %s -> %d\n", target.c_str(), state_val);
            }
        } else if (cmd.startsWith("ENT_CMD|")) {
            // Format: ENT_CMD|<MAC>|<entity_type>|<channel>|<value>
            int p1 = cmd.indexOf('|');
            int p2 = cmd.indexOf('|', p1 + 1);
            int p3 = cmd.indexOf('|', p2 + 1);
            int p4 = cmd.indexOf('|', p3 + 1);
            if (p1 > 0 && p2 > p1 && p3 > p2 && p4 > p3) {
                String mac = cmd.substring(p1 + 1, p2);
                uint8_t etype = (uint8_t)cmd.substring(p2 + 1, p3).toInt();
                uint8_t ch = (uint8_t)cmd.substring(p3 + 1, p4).toInt();
                float val = cmd.substring(p4 + 1).toFloat();
                espnow_send_entity_cmd(mac.c_str(), etype, ch, val);
            }
        } else if (cmd.startsWith("SLAVE_CMD|")) {
            // Format: SLAVE_CMD|<MAC>|<fan|pump|lcd>|<0|1>
            int p1 = cmd.indexOf('|');
            int p2 = cmd.indexOf('|', p1 + 1);
            int p3 = cmd.indexOf('|', p2 + 1);
            if (p1 > 0 && p2 > p1 && p3 > p2) {
                String mac = cmd.substring(p1 + 1, p2);
                String target = cmd.substring(p2 + 1, p3);
                int state_val = cmd.substring(p3 + 1).toInt();
                espnow_control_slave(mac.c_str(), target.c_str(), state_val);
            }
        }
    }
    vTaskDelay(pdMS_TO_TICKS(10));
}
