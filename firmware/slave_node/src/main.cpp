#include <Arduino.h>
#include "slave_config.h"
#include "hardware_manager.h"
#include "espnow_slave.h"

static uint32_t last_heartbeat_send_ms = 0;
static uint32_t last_pair_req_ms = 0;
static uint32_t button_press_start_ms = 0;
static bool button_held = false;

void setup() {
    Serial.begin(115200);
    delay(800);

    Serial.println("\n==================================================");
    Serial.println("   SMART GREENHOUSE - SLAVE AUTO-DETECT NODE      ");
    Serial.printf("   Device ID: %s | Role: %s\n", SLAVE_DEVICE_ID, SLAVE_ROLE);
    Serial.println("==================================================");

    hardware_init();
    espnow_slave_init();
    Serial.printf("   Unique Node ID: %s | Role: %s\n", espnow_slave_get_device_id(), SLAVE_ROLE);
}

void loop() {
    espnow_slave_process_pending_cmd();
    uint32_t now = millis();

    // 1. Nút BOOT: nhấn giữ 3s để hủy ghép đôi và tìm Master mới
    if (digitalRead(PIN_BUTTON_PAIR) == LOW) {
        if (button_press_start_ms == 0) {
            button_press_start_ms = now;
        } else if (now - button_press_start_ms >= PAIR_RESET_HOLD_MS && !button_held) {
            button_held = true;
            espnow_slave_reset_pairing();
            hardware_blink_reset_led();
        }
    } else {
        button_press_start_ms = 0;
        button_held = false;
    }

    // 2. Chưa ghép đôi -> nháy nhanh LED & gửi PAIR_REQ mỗi 1.5s
    if (!espnow_slave_is_paired()) {
        hardware_set_status_led(((now / 150) % 2) != 0);
        if (now - last_pair_req_ms >= PAIR_REQ_INTERVAL_MS) {
            last_pair_req_ms = now;
            hardware_scan_and_read();
            hardware_update_lcd();
            espnow_slave_send_pair_request();
        }
    } else {
        const SlaveHardwareState &hw = hardware_get_state();
        bool led_on = (hw.fan_state || hw.pump_state) ? true : (((now / 1000) % 2) != 0);
        hardware_set_status_led(led_on);

        // 3. Quét thiết bị, đọc cảm biến, cập nhật LCD & gửi Heartbeat mỗi 3s
        if (now - last_heartbeat_send_ms >= HEARTBEAT_INTERVAL_MS) {
            last_heartbeat_send_ms = now;
            hardware_scan_and_read();
            hardware_update_lcd();
            espnow_slave_send_heartbeat();
        }

        // 4. Failsafe Watchdog 45s
        if (now - espnow_slave_last_master_ping_ms() > FAILSAFE_TIMEOUT_MS) {
            hardware_failsafe_shutdown();
        }
    }

    hardware_flush_lcd_if_dirty();
    delay(5);
}
