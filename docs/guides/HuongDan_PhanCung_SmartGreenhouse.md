# Danh sách phần cứng và hướng dẫn vận hành với mạch thật

**Đề tài:** Trạm quan trắc và điều khiển nông nghiệp công nghệ cao (Smart Greenhouse -- ESP32-S3 YoloUNO & CoreIOT)

---

## Phần 1: Danh sách phần cứng và phân bổ chân kết nối

Dựa trên phân bổ chân GPIO, chuẩn giao tiếp và driver hiện thực trong `firmware/master_node/include/global.h`, `firmware/slave_node/include/slave_config.h` và `firmware/shared/lib/RS485Sensor/`:

| STT | Thiết bị / linh kiện | Chân kết nối trong mã nguồn | Số lượng | Vai trò trong hệ thống |
| :-: | :--- | :--- | :-: | :--- |
| **1** | **Bo mạch YoloUNO (ESP32-S3)** | Wi-Fi, ESP-NOW, USB-C CDC, I2C, UART2, LED `GPIO 48` | **2** | **Board 1 (Master Node):** TinyML (`T04`), Web AP (`T07`), OTA (`T14`), cầu nối USB CDC.<br>**Board 2 (Slave Node):** Chấp hành và cảm biến biên qua ESP-NOW (`T06`). |
| **2** | **Cảm biến nhiệt ẩm DHT20** | I2C (`SDA = GPIO 11`, `SCL = GPIO 12`, địa chỉ `0x38`) | **1--2** | Đo nhiệt độ và độ ẩm không khí nội bộ trên Master/Slave Node. |
| **3** | **Cảm biến nhiệt ẩm công nghiệp Modbus RS485 + module UART--RS485 (`T02`)** | UART2 (`TX = GPIO 18 / D9`, `RX = GPIO 21 / D10`), ưu tiên Modbus ID `0x04` | **1** | Đầu dò công nghiệp chống ẩm; driver tự quét 9,600/4,800 baud và tự đảo chân TX/RX. |
| **4** | **Màn hình LCD $16\times 2$ I2C** | I2C (`0x21` / `0x27` / `0x3F`), chung bus `GPIO 11, 12` | **1** | Hiển thị $T$, $RH$, VPD và nhãn TinyML (`OPT`/`DRY`/`MLD`) tại chỗ. |
| **5** | **Cảm biến độ ẩm đất analog** | Analog ADC1 (`A0 / GPIO 1`) | **1** | Đo độ ẩm giá thể 12-bit, tự nhận diện cắm/rút qua pull-up/pull-down. |
| **6** | **Quạt PWM, máy bơm 5 V, đèn Grow Light 4-LED RGB** | Cách ly cổng Grove: Quạt `D3--D4` (`GPIO 6/7`), Bơm `D5--D6` (`GPIO 8/9`), Đèn `D7` (`GPIO 10`) | **1 bộ** | Cơ cấu chấp hành thực tế trên cả Master và Slave (tránh xung chéo chân). |
| **7** | **Cáp USB Type-C truyền dữ liệu** | Cáp dữ liệu chuẩn (hỗ trợ USB CDC) | **2** | Nạp firmware và truyền Serial JSON (`115,200 baud`) lên PC Gateway. |
| **8** | **PC / laptop cá nhân** | Windows / Linux, Wi-Fi & cổng USB | **1** | Vận hành PC IoT Gateway (`T08`, `T09`, `T10`, `T15`, `N01`, `N06`). |

---

## Phần 2: Quy trình đấu nối và vận hành từng bước

### Bước 1: Đấu nối phần cứng đúng cổng cách ly

1. Nối **DHT20** và **LCD $16\times 2$ I2C** chung vào bus I2C (`SDA = GPIO 11`, `SCL = GPIO 12`, nguồn `3.3 V`/`5 V`, `GND`).
2. Nếu dùng **cảm biến RS485 (`T02`)**, nối module UART--RS485 vào cổng `D9--D10` (`TX = GPIO 18`, `RX = GPIO 21`) và cấp nguồn ngoài `5 V`/`12 V` cho đầu dò theo thông số nhà sản xuất.
3. Cắm các cơ cấu chấp hành vào đúng cổng riêng biệt: Quạt PWM vào `D3--D4`, Máy bơm USB Switch vào `D5--D6`, Đèn 4-LED RGB NeoPixel vào `D7`.
4. Cắm bo mạch Master YoloUNO vào cổng USB của máy tính và kiểm tra cổng COM trong Device Manager (`COM3`, `COM5`, ...).

### Bước 2: Biên dịch và nạp firmware cho Master và Slave

Đóng toàn bộ `gateway_service.py` và Serial Monitor trước khi nạp. Tại thư mục gốc `D:\BK\HK261\IoT\Assignment`, chạy:

```powershell
$pio = "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe"

# Nạp Master Node (ESP32-S3 YoloUNO)
& $pio run -d .\firmware\master_node -e yolo_uno -t upload

# Nạp Slave Node (YoloUNO hoặc ESP32 DevKit)
& $pio run -d .\firmware\slave_node -e yolo_uno -t upload
```

Kiểm tra ngay sau khi nạp:
- **LCD $16\times 2$:** Hiển thị `T:..C  H:..%` ở dòng 1 và `VPD:.. AI:OPT` ở dòng 2.
- **Webserver cục bộ (`T07`):** Kết nối Wi-Fi `SmartGreenhouse-AP` (không mật khẩu), mở `http://192.168.4.1` để xem thông số và duyệt kết nạp Slave mới.

### Bước 3: Khởi chạy PC IoT Gateway và Local Dashboard

```powershell
# Terminal 1: Cầu nối Serial <-> CoreIOT MQTT
python .\gateway\gateway_service.py

# Terminal 2: Giao diện FastAPI Local Dashboard (http://localhost:8080)
python .\gateway\web_app.py
```

- Khi Terminal 1 báo `[Gateway Serial] Connected to ESP32 on COM...`, dữ liệu thật đang được đồng bộ hai chiều với CoreIOT.
- Ở chế độ `THỦ CÔNG` (`MANUAL`), thao tác bật/tắt quạt, bơm, đèn trên `http://localhost:8080`, CoreIOT Dashboard hoặc `http://192.168.4.1` tác động trực tiếp xuống mạch.
- Ở chế độ `TỰ ĐỘNG` (`AUTO_CLOUD`), CoreIOT RuleChain giữ 100% quyền điều phối bật/tắt quạt và bơm khi vi khí hậu vượt ngưỡng.

### Bước 4: Kiểm thử đồng bộ Gateway và lưu đệm ngoại tuyến (`T15`)

1. Trên `app.coreiot.io`, mở `Entities -> Devices -> Greenhouse_Gateway_PC`, bật `Is gateway = ON`.
2. Trong `gateway/config.yaml`, đặt `gateway_sync.enabled: true` và khởi động lại `gateway_service.py`.
3. Ngắt Wi-Fi PC trong 1--3 phút để kiểm tra SQLite WAL offline buffer tích lũy gói tin; bật Wi-Fi trở lại và quan sát log `[Offline Sync]` đồng bộ bù 100% gói tin lên `YoloUNO_Node1`.

### Bước 5: Đo đạc kiểm chứng Chương 4 và nạp OTA (`T14`)

1. Tắt `gateway_service.py` trước khi đo độ trễ MQTT (`tests/latency_tester.py`) để tránh tranh chấp Access Token trên CoreIOT.
2. Để nạp OTA qua Wi-Fi (`T14`), tăng `FIRMWARE_VERSION` trong `firmware/master_node/include/ota_service.h`, kết nối Wi-Fi `SmartGreenhouse-AP` và chạy `espota.py` tới `192.168.4.1:3232`.
