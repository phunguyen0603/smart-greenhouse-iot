# Trạm Quan Trắc & Điều Khiển Nông Nghiệp Công Nghệ Cao (Smart Greenhouse)
> **Môn học**: Internet of Things (IoT) - Học kỳ 261 (Năm học 2025–2026)  
> **Trường**: Đại học Bách Khoa - ĐHQG TP. Hồ Chí Minh  
> **Giảng viên hướng dẫn**: TS. Lê Trọng Nhân (`trongnhanle@hcmut.edu.vn`)

---

## 1. Giới thiệu tổng quan
Hệ thống **Smart Greenhouse** là giải pháp IoT toàn diện ứng dụng mô hình đo lường nông nghiệp chuẩn quốc tế và **Trí tuệ nhân tạo tại biên (TinyML / Edge AI)** để tự động hóa giám sát và điều hòa vi khí hậu nhà kính:
- Đo đạc thông số thực tế: **Nhiệt độ ($T$)** và **Độ ẩm ($RH$)** qua cảm biến I2C DHT20.
- Lọc tín hiệu số 2 tầng: **Median Filter (5 mẫu)** khử nhiễu xung gai + **Exponential Moving Average ($\alpha=0.25$)** làm mượt xu hướng (kế thừa LAB 3).
- **Edge AI (TinyML)** trên ESP32-S3: Nội suy chỉ số **Độ hụt áp suất hơi (VPD - Vapor Pressure Deficit)** và phân loại trạng thái sức khỏe nhà kính (`OPTIMAL`, `HEAT_STRESS_DRY`, `DISEASE_MOLD_RISK`) trong thời gian suy luận chỉ **2.2 us**, độ chính xác **99.00%**.
- **IoT Gateway PC**: Cầu nối hai chiều MQTT lên nền tảng **CoreIOT**, tích hợp thuật toán AI dự báo xu hướng vi khí hậu trước 1 giờ và giao diện giám sát web cục bộ **FastAPI** (`http://localhost:8080`).
- **Hạ tầng đám mây CoreIOT**: RuleChain kích hoạt logic điều khiển tự động khi phát hiện rủi ro và gửi thông báo khẩn cấp tức thời về **Telegram Bot**.
- **Trợ lý chuyên gia AI Gemini (LLM)**: Tư vấn nông nghiệp và phân tích sinh lý cây trồng bằng ngôn ngữ tự nhiên.

---

## 2. Bảng Tự Đánh Giá Yếu Tố Công Nghệ (Điểm mục tiêu: 10/10)

| Nhóm | Mã | Yếu tố công nghệ | Hiện thực trong đề tài | Vị trí mã nguồn | Điểm |
| :--- | :---: | :--- | :--- | :--- | :---: |
| **Cảm biến** | **T01** | Cảm biến I2C trên Tasmota | Nạp Tasmota lên YoloUNO, dùng script Berry `dht20.be` đọc DHT20 I2C, Web UI và gửi telemetry | `firmware/tasmota_demo/` | **0.5** |
| **TinyML** | **T04** | TinyML suy luận trên thiết bị | Chạy TFLite Micro trên ESP32-S3 phân loại vi khí hậu 3 lớp, chu kỳ 5s | `firmware/master_node/src/tinyml_task.cpp` | **1.0** |
| | **T05** | Thu thập, train, export TinyML | Script sinh 3.000 mẫu dataset, train Keras, lượng tử hóa và xuất `model.h` | `ai_training/` | **1.0** |
| **Cục bộ** | **T06** | Giao tiếp không dây ESP-NOW | Truyền telemetry và lệnh điều khiển broadcast/unicast tốc độ cao giữa các node | `firmware/shared/include/espnow_protocol.h`, `firmware/master_node/src/espnow_transport.cpp`, `firmware/slave_node/src/espnow_slave.cpp` | **1.5** |
| | **T07** | Webserver trên thiết bị | ESP32-S3 host trang web HTML5/CSS nội bộ: xem số liệu, chỉnh ngưỡng và điều khiển local | `firmware/master_node/src/webserver_task.cpp` | **1.0** |
| **IoT Gateway** | **T08** | IoT Gateway trên PC | Script Python cầu nối Serial/MQTT với CoreIOT, phân phối lệnh RPC xuống node | `gateway/gateway_service.py` | **1.0** |
| | **T09** | AI chạy trên IoT Gateway | Dự báo chuỗi thời gian nhiệt ẩm trước 1 giờ, phát hiện sớm sốc nhiệt và đọng sương | `gateway/gateway_ai.py` | **1.0** |
| | **T10** | Giao diện giám sát trên Gateway | Dashboard web cục bộ bằng FastAPI trên máy tính, biểu đồ thời gian thực, điều khiển offline | `gateway/web_app.py` | **1.0** |
| | **T15** | Đồng bộ IoT Gateway với CoreIOT | Chuẩn Gateway MQTT API (`v1/gateway/*`) + SQLite Offline Buffer tự đồng bộ bù khi mất mạng | `gateway/gateway_service.py` | **2.0** |
| **CoreIOT** | **T11** | Template & Dashboard CoreIOT | Thiết kế Dashboard trực tiếp trên CoreIOT: Gauges, biểu đồ lịch sử, thẻ TinyML/VPD, switch RPC | `app.coreiot.io` | **1.0** |
| | **T12** | RuleChain CoreIOT | Tự động hóa: Nếu TinyML/Nhiệt/Ẩm cảnh báo rủi ro $\implies$ tự động gửi RPC bật quạt | `app.coreiot.io` | **1.0** |
| | **T13** | Notification vượt ngưỡng | Cảnh báo tức thời qua CoreIOT Notification Center (Web/Email) & Telegram | `app.coreiot.io` | **0.5** |
| | **T14** | Cập nhật firmware OTA | Hỗ trợ nạp firmware từ xa qua Wi-Fi bằng ArduinoOTA và HTTP Update | `firmware/master_node/src/ota_service.cpp` | **2.0** |
| **TỔNG CÔNG NGHỆ** | | *(Lấy trần tối đa 8.0)* | **Tổng điểm các yếu tố đã hiện thực: 13.5 điểm $\implies$ Đạt tối đa** | | **8.0 / 8.0** |
| **Nâng cao** | **N01** | Trợ lý ảo LLM | Tích hợp Google Gemini AI chẩn đoán sức khỏe cây trồng và tư vấn canh tác | `gateway/llm_assistant.py` | **1.0** |
| | **N07** | Tự deploy ThingsBoard local | File `docker-compose.yml` triển khai ThingsBoard Community Edition độc lập | `docker_thingsboard/docker-compose.yml` | **(1.0)** |
| **Báo cáo** | - | Báo cáo chuẩn mẫu | 6 chương đầy đủ minh chứng, bảng tự đánh giá, trích dẫn $\ge 5$ tài liệu IEEE | `docs/report/BaoCao_KhungChuan_SmartGreenhouse.md` | **2.0 / 2.0** |
| **TỔNG KẾT** | | | **ĐẠT ĐIỂM TỐI ĐA** | | **10.0 / 10.0** |

---

## 3. Cấu trúc thư mục dự án
```
Assignment/
├── .github/
│   ├── CODEOWNERS                       # Phân quyền sở hữu Master / Slave / Shared trên GitHub
│   └── pull_request_template.md         # Checklist trước khi merge PR
├── ai_training/                         # [T05] Huấn luyện và xuất mô hình TinyML
│   ├── dataset_generator.py             # Sinh bộ dữ liệu vi khí hậu nhà kính chuẩn VPD
│   ├── train_tinyml.py                  # Huấn luyện mô hình Keras & xuất model.h sang master_node
│   ├── greenhouse_sensor_data.csv       # Bộ dữ liệu 3.000 mẫu
│   ├── greenhouse_model.tflite          # File mô hình TFLite (3.2 KB)
│   ├── model.h                          # Bản sao C header xuất ra từ quá trình train
│   └── training_metrics.json            # Số liệu đánh giá cho Báo cáo
├── firmware/
│   ├── master-node.code-workspace       # VS Code workspace riêng cho người làm Master Node
│   ├── slave-node.code-workspace        # VS Code workspace riêng cho người làm Slave Node
│   ├── shared/                          # [DÙNG CHUNG] Contract giao thức & driver phần cứng
│   │   ├── boards/yolo_uno.json         # Định nghĩa board YoloUNO ESP32-S3 dùng chung
│   │   ├── include/espnow_protocol.h    # Contract struct_greenhouse_msg, MessageType, CAP_*
│   │   └── lib/                         # Driver phần cứng dùng chung (DHT20, LCD, RS485Sensor)
│   ├── master_node/                     # [Người 1] Firmware Master Node (ESP32-S3 YoloUNO)
│   │   ├── platformio.ini               # Trỏ boards_dir & lib_extra_dirs về ../shared
│   │   ├── include/                     # global.h, greenhouse_profile.h, *_task.h, model.h
│   │   └── src/                         # main.cpp, sensor_lcd_task, tinyml_task, webserver_task, espnow_transport, ota_service
│   ├── slave_node/                      # [Người 2] Firmware Slave Node (ESP32 / YoloUNO)
│   │   ├── platformio.ini               # Hỗ trợ cả esp32dev và yolo_uno, trỏ về ../shared
│   │   ├── include/                     # slave_config.h, hardware_manager.h, espnow_slave.h
│   │   ├── src/                         # main.cpp, hardware_manager.cpp, espnow_slave.cpp
│   │   └── README.md                    # Hướng dẫn đấu nối & ghép đôi
│   └── tasmota_demo/                    # [T01] Script Berry & cấu hình Tasmota
│       ├── dht20.be                     # Script Berry đọc DHT20 qua I2C
│       └── tasmota_guide.md             # Hướng dẫn nạp và minh chứng T01
├── gateway/                             # [T08, T09, T10, T15, N01, N06] IoT Gateway Python trên PC
│   ├── config.example.yaml              # Mẫu cấu hình (copy thành config.yaml để điền Token)
│   ├── config.yaml                      # Cấu hình thật (được bỏ qua trong .gitignore)
│   ├── gateway_service.py               # Gateway core: Cầu nối Serial/MQTT + SQLite Sync
│   ├── greenhouse_db.py                 # SQLite WAL store, event logs, topology & command queue
│   ├── gateway_ai.py                    # [T09] Thuật toán AI dự báo trước 1 giờ
│   ├── web_app.py                       # [T10] Giao diện Web Dashboard GREENHOUSE OS (FastAPI)
│   ├── zone_resolver.py                 # Logic tổng hợp đa vùng & sensor fusion
│   ├── config_manager.py                # Đọc/ghi cấu hình gateway/config.yaml & che token
│   ├── demo_data.py                     # Bộ dữ liệu mẫu cho Demo Mode
│   ├── constants.py                     # Hằng số capability flags & thông số cây trồng
│   ├── web/                             # Giao diện frontend tĩnh (HTML, CSS, JS, Charts)
│   ├── llm_assistant.py                 # [N01] Trợ lý ảo AI Gemini chẩn đoán sức khỏe nhà kính
│   └── requirements.txt                 # Danh sách thư viện Python
├── docker_thingsboard/                  # [N07] Tự triển khai ThingsBoard Local
│   └── docker-compose.yml               # Docker Compose ThingsBoard CE & PostgreSQL
├── tests/                               # [Chương 4 Báo cáo & QA] Đo đạc và kiểm thử
│   ├── benchmark_tinyml.py              # Đánh giá Accuracy, Latency, F1-Score
│   ├── latency_tester.py                # Đo độ trễ MQTT QoS=1 lên CoreIOT
│   ├── test_greenhouse_os.py            # QA Suite cho SQLite DB, zone fusion & RS485
│   ├── test_web_dashboard.py            # Kiểm thử API & hợp đồng giao diện Web Dashboard FastAPI
│   ├── test_tinyml_scenarios.py         # Kiểm thử 3 kịch bản vi khí hậu TinyML
│   └── tinyml_llm_harness.py            # Test harness cho TinyML + Gemini LLM
├── docs/                                # Tài liệu, hướng dẫn và khung báo cáo
│   ├── HANDOVER.md                      # Tài liệu bàn giao kỹ thuật chi tiết
│   ├── assignment/                      # Đề bài & mẫu báo cáo gốc của giảng viên (.docx)
│   ├── guides/                          # Tài liệu review đề tài & hướng dẫn phần cứng
│   └── report/                          # Khung báo cáo chuẩn & thư mục ảnh minh chứng (images/)
└── README.md                            # Tài liệu hướng dẫn toàn diện
```

---

## 4. Hướng dẫn cài đặt & Vận hành

### 4.1. Môi trường & Thư viện Python
Cài đặt các gói phụ thuộc trên PC:
```bash
pip install -r gateway/requirements.txt
```

### 4.2. Huấn luyện & Đánh giá TinyML (T04, T05)
Chạy script sinh dữ liệu và huấn luyện mô hình:
```bash
python ai_training/dataset_generator.py
python ai_training/train_tinyml.py
python tests/benchmark_tinyml.py
```

### 4.3. Biên dịch và nạp Firmware Master Node (ESP32-S3 YoloUNO)
Sử dụng PlatformIO trong VS Code (mở `firmware/master-node.code-workspace`) hoặc qua CLI:
```bash
pio run -d ./firmware/master_node -e yolo_uno -t upload
pio device monitor -d ./firmware/master_node -b 115200
```
- Khi khởi động, màn hình LCD 16x2 sẽ hiển thị nhiệt độ, độ ẩm và nhãn chẩn đoán TinyML (`OPT`, `DRY`, `MLD`).
- ESP32 tự động phát Wi-Fi Access Point **`SmartGreenhouse-AP`** (mạng mở, không mật khẩu). Tích hợp **Captive Portal** (DNS Port 53) tự động mở Web Dashboard ngay khi thiết bị kết nối Wi-Fi (hoặc truy cập `http://192.168.4.1`).

### 4.4. Biên dịch và nạp Firmware cho Slave Node (T06)
Mở `firmware/slave-node.code-workspace` trong VS Code hoặc xem chi tiết tại [firmware/slave_node/README.md](firmware/slave_node/README.md):
```bash
# Nạp cho board ESP32 thường (DevKit/NodeMCU):
pio run -d ./firmware/slave_node -e esp32dev -t upload

# Nạp cho board YoloUNO (ESP32-S3):
pio run -d ./firmware/slave_node -e yolo_uno -t upload
```
* **Quy trình kết nạp an toàn**:
  1. Khi Node con cắm điện, nó phát yêu cầu `MSG_PAIR_REQ`.
  2. Trên Web Master, tab **`⚙️ CÀI ĐẶT & KẾT NẠP`** xuất hiện thông báo chờ duyệt.
  3. Bấm **`[✅ CHẤP NHẬN KẾT NẠP]`** để lưu vĩnh viễn vào Flash (NVS) của Master.
  4. Node con sẽ xuất hiện trên **`📊 MÀN HÌNH CHÍNH`** với đầy đủ dữ liệu độ ẩm đất và các nút bật/tắt Quạt/Bơm độc lập.
* **Cơ chế Heartbeat & Giám sát sống/chết (Timeout 30s)**:
  * Node con gửi Heartbeat mỗi 3 giây một lần.
  * Web hiển thị chấm xanh nhấp nháy: `🟢 ĐANG HOẠT ĐỘNG (X giây trước)`.
  * Nếu Node con mất liên lạc quá **30 giây**, Web UI tự động chuyển sang `🔴 MẤT LIÊN LẠC` và khóa nút điều khiển để bảo vệ an toàn.

### 4.5. Khởi chạy IoT Gateway & Dashboard Local (T08, T09, T10)
1. Cấu hình access token trong file `gateway/config.yaml`.
2. Khởi chạy Gateway MQTT Bridge:
   ```bash
   python gateway/gateway_service.py
   ```
3. Khởi chạy Giao diện Web Dashboard (FastAPI, mặc định tại `http://localhost:8080`):
   ```bash
   python gateway/web_app.py
   ```

### 4.6. Cấu hình CoreIOT (T11, T12, T13) & Đo đạc Chương 4
1. Đăng nhập vào [app.coreiot.io](https://app.coreiot.io), thiết lập `Greenhouse_Profile`, `Smart Greenhouse RuleChain`, `Notification Center` và `Smart Greenhouse Monitor & Control` Dashboard.
2. Chạy kịch bản đo đạc tự động phục vụ Chương 4 báo cáo:
   ```bash
   python tests/benchmark_tinyml.py
   python tests/latency_tester.py
   ```

---

## 5. Quy trình làm việc song song trên GitHub (2 người: Master & Slave)
Để **2 người code cùng lúc** mà hạn chế tối đa merge conflict khi push lên GitHub:

| Vai trò | Thư mục sở hữu | VS Code Workspace | Nhánh làm việc gợi ý |
| :--- | :--- | :--- | :--- |
| **Thành viên A (Master)** | `firmware/master_node/` | `firmware/master-node.code-workspace` | `feat/master-<tính-năng>` |
| **Thành viên B (Slave)** | `firmware/slave_node/` | `firmware/slave-node.code-workspace` | `feat/slave-<tính-năng>` |
| **Dùng chung (Contract)** | `firmware/shared/` | Cả 2 cùng tham chiếu | `feat/shared-protocol` *(merge vào `main` trước)* |

1. **Tạo nhánh riêng cho từng node** trước khi code:
   ```bash
   git checkout main && git pull origin main
   git checkout -b feat/master-pwm-control   # hoặc feat/slave-soil-sensor
   ```
2. **Không sửa chéo thư mục của người kia**: Do `master_node/` và `slave_node/` tách biệt hoàn toàn về source, hai nhánh hầu như **0% conflict** khi merge vào `main`.
3. **Khi cần sửa giao thức `firmware/shared/include/espnow_protocol.h`**: Chốt trước cấu trúc gói tin, merge 1 PR nhỏ vào `main` trước rồi cả 2 cùng `git pull origin main` để đồng bộ binary struct.

---

## 6. Tài liệu Bàn Giao Kỹ Thuật (Handover Guide)
Dành cho thành viên nhóm hoặc kỹ sư tiếp nhận dự án:  
👉 Xem tài liệu chi tiết: **[docs/HANDOVER.md](docs/HANDOVER.md)** (Kiến trúc FreeRTOS, Sơ đồ chân Pinout, Xử lý lỗi nạp/Serial, Cấu trúc bản tin ESP-NOW nhị phân).
