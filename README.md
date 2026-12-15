# Hệ thống quan trắc và điều khiển nông nghiệp công nghệ cao (Smart Greenhouse)

> **Học phần:** Phát triển Ứng dụng Internet of Things (CO3037) -- Học kỳ HK261 (Năm học 2025--2026)  
> **Đơn vị:** Khoa Khoa học và Kỹ thuật Máy tính -- Trường Đại học Bách Khoa, ĐHQG TP.HCM  
> **Giảng viên hướng dẫn:** TS. Lê Trọng Nhân (`trongnhanle@hcmut.edu.vn`)

## Nhóm thực hiện và liên kết nộp bài

| STT | Họ và tên | MSSV | Lớp | Email | Vai trò chính |
| :-: | :--- | :-: | :-: | :--- | :--- |
| 1 | Nguyễn Hoàng Minh Phú | 2312655 | L02 | `phu.nguyenhoangminh@hcmut.edu.vn` | Kiến trúc hệ thống, PC IoT Gateway (`T08`, `T15`), Gateway AI (`T09`), FastAPI OS (`T10`, `N06`), CoreIOT (`T11--T13`), QA |
| 2 | Lê Thanh Phong | 2312618 | L02 | `phong.le2701@hcmut.edu.vn` | Phần cứng YoloUNO, Modbus RS485 (`T02`), DHT20/LCD, ESP-NOW (`T06`), Web AP (`T07`), quay demo & tài liệu |
| 3 | Cao Quang Đôn | 2310752 | L01 | `caoquangddon5@gmail.com` | Bộ dữ liệu & huấn luyện TinyML (`T05`), suy luận trên ESP32-S3 (`T04`), ArduinoOTA (`T14`), trợ lý Gemini LLM (`N01`) |

- **Kho mã nguồn GitHub:** https://github.com/phunguyen0603/smart-greenhouse-iot
- **Báo cáo kỹ thuật hoàn chỉnh (LaTeX PDF):** [docs/report/main.pdf](docs/report/main.pdf)
- **Thư mục video demo (Google Drive -- quyền xem công khai):** https://drive.google.com/drive/folders/1Ux9WegBjPh6y4vEQRrVT6CqOSfVxE1wv
- **Tệp video demo trực tiếp (`Assignment_IoT_Demo_SmartGreenhouse.mp4`, 383.2 MB):** https://drive.google.com/file/d/1YvzFT9I-YzrU6-TagG-x5E0Qs-r3up7Y/view
- **Dashboard CoreIOT (public link):** https://app.coreiot.io/dashboard/67d278a0-e4bb-11f1-9e5a-0bef1c51c7aa?publicId=63a02680-cc86-11f1-93c2-abfd9e7a28d9
- **Sơ đồ kiến trúc & luồng hệ thống (FigJam):** https://www.figma.com/board/NO93jbouR3lLngWmrA8S16

---

## 1. Giới thiệu tổng quan

Hệ thống **Smart Greenhouse** áp dụng mô hình kiến trúc IoT 5 lớp chuẩn học thuật kết hợp phân tầng trí tuệ nhân tạo tại biên và đám mây để quan trắc, dự báo và điều hòa vi khí hậu nhà kính:

- **Đo đạc đa chuẩn và lọc nhiễu số:** Đọc nhiệt độ ($T$) và độ ẩm tương đối ($RH$) qua cảm biến I2C DHT20 và cảm biến công nghiệp Modbus RTU RS485 (`T02`, tự dò ưu tiên địa chỉ `0x04`, kiểm tra CRC-16); đọc độ ẩm đất analog ADC 12-bit. Tín hiệu qua bộ lọc 2 tầng **Median-5** khử nhiễu gai kết hợp **EMA ($\alpha = 0.25$)**.
- **TinyML trên ESP32-S3 (`T04`, `T05`):** Mô hình Keras MLP ($4 \rightarrow 16 \rightarrow 8 \rightarrow 3$, FlatBuffer **3,164 B**) phân loại 3 trạng thái vi khí hậu (`OPTIMAL`, `HEAT_STRESS_DRY`, `DISEASE_MOLD_RISK`) chu kỳ 5 s với độ chính xác **98.83%** trên tập kiểm thử độc lập 600 mẫu (không rò rỉ dữ liệu chuẩn hóa `StandardScaler`) và latency trung bình trên PC TFLite Interpreter là **2.76 µs**.
- **Mạng cục bộ ESP-NOW và Web AP (`T06`, `T07`):** Ghép đôi Master--Slave không dây plug-and-play (16-bit `caps_mask`, khóa PMK/LMK lưu Flash NVS), Heartbeat 3 s, khóa điều khiển sau 30 s, fail-safe tự ngắt tải sau 45 s; tích hợp Wi-Fi SoftAP `SmartGreenhouse-AP` + Captive Portal DNS tại `http://192.168.4.1`.
- **PC IoT Gateway và Cơ chế đơn chủ quyền điều khiển (`T08`, `T09`, `T10`, `T15`, `N06`):** Cầu nối USB CDC Serial $\leftrightarrow$ MQTT (`v1/gateway/*` và `v1/devices/me/*`), lưu đệm **SQLite WAL** (`gateway_buffer.db`) đồng bộ bù 100% khi mất mạng, dự báo tuyến tính 60 phút, phát hiện sự kiện/xuất CSV và giao diện FastAPI local dashboard (`http://localhost:8080`). Hệ thống tuân thủ **Phương án A (Cloud-Centric Single Control Authority)**: chỉ có hai trạng thái `MANUAL` và `AUTO_CLOUD`, giao 100% quyền tự động bật/tắt quạt--bơm cho **CoreIOT RuleChain** nhằm triệt tiêu hoàn toàn xung đột điều khiển.
- **Nền tảng CoreIOT và trợ lý LLM (`T11--T14`, `N01`):** Dashboard public, RuleChain có hysteresis chống dao động bật/tắt liên tục, Notification/Telegram, cập nhật firmware không dây **ArduinoOTA** qua Wi-Fi và trợ lý nông học **Google Gemini REST API** theo 5 hồ sơ cây trồng.

---

## 2. Bảng tự đánh giá yếu tố công nghệ (mục tiêu: 10.0 / 10.0)

| Nhóm | Mã | Yếu tố công nghệ | Hiện thực trong đề tài | Vị trí mã nguồn / minh chứng | Điểm |
| :--- | :---: | :--- | :--- | :--- | :---: |
| **Cảm biến** | **T02** | Cảm biến Modbus RTU RS485 | Đọc đầu dò nhiệt ẩm không khí công nghiệp RS485 (tự dò ID `0x04`, CRC-16) | `firmware/shared/lib/RS485Sensor/` | **1.0** |
| **TinyML** | **T04** | Suy luận TinyML trên thiết bị | TFLite Micro trên ESP32-S3 phân loại 3 lớp vi khí hậu, chu kỳ 5 s | `firmware/master_node/src/tinyml_task.cpp` | **1.0** |
| | **T05** | Thu thập dữ liệu, train và export | Sinh 3,000 mẫu có hiệu chuẩn nhiễu DHT20, chia phân tầng, xuất `model.h` (`3,164 B`) | `ai_training/` | **1.0** |
| **Cục bộ** | **T06** | Giao tiếp không dây ESP-NOW | Truyền telemetry và lệnh điều khiển plug-and-play, PMK/LMK NVS, fail-safe 45 s | `firmware/shared/include/espnow_protocol.h`, `firmware/slave_node/` | **1.5** |
| | **T07** | Webserver trên thiết bị | ESP32-S3 SoftAP `192.168.4.1` + Captive Portal điều khiển tại chỗ, quản lý Slave | `firmware/master_node/src/webserver_task.cpp` | **1.0** |
| **IoT Gateway** | **T08** | IoT Gateway trên PC | Cầu nối Serial JSON $\leftrightarrow$ MQTT CoreIOT, đồng bộ trạng thái & RPC | `gateway/gateway_service.py` | **1.0** |
| | **T09** | AI chạy trên IoT Gateway | Dự báo nhiệt độ, độ ẩm, VPD 60 phút, phát hiện sớm sốc nhiệt & đọng sương | `gateway/gateway_ai.py` | **1.0** |
| | **T10** | Giao diện giám sát Gateway | Local web dashboard FastAPI (`http://localhost:8080`) 5 tab tiếng Việt | `gateway/web_app.py`, `gateway/web/` | **1.0** |
| | **T15** | Đồng bộ Gateway với CoreIOT | Gateway MQTT API (`v1/gateway/*`) + SQLite WAL offline buffer đồng bộ bù 100% | `gateway/gateway_service.py`, `gateway/greenhouse_db.py` | **2.0** |
| **CoreIOT** | **T11** | Template & Dashboard CoreIOT | Device Profile `Greenhouse_Profile` & Dashboard public thời gian thực | `app.coreiot.io` | **1.0** |
| | **T12** | RuleChain CoreIOT | RuleChain giữ 100% chủ quyền `AUTO_CLOUD` (`msg.control_mode === "AUTO"`) kèm hysteresis | `app.coreiot.io` | **1.0** |
| | **T13** | Notification vượt ngưỡng | Cảnh báo tức thời qua CoreIOT Notification Center & Telegram | `app.coreiot.io` | **0.5** |
| | **T14** | Cập nhật firmware OTA | Nạp firmware không dây qua Wi-Fi bằng ArduinoOTA (`ota_service.cpp`) | `firmware/master_node/src/ota_service.cpp` | **2.0** |
| **Tổng công nghệ** | | *(Lấy trần tối đa 8.0)* | **Tổng điểm các yếu tố đã hiện thực: 14.0 điểm -> Đạt tối đa** | | **8.0 / 8.0** |
| **Nâng cao** | **N01** | Trợ lý ảo LLM | Google Gemini REST API phân tích sinh lý cây trồng theo 5 hồ sơ & gợi ý RPC | `gateway/llm_assistant.py` | **1.0** |
| | **N06** | Dashboard riêng & lưu sự kiện | FastAPI đa vùng kết hợp phát hiện/ghi nhận sự kiện vào SQLite và xuất CSV | `gateway/web_app.py`, `gateway/greenhouse_db.py` | **1.0** |
| **Báo cáo** | -- | Báo cáo chuẩn học thuật | Báo cáo LaTeX 6 chương + Phụ lục + Tài liệu tham khảo IEEE | `docs/report/main.pdf` | **2.0 / 2.0** |
| **Tổng kết** | | *(Mục tiêu bài tập lớn)* | **Đạt điểm tối đa theo thang đánh giá CO3037** | | **10.0 / 10.0** |

---

## 3. Cấu trúc thư mục dự án

```text
smart-greenhouse-iot/
├── .github/
│   ├── CODEOWNERS                       # Phân quyền sở hữu Master / Slave / Shared trên GitHub
│   └── pull_request_template.md         # Checklist review trước khi merge PR
├── ai_training/                         # [T05] Huấn luyện và xuất mô hình TinyML
│   ├── dataset_generator.py             # Sinh 3,000 mẫu vi khí hậu chuẩn VPD có nhiễu DHT20
│   ├── train_tinyml.py                  # Huấn luyện Keras MLP (zero leakage) & xuất model.h
│   ├── greenhouse_sensor_data.csv       # Bộ dữ liệu 3,000 mẫu (1,000 mẫu/lớp)
│   ├── greenhouse_model.tflite          # Mô hình TFLite FlatBuffer (3,164 B)
│   ├── model.h                          # Bản sao C header xuất ra từ quá trình huấn luyện
│   └── training_metrics.json            # Số liệu đánh giá cho Chương 4
├── firmware/
│   ├── master-node.code-workspace       # VS Code workspace cho Master Node
│   ├── slave-node.code-workspace        # VS Code workspace cho Slave Node
│   ├── shared/                          # Contract giao thức & driver phần cứng dùng chung
│   │   ├── boards/yolo_uno.json         # Định nghĩa board YoloUNO ESP32-S3 dùng chung
│   │   ├── include/espnow_protocol.h    # Contract struct_greenhouse_msg, MessageType, CAP_*
│   │   └── lib/                         # Driver DHT20, LCD I2C, RS485Sensor, ExtI2C
│   ├── master_node/                     # Firmware Master Node (ESP32-S3 YoloUNO)
│   │   ├── platformio.ini               # Cấu hình PlatformIO (yolo_uno)
│   │   ├── include/                     # global.h, model.h, *_task.h, ota_service.h
│   │   └── src/                         # main, sensor_lcd, tinyml, webserver, espnow, ota
│   └── slave_node/                      # Firmware Slave Node (yolo_uno & esp32dev)
│       ├── platformio.ini               # Hỗ trợ esp32dev và yolo_uno
│       ├── include/                     # slave_config.h, hardware_manager.h, espnow_slave.h
│       ├── src/                         # main.cpp, hardware_manager.cpp, espnow_slave.cpp
│       └── README.md                    # Hướng dẫn đấu nối & ghép đôi Slave
├── gateway/                             # [T08, T09, T10, T15, N01, N06] IoT Gateway Python trên PC
│   ├── config.example.yaml              # Mẫu cấu hình (không chứa Access Token thật)
│   ├── gateway_service.py               # Gateway Core: Serial <-> MQTT + Đơn chủ quyền + SQLite Sync
│   ├── greenhouse_db.py                 # SQLite WAL store, event logs, topology & command queue
│   ├── gateway_ai.py                    # [T09] Thuật toán AI dự báo 60 phút, sốc nhiệt & đọng sương
│   ├── web_app.py                       # [T10] Web dashboard cục bộ FastAPI (http://localhost:8080)
│   ├── zone_resolver.py                 # Tổng hợp đa vùng & tự phân loại RS485 Air/Soil
│   ├── config_manager.py                # Đọc/ghi cấu hình gateway/config.yaml & che token
│   ├── demo_data.py                     # Bộ dữ liệu mẫu cho Demo Mode
│   ├── constants.py                     # Hằng số capability flags & hồ sơ cây trồng
│   ├── web/                             # Frontend tĩnh (index.html, styles.css, app.js, charts.js)
│   ├── llm_assistant.py                 # [N01] Trợ lý nông học Google Gemini REST API
│   └── requirements.txt                 # Danh sách thư viện Python
├── tests/                               # Bộ kiểm thử & đo đạc Chương 4
│   ├── benchmark_tinyml.py              # Đo Accuracy, Confusion Matrix & Latency TinyML
│   ├── latency_tester.py                # Đo độ trễ MQTT QoS=1 (PUBACK) lên CoreIOT
│   ├── test_greenhouse_os.py            # 7 nhóm QA test (SQLite, RS485, Single Control Authority)
│   ├── test_web_dashboard.py            # Kiểm thử API & hợp đồng giao diện Web Dashboard FastAPI
│   ├── test_tinyml_scenarios.py         # Kiểm thử 3 kịch bản vi khí hậu TinyML
│   └── tinyml_llm_harness.py            # Harness kiểm thử TinyML + Gemini LLM
├── docs/                                # Tài liệu bàn giao, hướng dẫn phần cứng & báo cáo
│   ├── HANDOVER.md                      # Tài liệu bàn giao kỹ thuật chi tiết
│   ├── assignment/                      # Đề bài & mẫu báo cáo gốc của giảng viên (.docx)
│   ├── guides/                          # Hướng dẫn phần cứng và rà soát đề tài
│   └── report/                          # Báo cáo LaTeX hoàn chỉnh (main.tex, content/, main.pdf)
└── README.md                            # Tài liệu hướng dẫn toàn diện
```

---

## 4. Hướng dẫn cài đặt và vận hành

### 4.1. Cài đặt môi trường Python

```bash
git clone https://github.com/phunguyen0603/smart-greenhouse-iot.git
cd smart-greenhouse-iot
pip install -r gateway/requirements.txt
```

### 4.2. Huấn luyện và đánh giá TinyML (`T04`, `T05`)

```bash
python ai_training/dataset_generator.py
python ai_training/train_tinyml.py
python tests/benchmark_tinyml.py
python tests/test_tinyml_scenarios.py
```

### 4.3. Biên dịch và nạp firmware Master Node & Slave Node

Đảm bảo đóng các phần mềm chiếm cổng COM (Tera Term, Serial Monitor) trước khi nạp:

```powershell
# Trên Windows nếu pio chưa nằm trong PATH, dùng trực tiếp:
# $pio = "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe"

# Nạp Master Node (ESP32-S3 YoloUNO)
pio run -d ./firmware/master_node -e yolo_uno -t upload

# Nạp Slave Node (YoloUNO ESP32-S3 hoặc ESP32 DevKit)
pio run -d ./firmware/slave_node -e yolo_uno -t upload
# pio run -d ./firmware/slave_node -e esp32dev -t upload
```

- Khi khởi động, LCD $16\times 2$ hiển thị nhiệt độ, độ ẩm, VPD và nhãn TinyML (`OPT`, `DRY`, `MLD`).
- Master phát Wi-Fi SoftAP `SmartGreenhouse-AP` (không mật khẩu) tích hợp Captive Portal tại `http://192.168.4.1` để giám sát tại chỗ, duyệt kết nạp Slave mới vào Flash NVS và điều khiển thiết bị trực tiếp ngoại tuyến.
- Slave gửi `MSG_HEARTBEAT` mỗi 3 s; nếu mất liên lạc > 30 s giao diện sẽ khóa điều khiển và sau 45 s Slave tự ngắt toàn bộ tải an toàn (fail-safe).

### 4.4. Khởi chạy PC IoT Gateway và Local Web Dashboard

1. Sao chép `gateway/config.example.yaml` thành `gateway/config.yaml` (được bỏ qua trong `.gitignore`), điền `access_token` của CoreIOT.
2. Mở hai cửa sổ terminal để chạy Gateway Core và FastAPI Local Dashboard:

```bash
# Terminal 1: Khởi chạy cầu nối Serial <-> CoreIOT MQTT
python gateway/gateway_service.py

# Terminal 2: Khởi chạy giao diện web cục bộ tại http://localhost:8080
python gateway/web_app.py
```

### 4.5. Kiểm thử tự động và đo đạc

```bash
python tests/test_greenhouse_os.py
python tests/test_web_dashboard.py
node --check gateway/web/app.js
python tests/latency_tester.py    # Tắt gateway_service.py trước khi đo RTT
```

---

## 5. Tài liệu bàn giao kỹ thuật

Xem hướng dẫn chi tiết về kiến trúc FreeRTOS, sơ đồ chân pinout, cách ly cổng Grove, xử lý lỗi USB CDC/Serial và cấu trúc bản tin ESP-NOW nhị phân tại [docs/HANDOVER.md](docs/HANDOVER.md).
