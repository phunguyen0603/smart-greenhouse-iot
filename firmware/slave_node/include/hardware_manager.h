#ifndef __SLAVE_HARDWARE_MANAGER_H__
#define __SLAVE_HARDWARE_MANAGER_H__

#include <Arduino.h>
#include "RS485Sensor.h"

typedef struct {
    uint16_t detected_caps;
    float temp;
    float humi;
    float soil;
    float lux;
    float co2;
    bool fan_state;
    uint8_t fan_speed;
    bool pump_state;
    bool lcd_state;
    bool light_state;
} SlaveHardwareState;

void hardware_init();
void hardware_scan_and_read();
void hardware_update_lcd();
void hardware_mark_lcd_dirty();
void hardware_flush_lcd_if_dirty();
void hardware_apply_actuators(uint8_t fan_speed_pct, bool pump_on, bool lcd_on, bool light_on);
void hardware_apply_entity(uint8_t entity_type, uint8_t channel, float value);
void hardware_failsafe_shutdown();
void hardware_set_status_led(bool on);
void hardware_blink_reset_led();

const SlaveHardwareState &hardware_get_state();
const RS485Data &hardware_get_rs485();

#endif // __SLAVE_HARDWARE_MANAGER_H__
