#ifndef __SHARED_ESPNOW_PROTOCOL_H__
#define __SHARED_ESPNOW_PROTOCOL_H__

#include <Arduino.h>
#include <stdint.h>

// =============================================================================
// SHARED ESP-NOW BINARY CONTRACT (MASTER <-> SLAVE)
// -----------------------------------------------------------------------------
// IMPORTANT FOR PARALLEL DEVELOPMENT:
// Both firmware/master_node and firmware/slave_node compile against this file.
// Any modification to MessageType, CAP_* flags, or struct_greenhouse_msg MUST
// be coordinated via Pull Request so Master and Slave stay binary-compatible.
// =============================================================================

#define DEFAULT_NETWORK_ID    "GH_ZONE_A"
#define MASTER_NODE_ID        "Master-YoloUNO"

// Hardware capability bitmask (auto-detected on Master & Slave)
#define CAP_DHT20             (1 << 0)  // 0x01: DHT20 Temp & Humidity (I2C 0x38)
#define CAP_LCD               (1 << 1)  // 0x02: LCD 16x2 (I2C 0x21 / 0x27 / 0x3F)
#define CAP_FAN               (1 << 2)  // 0x04: Mini Fan (Digital / PWM)
#define CAP_PUMP              (1 << 3)  // 0x08: Water Pump (Digital 0/1)
#define CAP_SOIL              (1 << 4)  // 0x10: Soil Moisture Sensor (Analog)
#define CAP_RS485             (1 << 5)  // 0x20: RS485 Modbus / UART Sensor

enum MessageType : uint8_t {
    MSG_TELEMETRY    = 1,   // Periodic broadcast from Master
    MSG_CMD_ACTUATOR = 2,   // Targeted command to turn on/off actuators
    MSG_PAIR_REQ     = 3,   // Slave asks to pair with Master
    MSG_PAIR_ACK     = 4,   // Master approves pairing and sends credentials
    MSG_SLAVE_STATUS = 5,   // Slave reports telemetry / status back to Master
    MSG_HEARTBEAT    = 6    // Slave periodic Heartbeat ping (Keep-alive & telemetry)
};

typedef struct struct_greenhouse_msg {
    uint8_t msg_type;          // MessageType enum
    uint8_t caps_mask;         // Bitmask of auto-detected hardware (CAP_*)
    char network_id[16];       // Network identifier (default: "GH_ZONE_A")
    char device_id[16];        // Sender ID (e.g. "Master-YoloUNO", "Slave-Relay-01")
    char target_id[16];        // Target ID ("ALL" or specific node ID)
    float temp;                // Master Temp or Slave DHT20 Temp (°C)
    float humi;                // Master Humi or Slave DHT20 Humi (%)
    float vpd;                 // Master VPD (kPa)
    float soil;                // Soil Moisture (%)
    int ai_state;              // AI climate classification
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
    uint32_t timestamp;        // Sender millis()
} struct_greenhouse_msg;

static_assert(sizeof(struct_greenhouse_msg) <= 250, "ESP-NOW payload exceeds 250-byte limit");

#endif // __SHARED_ESPNOW_PROTOCOL_H__
