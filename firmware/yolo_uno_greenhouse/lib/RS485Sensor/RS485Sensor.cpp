#include "RS485Sensor.h"

RS485Sensor::RS485Sensor()
    : _serial(nullptr), _rxPin(-1), _txPin(-1),
      _lockedFunc(0x03), _lockedStartReg(0x0000), _lockedRegCount(0),
      _failCount(0), _scanStep(0) {
    memset(&_data, 0, sizeof(_data));
}

const char *RS485Sensor::getTypeName(RS485SensorType t) {
    switch (t) {
        case RS485_SOIL_7IN1:      return "Soil 7-in-1 (NPK+EC+pH)";
        case RS485_SOIL_4IN1:      return "Soil 4-in-1 (T/H/EC/pH)";
        case RS485_SOIL_2IN1:      return "Soil 2-in-1 (Temp/Moist)";
        case RS485_AIR_TH:         return "Air Temp/Humi (XY-MD02)";
        case RS485_GENERIC_MODBUS: return "Modbus RTU Generic";
        case RS485_UART_TEXT:      return "UART Text/JSON";
        default:                   return "None";
    }
}

void RS485Sensor::begin(HardwareSerial &serial, int rxPin, int txPin) {
    _serial = &serial;
    _rxPin = rxPin;
    _txPin = txPin;
    setBaud(9600);
    Serial.printf("[RS485] Khoi tao UART RX=%d, TX=%d (Baud auto: 9600/4800)\n", _rxPin, _txPin);
}

void RS485Sensor::setBaud(uint32_t baud) {
    if (!_serial) return;
    _serial->end();
    _serial->begin(baud, SERIAL_8N1, _rxPin, _txPin);
    while (_serial->available()) _serial->read();
}

uint16_t RS485Sensor::calcCRC16(const uint8_t *buf, size_t len) {
    uint16_t crc = 0xFFFF;
    for (size_t pos = 0; pos < len; pos++) {
        crc ^= (uint16_t)buf[pos];
        for (int i = 8; i != 0; i--) {
            if ((crc & 0x0001) != 0) {
                crc >>= 1;
                crc ^= 0xA001;
            } else {
                crc >>= 1;
            }
        }
    }
    return crc;
}

bool RS485Sensor::modbusRead(uint8_t slaveId, uint8_t funcCode, uint16_t startReg, uint16_t count, uint16_t *outRegs, uint16_t timeoutMs) {
    if (!_serial || count == 0 || count > 16) return false;

    // Xóa bộ đệm RX trước khi gửi
    while (_serial->available()) _serial->read();

    uint8_t req[8];
    req[0] = slaveId;
    req[1] = funcCode;
    req[2] = (startReg >> 8) & 0xFF;
    req[3] = startReg & 0xFF;
    req[4] = (count >> 8) & 0xFF;
    req[5] = count & 0xFF;
    uint16_t crc = calcCRC16(req, 6);
    req[6] = crc & 0xFF;
    req[7] = (crc >> 8) & 0xFF;

    _serial->write(req, 8);
    _serial->flush();

    const size_t expectedLen = 5 + count * 2;
    uint8_t resp[40];
    size_t idx = 0;
    uint32_t startMs = millis();

    while ((millis() - startMs) < timeoutMs && idx < expectedLen) {
        if (_serial->available()) {
            resp[idx++] = (uint8_t)_serial->read();
        } else {
            delay(1);
        }
    }

    if (idx < expectedLen) {
        return false;
    }

    if (resp[0] != slaveId || resp[1] != funcCode || resp[2] != count * 2) {
        return false;
    }

    uint16_t rxCrc = (uint16_t)resp[expectedLen - 2] | ((uint16_t)resp[expectedLen - 1] << 8);
    if (calcCRC16(resp, expectedLen - 2) != rxCrc) {
        Serial.println("[RS485] Loi CRC khung phan hoi Modbus!");
        return false;
    }

    for (uint16_t i = 0; i < count; i++) {
        outRegs[i] = ((uint16_t)resp[3 + i * 2] << 8) | resp[4 + i * 2];
    }

    // In khung Hex định kỳ để làm minh chứng T02
    static uint32_t lastHexLog = 0;
    if (millis() - lastHexLog > 6000) {
        lastHexLog = millis();
        Serial.print("[RS485] RX Hex: ");
        for (size_t i = 0; i < expectedLen; i++) {
            Serial.printf("%02X ", resp[i]);
        }
        Serial.println();
    }

    return true;
}

bool RS485Sensor::tryParseAsciiLine(const String &line) {
    String s = line;
    s.trim();
    if (s.length() < 3) return false;

    bool parsedAny = false;
    auto extractVal = [&](const char *key, float &out) -> bool {
        int pos = s.indexOf(key);
        if (pos < 0) return false;
        pos += strlen(key);
        while (pos < (int)s.length() && (s[pos] == ':' || s[pos] == '=' || s[pos] == '"' || s[pos] == ' ')) {
            pos++;
        }
        if (pos >= (int)s.length()) return false;
        out = s.substring(pos).toFloat();
        return true;
    };

    float v = 0;
    if (extractVal("temp", v) || extractVal("TEMP", v) || extractVal("t", v)) { _data.temp = v; parsedAny = true; }
    if (extractVal("moist", v) || extractVal("soil", v) || extractVal("humi", v) || extractVal("HUMI", v)) { _data.moist = v; parsedAny = true; }
    if (extractVal("ec", v) || extractVal("EC", v)) { _data.ec = v; parsedAny = true; }
    if (extractVal("ph", v) || extractVal("pH", v) || extractVal("PH", v)) { _data.ph = v; parsedAny = true; }
    if (extractVal("n", v) || extractVal("N", v)) { _data.n = (uint16_t)v; parsedAny = true; }
    if (extractVal("p", v) || extractVal("P", v)) { _data.p = (uint16_t)v; parsedAny = true; }
    if (extractVal("k", v) || extractVal("K", v)) { _data.k = (uint16_t)v; parsedAny = true; }

    if (parsedAny) {
        _data.detected = true;
        _data.type = RS485_UART_TEXT;
        _data.last_ok_ms = millis();
        _failCount = 0;
        Serial.printf("[RS485/UART] Nhan du lieu Text: %s\n", s.c_str());
    }
    return parsedAny;
}

bool RS485Sensor::tryAutoDetect() {
    if (!_serial) return false;

    // Kiểm tra trước xem có thiết bị nào tự gửi chuỗi Text/JSON qua UART không
    if (_serial->available()) {
        String line = _serial->readStringUntil('\n');
        if (tryParseAsciiLine(line)) return true;
    }

    const uint32_t bauds[2] = {9600, 4800};
    uint32_t baud = bauds[_scanStep % 2];
    uint8_t slaveId = (_scanStep < 2) ? 0x01 : 0x02;
    _scanStep = (_scanStep + 1) % 4;

    setBaud(baud);
    uint16_t regs[8] = {0};

    // 1. Thử đọc 7 thanh ghi (Cảm biến đất công nghiệp 7-in-1 / 4-in-1 / 3-in-1)
    if (modbusRead(slaveId, 0x03, 0x0000, 7, regs, 140)) {
        _data.detected = true;
        _data.baudrate = baud;
        _data.slave_id = slaveId;
        _lockedFunc = 0x03;
        _lockedStartReg = 0x0000;
        _lockedRegCount = 7;

        _data.moist = regs[0] / 10.0f;
        _data.temp  = ((int16_t)regs[1]) / 10.0f;
        _data.ec    = (float)regs[2];
        _data.ph    = (regs[3] > 140) ? (regs[3] / 100.0f) : (regs[3] / 10.0f);
        _data.n     = regs[4];
        _data.p     = regs[5];
        _data.k     = regs[6];
        _data.last_ok_ms = millis();
        _failCount = 0;

        if (_data.n > 0 || _data.p > 0 || _data.k > 0) {
            _data.type = RS485_SOIL_7IN1;
        } else if (_data.ec > 0 || _data.ph > 0.1f) {
            _data.type = RS485_SOIL_4IN1;
        } else {
            _data.type = RS485_SOIL_2IN1;
        }
        Serial.printf("[RS485] Tu nhan dien: %s (Baud=%lu, ID=%d)\n", getTypeName(_data.type), baud, slaveId);
        return true;
    }

    // 2. Thử đọc cảm biến không khí XY-MD02 / SHT20 RS485 (Function 0x04, reg 0x0001, 2 regs)
    if (modbusRead(slaveId, 0x04, 0x0001, 2, regs, 140)) {
        float t = ((int16_t)regs[0]) / 10.0f;
        float h = regs[1] / 10.0f;
        if (t > -30.0f && t < 80.0f && h >= 0.0f && h <= 100.0f) {
            _data.detected = true;
            _data.type = RS485_AIR_TH;
            _data.baudrate = baud;
            _data.slave_id = slaveId;
            _lockedFunc = 0x04;
            _lockedStartReg = 0x0001;
            _lockedRegCount = 2;
            _data.temp = t;
            _data.moist = h;
            _data.last_ok_ms = millis();
            _failCount = 0;
            Serial.printf("[RS485] Tu nhan dien: %s (Baud=%lu, ID=%d)\n", getTypeName(_data.type), baud, slaveId);
            return true;
        }
    }

    // 3. Thử đọc 2 thanh ghi 0x03 (Cảm biến đất 2-in-1 hoặc Generic)
    if (modbusRead(slaveId, 0x03, 0x0000, 2, regs, 140)) {
        _data.detected = true;
        _data.baudrate = baud;
        _data.slave_id = slaveId;
        _lockedFunc = 0x03;
        _lockedStartReg = 0x0000;
        _lockedRegCount = 2;
        _data.moist = regs[0] / 10.0f;
        _data.temp  = ((int16_t)regs[1]) / 10.0f;
        _data.type  = (_data.moist <= 100.0f && _data.temp > -20.0f && _data.temp < 70.0f) ? RS485_SOIL_2IN1 : RS485_GENERIC_MODBUS;
        _data.last_ok_ms = millis();
        _failCount = 0;
        Serial.printf("[RS485] Tu nhan dien: %s (Baud=%lu, ID=%d)\n", getTypeName(_data.type), baud, slaveId);
        return true;
    }

    return false;
}

bool RS485Sensor::readLocked() {
    if (_data.type == RS485_UART_TEXT) {
        if (_serial->available()) {
            String line = _serial->readStringUntil('\n');
            return tryParseAsciiLine(line);
        }
        return (millis() - _data.last_ok_ms) < 15000;
    }

    uint16_t regs[8] = {0};
    if (!modbusRead(_data.slave_id, _lockedFunc, _lockedStartReg, _lockedRegCount, regs, 160)) {
        _failCount++;
        if (_failCount >= 3) {
            Serial.println("[RS485] Mat ket noi cam bien RS485 -> Chuyen ve che do tu quet lai.");
            memset(&_data, 0, sizeof(_data));
        }
        return false;
    }

    _failCount = 0;
    _data.last_ok_ms = millis();

    if (_data.type == RS485_AIR_TH) {
        _data.temp  = ((int16_t)regs[0]) / 10.0f;
        _data.moist = regs[1] / 10.0f;
    } else if (_lockedRegCount >= 7) {
        _data.moist = regs[0] / 10.0f;
        _data.temp  = ((int16_t)regs[1]) / 10.0f;
        _data.ec    = (float)regs[2];
        _data.ph    = (regs[3] > 140) ? (regs[3] / 100.0f) : (regs[3] / 10.0f);
        _data.n     = regs[4];
        _data.p     = regs[5];
        _data.k     = regs[6];
        // Tự động nâng cấp phân loại nếu lúc đầu N/P/K = 0 nhưng sau đó có giá trị
        if (_data.n > 0 || _data.p > 0 || _data.k > 0) _data.type = RS485_SOIL_7IN1;
        else if (_data.ec > 0 || _data.ph > 0.1f) _data.type = RS485_SOIL_4IN1;
    } else {
        _data.moist = regs[0] / 10.0f;
        _data.temp  = ((int16_t)regs[1]) / 10.0f;
    }
    return true;
}

bool RS485Sensor::poll() {
    if (!_serial) return false;
    if (!_data.detected) {
        return tryAutoDetect();
    }
    return readLocked();
}
