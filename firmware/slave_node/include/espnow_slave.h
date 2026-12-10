#ifndef __ESPNOW_SLAVE_H__
#define __ESPNOW_SLAVE_H__

#include <Arduino.h>

void espnow_slave_init();
const char *espnow_slave_get_device_id();
bool espnow_slave_is_paired();
void espnow_slave_reset_pairing();
void espnow_slave_send_pair_request();
void espnow_slave_send_heartbeat();
void espnow_slave_process_pending_cmd();
uint32_t espnow_slave_last_master_ping_ms();

#endif // __ESPNOW_SLAVE_H__
