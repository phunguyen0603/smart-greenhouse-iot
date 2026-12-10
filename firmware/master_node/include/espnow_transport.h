#ifndef __ESPNOW_TRANSPORT_H__
#define __ESPNOW_TRANSPORT_H__

#include <Arduino.h>
#include "espnow_protocol.h"

#define MAX_SLAVES            8
#define MAX_PENDING_SLAVES    4

typedef struct {
    uint8_t mac[6];
    char device_id[16];
    char role[16];             // "Actuator", "Sensor", "Hybrid"
    uint16_t caps_mask;        // Auto-detected capabilities (CAP_*)
    float temp;                // Slave DHT20 Temperature (°C)
    float humi;                // Slave DHT20 Humidity (%)
    float sensor_val;          // Slave Soil Moisture (%)
    uint8_t rs485_type;        // RS485SensorType enum
    float rs485_temp;          // RS485 Temperature (°C)
    float rs485_moist;         // RS485 Moisture (%)
    float rs485_ec;            // RS485 EC (uS/cm)
    float rs485_ph;            // RS485 pH
    uint16_t rs485_n;          // RS485 N
    uint16_t rs485_p;          // RS485 P
    uint16_t rs485_k;          // RS485 K
    float lux;                 // BH1750 Light Intensity (Lux)
    float co2;                 // SCD40/41 CO2 (ppm)
    bool fan_status;           // Trạng thái quạt riêng của node này
    uint8_t fan_speed;         // Tốc độ PWM quạt (0-100%)
    bool pump_status;          // Trạng thái máy bơm riêng của node này
    bool lcd_status;           // Trạng thái đèn nền LCD của node này
    bool light_status;         // Trạng thái đèn Grow Light RGB của node này
    uint8_t lmk[16];           // Session LMK cho mã hóa ESP-NOW
    uint32_t paired_at_ms;     // Thời điểm vừa kết nạp (cho grace period handshake)
    uint32_t last_seen_ms;
    bool is_paired;
} SlaveNodeInfo;

typedef struct {
    uint8_t mac[6];
    char device_id[16];
    uint32_t request_time_ms;
} PendingSlaveReq;

extern SlaveNodeInfo glob_slaves[MAX_SLAVES];
extern int glob_slave_count;
extern PendingSlaveReq glob_pending_slaves[MAX_PENDING_SLAVES];
extern int glob_pending_count;

extern bool glob_pairing_mode;
extern uint32_t glob_pairing_end_ms;

void setup_espnow();
void espnow_task(void *pvParameters);
void espnow_send_command(bool fan, bool pump); // Deliberate Mesh Broadcast (when MESH_CMD requested)
bool espnow_send_mesh_command(const char *target, int state_or_val);
bool espnow_control_slave(const char *mac_str, const char *target, int state_or_toggle); // Điều khiển riêng từng Slave
bool espnow_send_entity_cmd(const char *mac_str, uint8_t entity_type, uint8_t channel, float value);
bool espnow_rename_slave(const char *mac_str, const char *new_id);
void espnow_start_pairing(uint32_t duration_sec = 60);
void espnow_stop_pairing();

bool espnow_accept_slave(const char *mac_str);
bool espnow_reject_slave(const char *mac_str);
bool espnow_remove_slave(const char *mac_str);
void load_slaves_from_nvs();
void save_slaves_to_nvs();

#endif // __ESPNOW_TRANSPORT_H__
