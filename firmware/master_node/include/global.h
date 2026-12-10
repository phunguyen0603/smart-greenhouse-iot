#ifndef __GLOBAL_H__
#define __GLOBAL_H__

#include <Arduino.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "espnow_protocol.h"
#include "greenhouse_profile.h"
#include "RS485Sensor.h"
#include "ExtI2CSensors.h"

// Pin definitions on YoloUNO (ESP32-S3)
#define LED_PIN         48
#define NEO_PIN         45
#define LED_COUNT       1
#define I2C_SDA_PIN     11
#define I2C_SCL_PIN     12
#define LCD_I2C_ADDR    33  // 0x21 as in LAB 3 Support Files
#define RS485_TX_PIN    18  // D9 trên YoloUNO (ESP32-S3)
#define RS485_RX_PIN    21  // D10 trên YoloUNO (ESP32-S3)
#define LCD_I2C_ALT1    0x27
#define LCD_I2C_ALT2    0x3F
#define DHT20_I2C_ADDR  0x38
#define PIN_SOIL_ANALOG 1   // A0 / GPIO 1 on YoloUNO
#define PIN_FAN_DEFAULT 6   // D3-D4 Grove port first pin on YoloUNO
#define PIN_PUMP_DEFAULT 8  // D5-D6 Grove port first pin on YoloUNO
#define GROW_LIGHT_PIN  10  // D7 on D7-D8 Grove port (SIG yellow wire)
#define GROW_LIGHT_COUNT 4  // 4-LED RGB NeoPixel Grow Light module

// Shared variables across FreeRTOS tasks (inherited from LAB 3 Support Files)
extern float glob_temperature;
extern float glob_humidity;
extern float glob_delta_temp;
extern float glob_delta_humi;
extern float glob_vpd;
extern float glob_soil_moisture;
extern float glob_lux;
extern float glob_co2;
extern uint16_t glob_master_caps;

// TinyML inference results
extern int glob_ai_state;      // 0: OPTIMAL, 1: HEAT_STRESS_DRY, 2: DISEASE_MOLD_RISK
extern float glob_ai_confidence;
extern uint32_t glob_inference_time_us;

// Actuator states
extern bool glob_fan_state;
extern uint8_t glob_fan_speed; // 0 - 100% PWM
extern bool glob_pump_state;
extern bool glob_lcd_state;
extern bool glob_light_state;

// Active Crop Profile
extern CropType glob_active_crop;

// FreeRTOS Mutex protecting cross-core telemetry & TinyML shared state
extern SemaphoreHandle_t glob_data_mutex;

// RS485 Sensor data on Master Node
extern RS485Data glob_rs485_data;

// Function helpers
float calculate_vpd(float temp, float humi);
void master_apply_fan_pwm(uint8_t speed_pct);
void master_apply_pump(bool turn_on);
void master_apply_lcd(bool turn_on);
void master_apply_light(bool turn_on);
void master_trigger_immediate_uplink();

#endif // __GLOBAL_H__
