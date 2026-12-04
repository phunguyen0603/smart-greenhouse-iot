#include "ExtI2CSensors.h"

ExtI2CSensors::ExtI2CSensors()
    : _bh1750_addr(0), _bh1750_init(false), _scd4x_init(false) {
    memset(&_data, 0, sizeof(_data));
}

bool ExtI2CSensors::probeAddr(TwoWire &wire, uint8_t addr) {
    wire.beginTransmission(addr);
    return (wire.endTransmission() == 0);
}

uint8_t ExtI2CSensors::sensirionCrc8(const uint8_t *data, size_t len) {
    uint8_t crc = 0xFF;
    for (size_t i = 0; i < len; i++) {
        crc ^= data[i];
        for (uint8_t bit = 8; bit > 0; --bit) {
            if (crc & 0x80) crc = (uint8_t)((crc << 1) ^ 0x31);
            else crc = (uint8_t)(crc << 1);
        }
    }
    return crc;
}

void ExtI2CSensors::pollBH1750(TwoWire &wire) {
    uint8_t found = 0;
    if (probeAddr(wire, BH1750_ADDR_LOW)) found = BH1750_ADDR_LOW;
    else if (probeAddr(wire, BH1750_ADDR_HIGH)) found = BH1750_ADDR_HIGH;

    if (found == 0) {
        _data.has_light = false;
        _data.lux = 0.0f;
        _bh1750_addr = 0;
        _bh1750_init = false;
        return;
    }

    if (!_bh1750_init || _bh1750_addr != found) {
        _bh1750_addr = found;
        wire.beginTransmission(_bh1750_addr);
        wire.write(0x01); // Power ON
        wire.endTransmission();
        delay(5);
        wire.beginTransmission(_bh1750_addr);
        wire.write(0x10); // Continuous H-Resolution Mode (1 lx res)
        wire.endTransmission();
        delay(125);
        _bh1750_init = true;
    }

    uint8_t cnt = wire.requestFrom((int)_bh1750_addr, 2);
    if (cnt == 2) {
        uint16_t raw = ((uint16_t)wire.read() << 8) | wire.read();
        _data.lux = (float)raw / 1.2f;
        _data.has_light = true;
    }
}

void ExtI2CSensors::pollSCD4x(TwoWire &wire) {
    if (!probeAddr(wire, SCD4X_ADDR)) {
        _data.has_co2 = false;
        _data.co2_ppm = 0.0f;
        _scd4x_init = false;
        return;
    }

    if (!_scd4x_init) {
        // start_periodic_measurement (0x21B1)
        wire.beginTransmission(SCD4X_ADDR);
        wire.write(0x21);
        wire.write(0xB1);
        wire.endTransmission();
        _scd4x_init = true;
        _data.has_co2 = true;
        return;
    }

    // get_data_ready_status (0xE4B8)
    wire.beginTransmission(SCD4X_ADDR);
    wire.write(0xE4);
    wire.write(0xB8);
    if (wire.endTransmission() != 0) return;

    delay(2);
    if (wire.requestFrom((int)SCD4X_ADDR, 3) != 3) return;
    uint8_t dr[3];
    for (int i = 0; i < 3; i++) dr[i] = wire.read();
    if (sensirionCrc8(dr, 2) != dr[2]) return;
    uint16_t ready_word = ((uint16_t)dr[0] << 8) | dr[1];
    if ((ready_word & 0x07FF) == 0) {
        _data.has_co2 = true;
        return; // Keep previous CO2 sample until next 5s measurement is ready
    }

    // read_measurement (0xEC05)
    wire.beginTransmission(SCD4X_ADDR);
    wire.write(0xEC);
    wire.write(0x05);
    if (wire.endTransmission() != 0) return;

    delay(2);
    if (wire.requestFrom((int)SCD4X_ADDR, 9) != 9) return;
    uint8_t buf[9];
    for (int i = 0; i < 9; i++) buf[i] = wire.read();
    if (sensirionCrc8(buf, 2) != buf[2]) return;

    uint16_t co2 = ((uint16_t)buf[0] << 8) | buf[1];
    if (co2 > 0 && co2 < 40000) {
        _data.co2_ppm = (float)co2;
        _data.has_co2 = true;
    }
}

void ExtI2CSensors::poll(TwoWire &wire) {
    pollBH1750(wire);
    pollSCD4x(wire);
}
