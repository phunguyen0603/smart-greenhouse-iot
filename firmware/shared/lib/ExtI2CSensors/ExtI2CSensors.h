#ifndef __EXT_I2C_SENSORS_H__
#define __EXT_I2C_SENSORS_H__

#include <Arduino.h>
#include <Wire.h>

#define BH1750_ADDR_LOW   0x23
#define BH1750_ADDR_HIGH  0x5C
#define SCD4X_ADDR        0x62

typedef struct {
    bool has_light;
    float lux;
    bool has_co2;
    float co2_ppm;
} ExtI2CData;

class ExtI2CSensors {
public:
    ExtI2CSensors();
    void poll(TwoWire &wire = Wire);
    const ExtI2CData &getData() const { return _data; }

private:
    ExtI2CData _data;
    uint8_t _bh1750_addr;
    bool _bh1750_init;
    bool _scd4x_init;

    static bool probeAddr(TwoWire &wire, uint8_t addr);
    static uint8_t sensirionCrc8(const uint8_t *data, size_t len);
    void pollBH1750(TwoWire &wire);
    void pollSCD4x(TwoWire &wire);
};

#endif // __EXT_I2C_SENSORS_H__
