#ifndef __RS485_SENSOR_H__
#define __RS485_SENSOR_H__

#include <Arduino.h>

#ifndef RS485_AIR_TH_SLAVE_ID
#define RS485_AIR_TH_SLAVE_ID 0x04
#endif

enum RS485SensorType : uint8_t {
    RS485_NONE           = 0,
    RS485_SOIL_7IN1      = 1, // Đất 7-in-1: Ẩm, Nhiệt, EC, pH, N, P, K
    RS485_SOIL_4IN1      = 2, // Đất 4-in-1: Ẩm, Nhiệt, EC, pH
    RS485_SOIL_2IN1      = 3, // Đất 2-in-1: Ẩm, Nhiệt
    RS485_AIR_TH         = 4, // Không khí XY-MD02 / SHT20 RS485: Nhiệt độ, Độ ẩm
    RS485_GENERIC_MODBUS = 5, // Cảm biến Modbus RTU khác (1-2 thanh ghi)
    RS485_UART_TEXT      = 6  // Dữ liệu text/JSON qua UART
};

typedef struct {
    bool detected;
    RS485SensorType type;
    uint32_t baudrate;
    uint8_t slave_id;
    float temp;     // Nhiệt độ (°C)
    float moist;    // Độ ẩm đất hoặc độ ẩm không khí (%)
    float ec;       // Độ dẫn điện EC (uS/cm)
    float ph;       // Độ pH (0 - 14)
    uint16_t n;     // Nitơ (mg/kg)
    uint16_t p;     // Photpho (mg/kg)
    uint16_t k;     // Kali (mg/kg)
    uint32_t last_ok_ms;
} RS485Data;

class RS485Sensor {
public:
    RS485Sensor();

    // Khởi tạo cổng UART nối với mạch chuyển RS485-UART
    void begin(HardwareSerial &serial, int rxPin, int txPin);

    // Gọi định kỳ (mỗi 2-3 giây) để tự dò loại cảm biến và đọc dữ liệu
    bool poll();

    const RS485Data &getData() const { return _data; }
    static const char *getTypeName(RS485SensorType t);

private:
    HardwareSerial *_serial;
    int _rxPin;
    int _txPin;
    RS485Data _data;

    // Cấu hình đã khóa sau khi tự nhận diện thành công
    int _activeRxPin;
    int _activeTxPin;
    uint8_t _lockedFunc;
    uint16_t _lockedStartReg;
    uint16_t _lockedRegCount;
    uint8_t _failCount;
    uint8_t _scanStep;

    static uint16_t calcCRC16(const uint8_t *buf, size_t len);
    void setBaud(uint32_t baud, int rxPin, int txPin);
    bool modbusRead(uint8_t slaveId, uint8_t funcCode, uint16_t startReg, uint16_t count, uint16_t *outRegs, uint16_t timeoutMs = 240);
    bool tryAutoDetect();
    bool readLocked();
    bool tryParseAsciiLine(const String &line);
};

#endif // __RS485_SENSOR_H__
