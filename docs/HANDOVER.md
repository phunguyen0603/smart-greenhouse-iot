# Tài liệu bàn giao kỹ thuật và hướng dẫn vận hành (Handover Guide)

**Đề tài:** Trạm quan trắc và điều khiển nông nghiệp công nghệ cao (Smart Greenhouse IoT)  
**Học phần:** Phát triển Ứng dụng Internet of Things (CO3037) -- HK261 | **Đơn vị:** Trường Đại học Bách Khoa -- ĐHQG TP.HCM  
**Phiên bản bàn giao:** v3.0 (Phương án A -- Cloud-Centric Single Control Authority, RS485 ID `0x04`, cách ly cổng Grove)

---

## 1. Tổng quan trạng thái hệ thống

Hệ thống hiện thực hoàn chỉnh 8/8 tính năng đề xuất (`F01--F08`), 13 yếu tố công nghệ (`T02, T04--T15`: 14.0 điểm, lấy trần **8.0/8.0**) và 2 tính năng nâng cao (`N01, N06`: 2.0 điểm, lấy trần **1.0/1.0**):

| Phân hệ | Thành phần mã nguồn | Trạng thái hiện tại |
| :--- | :--- | :--- |
| **Master Node (ESP32-S3 YoloUNO)** | `firmware/master_node/` | • Đọc DHT20 qua I2C (`0x38`) và cảm biến công nghiệp Modbus RTU RS485 (`T02`, ưu tiên ID `0x04`), lọc 2 tầng Median-5 + EMA ($\alpha = 0.25$).<br>• Hiển thị màn hình LCD $16\times 2$ I2C (`0x21` / `0x27` / `0x3F`).<br>• Suy luận TinyML tại biên (`T04`, `3,164 B` FlatBuffer): độ chính xác holdout **98.83%**, latency PC Interpreter **2.76 µs**, RAM **21.4%**, Flash **34.7%**.<br>• Wi-Fi SoftAP `SmartGreenhouse-AP` + Captive Portal DNS tại `http://192.168.4.1` (`T07`).<br>• Quản lý danh sách Slave ESP-NOW trong Flash NVS (`master_cfg`), hỗ trợ ArduinoOTA (`T14`). |
| **Slave Node (YoloUNO / ESP32Dev)** | `firmware/slave_node/` | • Tự phát `MSG_PAIR_REQ` khi cấp nguồn, lưu MAC Master và khóa `LMK` vào NVS (`slave_cfg`).<br>• Gửi Heartbeat mỗi 3 s (`MSG_HEARTBEAT`); khóa điều khiển khi mất tín hiệu > 30 s.<br>• Tự nhận diện plug-and-play theo bitmask 16-bit `caps_mask` (DHT20, LCD, Soil, Fan PWM, Pump, RS485, Grow Light).<br>• Watchdog fail-safe tự ngắt toàn bộ tải sau 45 s khi mất Master.<br>• Giữ nút `BOOT` 3 s để xóa Flash NVS và ghép đôi lại Master mới. |
| **Shared Contract & Drivers** | `firmware/shared/` | • `include/espnow_protocol.h`: Contract `struct_greenhouse_msg`, `MessageType`, `CAP_*` dùng chung.<br>• `boards/yolo_uno.json` & `lib/`: Driver DHT20, LCD I2C, `RS485Sensor`, `ExtI2CSensors` dùng chung. |
| **PC IoT Gateway (Python)** | `gateway/` | • Đọc USB CDC Serial JSON (`dtr=False, rts=False`), mở khóa luồng bằng `serial_lock`.<br>• SQLite WAL (`gateway_buffer.db`) lưu đệm ngoại tuyến và đồng bộ bù 100% lên CoreIOT (`T15`).<br>• Phương án A (`MANUAL` / `AUTO_CLOUD`): không chạy vòng lặp tự động cục bộ, giao 100% quyền tự động cho CoreIOT RuleChain.<br>• Gateway AI dự báo 60 phút (`T09`), FastAPI local dashboard 5 tab tại `http://localhost:8080` (`T10`, `N06`), trợ lý Google Gemini LLM (`N01`). |
| **Đám mây CoreIOT** | `app.coreiot.io` | • Dashboard public giám sát & RPC (`T11`), RuleChain (`T12`) giữ 100% quyền điều phối khi `control_mode === "AUTO"`, Alarm & Telegram Notification (`T13`). |

---

## 2. Sơ đồ kiến trúc và luồng dữ liệu

```text
[Khu canh tác / Node biên]
    ├── Cảm biến nhiệt ẩm RS485 Modbus RTU (UART2: TX=18, RX=21) & Soil (A0)
    └── Slave Node ESP-NOW (YoloUNO / ESP32Dev) --[ESP-NOW 2.4 GHz, PMK/LMK]--> Master Node
                                                                                      │
      ┌───────────────────────────────────────────────────────────────────────────────┘
      ▼
  MASTER NODE (YoloUNO ESP32-S3, FreeRTOS Dual-Core) ◄── Wi-Fi AP + Captive Portal ──► [Smartphone / Laptop]
    • Core 1: SensorLCD (2 s), TinyML TFLM (5 s)                                           (http://192.168.4.1)
    • Core 0: WebServer (80/53), ESP-NOW, SerialUp (2048 B atomic), ArduinoOTA
      │
      ├── USB CDC Serial JSON (115,200 baud)
      ▼
  PC IoT GATEWAY (Python 3.10+, SQLite WAL, FastAPI localhost:8080)
    • Bridge + Offline Buffer (T08, T15) + Gateway AI 60 phút (T09) + Gemini LLM (N01)
    • Đơn chủ quyền Phương án A: MANUAL <-> AUTO_CLOUD (100% CoreIOT RuleChain)
      │
      ├── MQTT QoS=1 (v1/gateway/* hoặc v1/devices/me/*)
      ▼
  COREIOT CLOUD (app.coreiot.io)
    • Dashboard Public (T11) + Smart Greenhouse RuleChain (T12) + Notification/Telegram (T13)
```

---

## 3. Sơ đồ đấu nối phần cứng và cách ly cổng Grove (Pinout)

### 3.1. Master Node (YoloUNO ESP32-S3)

- **Bus I2C (DHT20 `0x38` và LCD $16\times 2$ `0x21`/`0x27`/`0x3F`):** `SDA = GPIO 11`, `SCL = GPIO 12`, nguồn `3.3 V` / `5 V`, `GND`.
- **Bus Modbus RTU RS485 (`T02`, UART2):** `TX = GPIO 18 (D9)`, `RX = GPIO 21 (D10)` (driver tự động dò baud 9,600/4,800 và đảo chiều TX/RX nếu cắm ngược).
- **Cơ cấu chấp hành cách ly hoàn toàn cổng Grove:**
  - Quạt thông gió (PWM): cổng `D3--D4` (`GPIO 6` phát PWM/DC; `GPIO 7` giữ LOW để chống chéo chân).
  - Máy bơm tưới mini 5 V (USB Switch): cổng `D5--D6` (`GPIO 8` điều khiển Active HIGH; `GPIO 9` giữ LOW).
  - Đèn Grow Light 4-LED RGB NeoPixel WS2812B: cổng `D7` (`GPIO 10`), chỉ dò một lần duy nhất lúc khởi động trước khi gọi `begin()`.
- **Cảm biến độ ẩm đất analog:** cổng `A0` (`GPIO 1`, ADC1 12-bit, tự nhận diện cắm/rút qua pull-up/pull-down).
- **LED trạng thái tích hợp trên mạch:** `GPIO 48`.
- **Cổng nối PC Gateway:** Cắm trực tiếp vào cổng **Native USB Type-C** của YoloUNO.

### 3.2. Slave Node (YoloUNO vs ESP32 DevKit)

| Chức năng thiết bị | YoloUNO (`yolo_uno`) | ESP32 DevKit (`esp32dev`) | Ghi chú kỹ thuật |
| :--- | :--- | :--- | :--- |
| **Quạt thông gió (PWM)** | `GPIO 6` (cổng `D3--D4`, cặp `GPIO 7` giữ LOW) | `GPIO 18` | `0%`/`100%` xuất DC thuần; `1--99%` xuất PWM `analogWrite` |
| **Máy bơm tưới 5 V** | `GPIO 8` (cổng `D5--D6`, cặp `GPIO 9` giữ LOW) | `GPIO 19` | Active HIGH (`RELAY_ACTIVE_LOW = false`) cho USB Pump Switch |
| **Đèn Grow Light 4-LED RGB** | `GPIO 10` (cổng `D7`) | `GPIO 23` | NeoPixel WS2812B 4 LED, dò một lần lúc khởi động |
| **Cảm biến độ ẩm đất** | `GPIO 1` (`A0`, ADC1) | `GPIO 34` | Đọc ADC 12-bit 0--4,095, nội suy 0--100% |
| **Bus I2C (DHT20 / LCD)** | `SDA=11, SCL=12` | `SDA=21, SCL=22` | Tự nhận diện plug-and-play |
| **Modbus RTU RS485** | `TX=18 (D9), RX=21 (D10)` | `TX=17, RX=16` | Hỗ trợ cảm biến không khí & đất RS485, tự gửi thay Master nếu Master chỉ gắn nguồn |
| **Nút BOOT (xóa NVS)** | `GPIO 0` | `GPIO 0` | Nhấn giữ 3 s để xóa Flash NVS và tìm Master mới |
| **LED trạng thái mạch** | `GPIO 48` | `GPIO 2` | Nhấp nháy nhanh: chưa ghép đôi; nhấp nháy chậm: đang trực tuyến |

---

## 4. Giao thức ESP-NOW nhị phân (`firmware/shared/include/espnow_protocol.h`)

Tất cả các bản tin truyền qua ESP-NOW đều tuân thủ cấu trúc nhị phân đồng nhất định nghĩa tại `firmware/shared/include/espnow_protocol.h` (kiểm tra tĩnh `static_assert` $\le 250\,\text{B}$):

```cpp
enum MessageType : uint8_t {
    MSG_TELEMETRY    = 1,   // Master phát quảng bá dữ liệu vi khí hậu định kỳ
    MSG_CMD_ACTUATOR = 2,   // Master gửi lệnh đích danh điều khiển thiết bị chấp hành
    MSG_PAIR_REQ     = 3,   // Slave cấp nguồn phát quảng bá yêu cầu kết nạp
    MSG_PAIR_ACK     = 4,   // Master chấp thuận và gửi khóa phiên LMK 16-byte
    MSG_SLAVE_STATUS = 5,   // Slave phản hồi trạng thái cảm biến & chấp hành
    MSG_HEARTBEAT    = 6,   // Slave gửi nhịp tim định kỳ mỗi 3 s
    MSG_TELEMETRY_V2 = 7,   // Gói tin mở rộng TLV
    MSG_CMD_ENTITY   = 8    // Lệnh điều khiển thực thể mở rộng
};

typedef struct struct_greenhouse_msg {
    uint8_t  msg_type;
    uint16_t caps_mask;        // Bitmask phần cứng 16-bit (CAP_*)
    char     network_id[16];
    char     device_id[16];
    char     target_id[16];
    float    temp, humi, vpd, soil;
    int      ai_state;
    bool     fan, pump, lcd, light;
    uint8_t  fan_speed;
    uint8_t  rs485_type;
    float    rs485_temp, rs485_moist, rs485_ec, rs485_ph;
    uint16_t rs485_n, rs485_p, rs485_k;
    float    lux, co2;
    uint8_t  lmk[16];
    uint32_t timestamp;
} struct_greenhouse_msg;
```

---

## 5. Quy trình vận hành Web Dashboard và ghép đôi Node

1. **Kết nối Wi-Fi cục bộ Master:** Truy cập Wi-Fi `SmartGreenhouse-AP` (không mật khẩu); Captive Portal tự động mở hoặc truy cập `http://192.168.4.1`.
2. **Kết nạp Slave mới (plug-and-play):** Slave chưa ghép đôi phát `MSG_PAIR_REQ` mỗi 1.5 s. Mở tab *Cài đặt & Quản lý Node* trên `192.168.4.1` và nhấn chấp nhận để lưu MAC + `LMK` vào Flash NVS.
3. **Giám sát sống/chết & fail-safe:** Slave gửi Heartbeat mỗi 3 s. Nếu mất tín hiệu quá 30 s, giao diện khóa điều khiển an toàn; sau 45 s không nhận tín hiệu từ Master, Slave tự ngắt quạt, bơm và đèn.
4. **Hủy kết nạp / xóa Node:** Có thể xóa trực tiếp trên thẻ Slave tại tab *Màn hình chính* hoặc tab *Cài đặt & Quản lý Node* (`192.168.4.1`), hoặc hủy gán tại tab *Node & Cảm biến* trên `http://localhost:8080` (hoặc giữ nút `BOOT` 3 s trên mạch Slave).

---

## 6. Lưu ý kỹ thuật quan trọng khi bảo trì

1. **Cỡ stack FreeRTOS trên ESP32 tính bằng BYTES:** Hàm `xTaskCreatePinnedToCore` trên ESP-IDF tính kích thước stack theo byte (không phải word). Tác vụ có in log Serial/USB CDC bắt buộc tối thiểu `4,096 B`; tác vụ TinyML cần `8,192 B` để tránh lỗi `Stack canary watchpoint triggered`.
2. **Xung đột cổng COM khi nạp firmware:** Đóng `gateway_service.py`, Tera Term hoặc Serial Monitor trước khi chạy `pio run -t upload` để tránh lỗi `PermissionError(13, 'Access is denied.')`.
3. **Mở cổng USB CDC an toàn từ Python:** Trong `pyserial`, luôn thiết lập `ser.dtr = False` và `ser.rts = False` trước `ser.open()` để không làm ESP32-S3 tự reset mỗi khi Gateway kết nối lại.
4. **Kênh vô tuyến ESP-NOW:** Master phát SoftAP cố định ở kênh 1 (`channel = 1`), Slave ở chế độ `WIFI_STA` dùng `peer_info.channel = 0` để tự đồng bộ theo radio hiện hành.

---

## 7. Bảng lệnh thao tác nhanh

```powershell
# 1. Nạp firmware Master Node (ESP32-S3 YoloUNO)
& "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" run -d .\firmware\master_node -e yolo_uno -t upload

# 2. Nạp firmware Slave Node (YoloUNO hoặc ESP32 DevKit)
& "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" run -d .\firmware\slave_node -e yolo_uno -t upload
& "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" run -d .\firmware\slave_node -e esp32dev -t upload

# 3. Khởi chạy PC IoT Gateway kết nối CoreIOT
python .\gateway\gateway_service.py

# 4. Khởi chạy giao diện web cục bộ FastAPI (http://localhost:8080)
python .\gateway\web_app.py

# 5. Huấn luyện lại & kiểm thử TinyML
python .\ai_training\dataset_generator.py
python .\ai_training\train_tinyml.py
python .\tests\benchmark_tinyml.py
python .\tests\test_tinyml_scenarios.py

# 6. Chạy bộ kiểm thử tự động Gateway & Web UI
python .\tests\test_greenhouse_os.py
python .\tests\test_web_dashboard.py
```
