# Firmware Master Node (`firmware/master_node`)

Thư mục này chứa toàn bộ mã nguồn Firmware dành cho **Master Node (ESP32-S3 YoloUNO)** trong hệ thống Smart Greenhouse IoT (HK261).

> **Lưu ý làm việc song song:** Developer phụ trách **Master Node** chỉ làm việc trong thư mục này. Contract giao thức ESP-NOW, board definition và driver dùng chung nằm tại [`../shared/`](../shared/README.md).

---

## 1. Kiến trúc FreeRTOS & Module
| Module | Vai trò |
| :--- | :--- |
| `src/main.cpp` | Khởi tạo FreeRTOS Mutex, 6 task đa nhiệm, luồng Serial JSON uplink & nhận lệnh từ Gateway PC |
| `src/sensor_lcd_task.cpp` | Tự dò cảm biến/cơ cấu chấp hành (DHT20, LCD, Soil, Fan PWM, Pump, RS485), lọc Median 5 + EMA ($\alpha = 0.25$) |
| `src/tinyml_task.cpp` | Suy luận TensorFlow Lite Micro (`include/model.h`) phân loại 3 trạng thái vi khí hậu |
| `src/webserver_task.cpp` | SoftAP `SmartGreenhouse-AP` + Captive Portal (DNS 53) + Web Dashboard local & quản lý kết nạp Slave |
| `src/espnow_transport.cpp` | Điều phối ESP-NOW, hàng đợi chờ duyệt, lưu danh sách Slave vào Flash NVS (`master_cfg`) |
| `src/ota_service.cpp` | Cập nhật firmware từ xa qua ArduinoOTA và HTTP OTA (`T14`) |

---

## 2. Sơ đồ chân phần cứng (YoloUNO ESP32-S3)
| Ngoại vi | Chân GPIO | Ghi chú |
| :--- | :--- | :--- |
| **DHT20 & LCD 16x2 (I2C)** | `SDA = 11`, `SCL = 12` | LCD `0x21` (fallback `0x27`, `0x3F`), DHT20 `0x38` |
| **Cảm biến độ ẩm đất** | `GPIO 1` (A0) | Tự nhận diện khi cắm vào cổng Analog |
| **Quạt PWM (Grove D3–D4)** | `GPIO 6` / `7` / `4` / `8` | Tự dò chân cắm trên cổng Grove |
| **Bơm / USB Switch (Grove D5–D6)** | `GPIO 8` / `9` / `5` | Tự động kích cả 2 chân cặp của module 2 cổng |
| **Đèn Grow Light RGB (4 LED)** | `GPIO 10` (D7) | NeoPixel full-spectrum |
| **NeoPixel & LED onboard** | `GPIO 45` (RGB), `GPIO 48` (LED) | Hiển thị trạng thái TinyML |
| **RS485 Modbus / UART** | `TX = 18` (D9), `RX = 21` (D10) | Giao tiếp `Serial2` |

---

## 3. Biên dịch & Nạp Firmware
```powershell
# Biên dịch kiểm tra
pio run -d .\firmware\master_node

# Nạp firmware qua USB
pio run -d .\firmware\master_node -e yolo_uno -t upload

# Mở Serial Monitor (115200 baud)
pio device monitor -d .\firmware\master_node -b 115200
```
