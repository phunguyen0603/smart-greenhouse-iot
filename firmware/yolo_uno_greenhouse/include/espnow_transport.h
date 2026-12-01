#ifndef __ESPNOW_TRANSPORT_H__
#define __ESPNOW_TRANSPORT_H__

#include <Arduino.h>

#define DEFAULT_NETWORK_ID    "GH_ZONE_A"
#define MASTER_NODE_ID        "Master-YoloUNO"
#define MAX_SLAVES            8
#define MAX_PENDING_SLAVES    4

// Hardware capability bitmask reported by Slave Node
#define CAP_DHT20             (1 << 0)  // 0x01: DHT20 Temp & Humidity (I2C 0x38)
#define CAP_LCD               (1 << 1)  // 0x02: LCD 16x2 (I2C 0x21/0x27/0x3F)
#define CAP_FAN               (1 << 2)  // 0x04: Mini Fan (Digital 0/1)
#define CAP_PUMP              (1 << 3)  // 0x08: Water Pump (Digital 0/1)
#define CAP_SOIL              (1 << 4)  // 0x10: Soil Moisture Sensor (Analog)
#define CAP_RS485             (1 << 5)  // 0x20: RS485 Modbus / UART Sensor (Auto-detected)

enum MessageType : uint8_t {
    MSG_TELEMETRY    = 1,   // Periodic broadcast from Master
    MSG_CMD_ACTUATOR = 2,   // Targeted command to turn on/off actuators on a specific node
    MSG_PAIR_REQ     = 3,   // Slave asks to pair with Master
    MSG_PAIR_ACK     = 4,   // Master approves pairing and sends credentials
    MSG_SLAVE_STATUS = 5,   // Slave reports telemetry / status back to Master
    MSG_HEARTBEAT    = 6    // Slave periodic Heartbeat ping (Keep-alive & sensor telemetry)
};

typedef struct struct_greenhouse_msg {
    uint8_t msg_type;          // MessageType enum
    uint8_t caps_mask;         // Bitmask of auto-detected hardware on Slave
    char network_id[16];       // "GH_ZONE_A"
    char device_id[16];        // Sender ID: "Master-YoloUNO", "Slave-Relay-01", etc.
    char target_id[16];        // Target ID: "ALL" or specific slave MAC/ID
    float temp;                // Master Temp or Slave DHT20 Temp (°C)
    float humi;                // Master Humi or Slave DHT20 Humi (%)
    float vpd;                 // Master VPD (kPa)
    float soil;                // Slave Soil Moisture (%)
    int ai_state;              // AI classification
    bool fan;                  // Fan state (0/1)
    uint8_t fan_speed;         // Fan PWM speed (0-100%)
    bool pump;                 // Pump state (0/1)
    bool lcd;                  // LCD backlight state (0/1)
    uint8_t rs485_type;        // RS485SensorType enum (0 = none)
    float rs485_temp;          // RS485 Temperature (°C)
    float rs485_moist;         // RS485 Soil Moisture / Air Humi (%)
    float rs485_ec;            // RS485 EC (uS/cm)
    float rs485_ph;            // RS485 pH (0-14)
    uint16_t rs485_n;          // RS485 Nitrogen (mg/kg)
    uint16_t rs485_p;          // RS485 Phosphorus (mg/kg)
    uint16_t rs485_k;          // RS485 Potassium (mg/kg)
    uint32_t timestamp;        // Millis
} struct_greenhouse_msg;

typedef struct {
    uint8_t mac[6];
    char device_id[16];
    char role[16];             // "Actuator", "Sensor", "Hybrid"
    uint8_t caps_mask;         // Auto-detected capabilities (CAP_*)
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
    bool fan_status;           // Trạng thái quạt riêng của node này
    uint8_t fan_speed;         // Tốc độ PWM quạt (0-100%)
    bool pump_status;          // Trạng thái máy bơm riêng của node này
    bool lcd_status;           // Trạng thái đèn nền LCD của node này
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
void espnow_send_command(bool fan, bool pump); // Master local / broadcast
bool espnow_control_slave(const char *mac_str, const char *target, int state_or_toggle); // Điều khiển riêng từng Slave
void espnow_start_pairing(uint32_t duration_sec = 60);
void espnow_stop_pairing();

bool espnow_accept_slave(const char *mac_str);
bool espnow_reject_slave(const char *mac_str);
bool espnow_remove_slave(const char *mac_str);
void load_slaves_from_nvs();
void save_slaves_to_nvs();

#endif // __ESPNOW_TRANSPORT_H__
