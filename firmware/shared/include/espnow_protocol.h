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
#define ESPNOW_NETWORK_PMK    "GH_PMK_HK261_SEC" // 16-byte PMK for ESP-NOW encryption

// Hardware capability bitmask (auto-detected on Master & Slave)
#define CAP_DHT20             (1 << 0)  // 0x01: DHT20 Temp & Humidity (I2C 0x38)
#define CAP_LCD               (1 << 1)  // 0x02: LCD 16x2 (I2C 0x21 / 0x27 / 0x3F)
#define CAP_FAN               (1 << 2)  // 0x04: Mini Fan (Digital / PWM)
#define CAP_PUMP              (1 << 3)  // 0x08: Water Pump (Digital 0/1)
#define CAP_SOIL              (1 << 4)  // 0x10: Soil Moisture Sensor (Analog)
#define CAP_RS485             (1 << 5)  // 0x20: RS485 Modbus / UART Sensor
#define CAP_LIGHT             (1 << 6)  // 0x40: BH1750 Light Lux Sensor (I2C 0x23 / 0x5C)
#define CAP_CO2               (1 << 7)  // 0x80: SCD40/SCD41 CO2 Sensor (I2C 0x62)
#define CAP_GROW_LIGHT        (1 << 8)  // 0x0100: 4-LED RGB NeoPixel Grow Light (D7 / GPIO 10)

enum MessageType : uint8_t {
    MSG_TELEMETRY    = 1,   // Periodic broadcast from Master
    MSG_CMD_ACTUATOR = 2,   // Targeted command to turn on/off actuators
    MSG_PAIR_REQ     = 3,   // Slave asks to pair with Master
    MSG_PAIR_ACK     = 4,   // Master approves pairing and sends credentials + LMK
    MSG_SLAVE_STATUS = 5,   // Slave reports telemetry / status back to Master
    MSG_HEARTBEAT    = 6,   // Slave periodic Heartbeat ping (Keep-alive & telemetry)
    MSG_TELEMETRY_V2 = 7,   // Extensible TLV multi-channel telemetry packet
    MSG_CMD_ENTITY   = 8    // Targeted multi-channel entity command (e.g. Pump/Valve ch)
};

enum EntityType : uint8_t {
    ENT_TEMP         = 1,
    ENT_HUMI         = 2,
    ENT_SOIL         = 3,
    ENT_LUX          = 4,
    ENT_CO2          = 5,
    ENT_RS485_TEMP   = 6,
    ENT_RS485_MOIST  = 7,
    ENT_RS485_EC     = 8,
    ENT_RS485_PH     = 9,
    ENT_RS485_N      = 10,
    ENT_RS485_P      = 11,
    ENT_RS485_K      = 12,
    ENT_FAN          = 20,
    ENT_PUMP         = 21,
    ENT_LCD          = 22,
    ENT_VALVE        = 23,
    ENT_LIGHT        = 24
};

typedef struct __attribute__((packed)) {
    uint8_t entity_type;       // EntityType enum
    uint8_t channel;           // Channel index (0, 1, ...)
    uint8_t flags;             // Reserved / writable bit (0=sensor, 1=actuator)
    uint8_t reserved;
    float value;               // Measured or target value
} struct_entity_item;

#define MAX_TLV_ENTITIES 22

typedef struct __attribute__((packed)) {
    uint8_t msg_type;          // MSG_TELEMETRY_V2 or MSG_CMD_ENTITY
    uint8_t version;           // Protocol version = 2
    uint16_t caps_mask;        // Bitmask of detected hardware (CAP_*)
    uint8_t entity_count;      // Number of valid items in entities[]
    char network_id[16];
    char device_id[16];
    char target_id[16];
    uint32_t timestamp;
    struct_entity_item items[MAX_TLV_ENTITIES];
} struct_greenhouse_tlv_msg;

typedef struct struct_greenhouse_msg {
    uint8_t msg_type;          // MessageType enum
    uint16_t caps_mask;        // Bitmask of auto-detected hardware (CAP_*)
    char network_id[16];       // Network identifier (default: "GH_ZONE_A")
    char device_id[16];        // Sender ID (e.g. "Master-YoloUNO", "Slave-84F0")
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
    bool light;                // Grow Light RGB LED state (0/1)
    uint8_t rs485_type;        // RS485SensorType enum (0 = none)
    float rs485_temp;          // RS485 Temperature (°C)
    float rs485_moist;         // RS485 Soil Moisture / Air Humi (%)
    float rs485_ec;            // RS485 EC (uS/cm)
    float rs485_ph;            // RS485 pH (0-14)
    uint16_t rs485_n;          // RS485 Nitrogen (mg/kg)
    uint16_t rs485_p;          // RS485 Phosphorus (mg/kg)
    uint16_t rs485_k;          // RS485 Potassium (mg/kg)
    float lux;                 // BH1750 Light Intensity (Lux)
    float co2;                 // SCD40/41 CO2 Concentration (ppm)
    uint8_t lmk[16];           // Session LMK handed off during MSG_PAIR_ACK
    uint32_t timestamp;        // Sender millis()
} struct_greenhouse_msg;

static_assert(sizeof(struct_greenhouse_msg) <= 250, "ESP-NOW V1 payload exceeds 250-byte limit");
static_assert(sizeof(struct_greenhouse_tlv_msg) <= 250, "ESP-NOW V2 TLV payload exceeds 250-byte limit");

#endif // __SHARED_ESPNOW_PROTOCOL_H__
