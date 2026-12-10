#include "espnow_slave.h"
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <esp_mac.h>
#include <Preferences.h>
#include "espnow_protocol.h"
#include "slave_config.h"
#include "hardware_manager.h"

static Preferences pref;
static uint8_t master_mac[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
static uint8_t broadcast_mac[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
static char active_network_id[16] = DEFAULT_NETWORK_ID;
static char slave_device_id[16] = SLAVE_DEVICE_ID;
static uint8_t master_lmk[16] = {0};
static uint8_t active_wifi_channel = 1;
static bool is_paired = false;
static uint32_t last_master_ping_ms = 0;

typedef struct {
    bool valid;
    uint8_t fan_speed;
    bool pump;
    bool lcd;
    bool light;
    bool send_heartbeat;
} PendingActuatorCmd;

typedef struct {
    bool valid;
    uint8_t count;
    struct_entity_item items[MAX_TLV_ENTITIES];
} PendingEntityCmd;

static portMUX_TYPE cmd_mux = portMUX_INITIALIZER_UNLOCKED;
static PendingActuatorCmd pending_act_cmd = {};
static PendingEntityCmd pending_ent_cmd = {};

static bool has_nonzero_key(const uint8_t *k) {
    for (int i = 0; i < 16; i++) {
        if (k[i] != 0) return true;
    }
    return false;
}

static void register_peer_enc(const uint8_t *mac, const uint8_t *lmk, bool encrypt) {
    if (esp_now_is_peer_exist(mac)) {
        esp_now_del_peer(mac);
    }
    esp_now_peer_info_t peer_info = {};
    memcpy(peer_info.peer_addr, mac, 6);
    peer_info.channel = 0;
    if (encrypt && lmk != nullptr && has_nonzero_key(lmk)) {
        peer_info.encrypt = true;
        memcpy(peer_info.lmk, lmk, 16);
    } else {
        peer_info.encrypt = false;
    }
    esp_now_add_peer(&peer_info);
}

static void on_data_sent(const uint8_t *mac, esp_now_send_status_t status) {
}

static void on_data_recv(const uint8_t *mac, const uint8_t *incoming_data, int len) {
    // 0. Gói lệnh V2 Entity TLV
    const int tlv_hdr_sz = (int)offsetof(struct_greenhouse_tlv_msg, items);
    if (len >= tlv_hdr_sz && len <= (int)sizeof(struct_greenhouse_tlv_msg) && incoming_data[0] == MSG_CMD_ENTITY) {
        struct_greenhouse_tlv_msg tlv = {};
        memcpy(&tlv, incoming_data, len);
        bool is_target = (strcmp(tlv.target_id, "ALL") == 0 || strcmp(tlv.target_id, slave_device_id) == 0);
        bool is_valid_src = (is_paired && memcmp(mac, master_mac, 6) == 0) ||
                            (strncmp(tlv.network_id, active_network_id, 16) == 0);
        if (is_target && is_valid_src && tlv.entity_count <= MAX_TLV_ENTITIES &&
            len >= tlv_hdr_sz + (int)(tlv.entity_count * sizeof(struct_entity_item))) {
            last_master_ping_ms = millis();
            portENTER_CRITICAL(&cmd_mux);
            pending_ent_cmd.valid = true;
            pending_ent_cmd.count = tlv.entity_count;
            for (uint8_t i = 0; i < tlv.entity_count; i++) {
                pending_ent_cmd.items[i] = tlv.items[i];
            }
            portEXIT_CRITICAL(&cmd_mux);
        }
        return;
    }

    if (len != sizeof(struct_greenhouse_msg)) return;

    struct_greenhouse_msg msg;
    memcpy(&msg, incoming_data, sizeof(msg));

    // 1. Nhận phản hồi ghép đôi từ Master (PAIR_ACK kèm Session LMK)
    if (msg.msg_type == MSG_PAIR_ACK) {
        uint8_t primary_ch = 1;
        wifi_second_chan_t second_ch = WIFI_SECOND_CHAN_NONE;
        esp_wifi_get_channel(&primary_ch, &second_ch);
        active_wifi_channel = primary_ch;

        memcpy(master_mac, mac, 6);
        strncpy(active_network_id, msg.network_id, sizeof(active_network_id));
        memcpy(master_lmk, msg.lmk, 16);
        is_paired = true;

        pref.putBool("paired", true);
        pref.putBytes("master_mac", master_mac, 6);
        pref.putString("net_id", active_network_id);
        pref.putUChar("wifi_ch", active_wifi_channel);
        pref.putBytes("lmk", master_lmk, 16);

        bool enc = has_nonzero_key(master_lmk);
        register_peer_enc(master_mac, master_lmk, enc);

        uint8_t fan_spd = msg.fan ? (msg.fan_speed > 0 && msg.fan_speed <= 100 ? msg.fan_speed : 100) : 0;
        portENTER_CRITICAL(&cmd_mux);
        pending_act_cmd.valid = true;
        pending_act_cmd.fan_speed = fan_spd;
        pending_act_cmd.pump = msg.pump;
        pending_act_cmd.lcd = msg.lcd;
        pending_act_cmd.light = msg.light;
        pending_act_cmd.send_heartbeat = false;
        portEXIT_CRITICAL(&cmd_mux);
        last_master_ping_ms = millis();

        Serial.printf("[Slave] GHÉP ĐÔI THÀNH CÔNG VỚI MASTER %02X:%02X:%02X:%02X:%02X:%02X (%s)\n",
                      mac[0], mac[1], mac[2], mac[3], mac[4], mac[5], enc ? "AES-128" : "Plain");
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
        bool is_target = (strcmp(msg.target_id, "ALL") == 0 || strcmp(msg.target_id, slave_device_id) == 0);
        bool is_valid_source = (is_paired && memcmp(mac, master_mac, 6) == 0) ||
                               (strncmp(msg.network_id, active_network_id, 16) == 0);

        if (is_target && is_valid_source) {
            last_master_ping_ms = millis();

            uint8_t fan_spd = msg.fan ? (msg.fan_speed > 0 && msg.fan_speed <= 100 ? msg.fan_speed : 100) : 0;
            portENTER_CRITICAL(&cmd_mux);
            pending_act_cmd.valid = true;
            pending_act_cmd.fan_speed = fan_spd;
            pending_act_cmd.pump = msg.pump;
            pending_act_cmd.lcd = msg.lcd;
            pending_act_cmd.light = msg.light;
            pending_act_cmd.send_heartbeat = true;
            portEXIT_CRITICAL(&cmd_mux);
        }
    }
}

void espnow_slave_init() {
    uint8_t sta_mac[6] = {0};
    esp_read_mac(sta_mac, ESP_MAC_WIFI_STA);
    snprintf(slave_device_id, sizeof(slave_device_id), "Slave-%02X%02X", sta_mac[4], sta_mac[5]);

    pref.begin("slave_cfg", false);
    String saved_id = pref.getString("dev_id", "");
    if (saved_id.length() > 0 && saved_id.length() < sizeof(slave_device_id)) {
        strncpy(slave_device_id, saved_id.c_str(), sizeof(slave_device_id) - 1);
        slave_device_id[sizeof(slave_device_id) - 1] = '\0';
    }
    is_paired = pref.getBool("paired", false);
    if (is_paired) {
        pref.getBytes("master_mac", master_mac, 6);
        String net = pref.getString("net_id", DEFAULT_NETWORK_ID);
        strncpy(active_network_id, net.c_str(), sizeof(active_network_id));
        active_wifi_channel = pref.getUChar("wifi_ch", 1);
        if (active_wifi_channel < 1 || active_wifi_channel > 13) active_wifi_channel = 1;
        memset(master_lmk, 0, 16);
        pref.getBytes("lmk", master_lmk, 16);
    }

    WiFi.mode(WIFI_STA);
    WiFi.disconnect();
    esp_wifi_set_channel(active_wifi_channel, WIFI_SECOND_CHAN_NONE);
    Serial.printf("[Wi-Fi] Slave ID: %s | MAC: %s | CH=%u\n",
                  slave_device_id, WiFi.macAddress().c_str(), active_wifi_channel);

    if (esp_now_init() != ESP_OK) {
        Serial.println("[ESP-NOW] Init Failed!");
        return;
    }

    esp_now_set_pmk((const uint8_t *)ESPNOW_NETWORK_PMK);
    esp_now_register_recv_cb(on_data_recv);
    esp_now_register_send_cb(on_data_sent);
    register_peer_enc(broadcast_mac, nullptr, false);

    if (is_paired) {
        register_peer_enc(master_mac, master_lmk, has_nonzero_key(master_lmk));
    }

    last_master_ping_ms = millis();
}

const char *espnow_slave_get_device_id() {
    return slave_device_id;
}

bool espnow_slave_is_paired() {
    return is_paired;
}

void espnow_slave_reset_pairing() {
    is_paired = false;
    memset(master_lmk, 0, 16);
    pref.putBool("paired", false);
    pref.putBytes("lmk", master_lmk, 16);
    Serial.println("[RESET] Hủy ghép đôi! Quét tìm Master mới...");
}

void espnow_slave_send_pair_request() {
    esp_wifi_set_channel(active_wifi_channel, WIFI_SECOND_CHAN_NONE);

    const SlaveHardwareState &hw = hardware_get_state();
    struct_greenhouse_msg req = {};
    req.msg_type = MSG_PAIR_REQ;
    req.caps_mask = hw.detected_caps;
    strncpy(req.network_id, DEFAULT_NETWORK_ID, sizeof(req.network_id));
    strncpy(req.device_id, slave_device_id, sizeof(req.device_id));
    req.timestamp = millis();

    esp_err_t res = esp_now_send(broadcast_mac, (uint8_t *)&req, sizeof(req));
    Serial.printf("[Slave %s] Đang gửi PAIR_REQ (CH=%u, Caps=0x%02X, res=%d)...\n",
                  slave_device_id, active_wifi_channel, hw.detected_caps, (int)res);

    active_wifi_channel = (active_wifi_channel % 13) + 1;
}

void espnow_slave_send_heartbeat() {
    const SlaveHardwareState &hw = hardware_get_state();
    const RS485Data &rs = hardware_get_rs485();

    struct_greenhouse_msg msg = {};
    msg.msg_type = MSG_HEARTBEAT;
    msg.caps_mask = hw.detected_caps;
    strncpy(msg.network_id, active_network_id, sizeof(msg.network_id));
    strncpy(msg.device_id, slave_device_id, sizeof(msg.device_id));
    msg.temp = hw.temp;
    msg.humi = hw.humi;
    msg.soil = hw.soil;
    msg.lux = hw.lux;
    msg.co2 = hw.co2;
    msg.fan = hw.fan_state;
    msg.fan_speed = hw.fan_speed;
    msg.pump = hw.pump_state;
    msg.lcd = hw.lcd_state;
    msg.light = hw.light_state;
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
        if ((hw.detected_caps & (CAP_LIGHT | CAP_CO2)) != 0) {
            struct_greenhouse_tlv_msg tlv = {};
            tlv.msg_type = MSG_TELEMETRY_V2;
            tlv.version = 2;
            tlv.caps_mask = hw.detected_caps;
            strncpy(tlv.network_id, active_network_id, sizeof(tlv.network_id));
            strncpy(tlv.device_id, slave_device_id, sizeof(tlv.device_id));
            strncpy(tlv.target_id, MASTER_NODE_ID, sizeof(tlv.target_id));
            tlv.timestamp = msg.timestamp;
            uint8_t ec = 0;
            if (hw.detected_caps & CAP_LIGHT) {
                tlv.items[ec++] = {ENT_LUX, 0, 0, 0, hw.lux};
            }
            if (hw.detected_caps & CAP_CO2) {
                tlv.items[ec++] = {ENT_CO2, 0, 0, 0, hw.co2};
            }
            tlv.entity_count = ec;
            size_t tlv_len = offsetof(struct_greenhouse_tlv_msg, items) + ec * sizeof(struct_entity_item);
            esp_now_send(master_mac, (const uint8_t *)&tlv, tlv_len);
        }
        Serial.printf("[Slave %s] Heartbeat | Caps=0x%04X | T=%.1fC H=%.1f%% Soil=%.0f%% | Fan=%d Pump=%d LCD=%d Light=%d\n",
                      slave_device_id, hw.detected_caps, hw.temp, hw.humi, hw.soil,
                      hw.fan_state ? 1 : 0, hw.pump_state ? 1 : 0, hw.lcd_state ? 1 : 0, hw.light_state ? 1 : 0);
    } else {
        esp_now_send(broadcast_mac, (uint8_t *)&msg, sizeof(msg));
    }
}

void espnow_slave_process_pending_cmd() {
    PendingActuatorCmd act = {};
    PendingEntityCmd ent = {};

    portENTER_CRITICAL(&cmd_mux);
    if (pending_act_cmd.valid) {
        act = pending_act_cmd;
        pending_act_cmd.valid = false;
    }
    if (pending_ent_cmd.valid) {
        ent = pending_ent_cmd;
        pending_ent_cmd.valid = false;
    }
    portEXIT_CRITICAL(&cmd_mux);

    if (act.valid) {
        hardware_apply_actuators(act.fan_speed, act.pump, act.lcd, act.light);
        if (act.send_heartbeat) {
            espnow_slave_send_heartbeat();
            hardware_mark_lcd_dirty();
            Serial.printf("[Slave] NHẬN LỆNH (%s): Fan=%d%% | Pump=%d | LCD=%d | Light=%d\n",
                          slave_device_id, act.fan_speed, act.pump ? 1 : 0, act.lcd ? 1 : 0, act.light ? 1 : 0);
        }
    }

    if (ent.valid) {
        for (uint8_t i = 0; i < ent.count; i++) {
            hardware_apply_entity(ent.items[i].entity_type, ent.items[i].channel, ent.items[i].value);
        }
        espnow_slave_send_heartbeat();
        hardware_mark_lcd_dirty();
    }
}

uint32_t espnow_slave_last_master_ping_ms() {
    return last_master_ping_ms;
}
