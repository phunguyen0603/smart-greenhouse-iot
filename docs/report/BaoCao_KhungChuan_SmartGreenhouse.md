# Khung chuẩn báo cáo bài tập lớn môn học Internet of Things (CO3037)

*(Tài liệu tóm tắt đồng bộ với bản báo cáo LaTeX hoàn chỉnh [main.pdf](main.pdf) và khung `BaoCaoMau_BaiTapLon_IoT.docx`)*

**Đề tài:** Hệ thống quan trắc và điều khiển nông nghiệp công nghệ cao (Smart Greenhouse) dựa trên TinyML, IoT Gateway và nền tảng CoreIOT  
**Giảng viên hướng dẫn:** TS. Lê Trọng Nhân (`trongnhanle@hcmut.edu.vn`)  
**Lớp:** L01, L02 *(Học kỳ HK261 -- Năm học 2025--2026)*

| STT | Họ và tên | MSSV | Lớp | Email |
| :-: | :--- | :-: | :-: | :--- |
| 1 | Nguyễn Hoàng Minh Phú | 2312655 | L02 | `phu.nguyenhoangminh@hcmut.edu.vn` |
| 2 | Lê Thanh Phong | 2312618 | L02 | `phong.le2701@hcmut.edu.vn` |
| 3 | Cao Quang Đôn | 2310752 | L01 | `caoquangddon5@gmail.com` |

---

## Thông tin nộp bài

| Hạng mục | Đường dẫn / Thông tin |
| :--- | :--- |
| **Kho mã nguồn GitHub** | https://github.com/phunguyen0603/smart-greenhouse-iot |
| **Báo cáo PDF hoàn chỉnh** | [docs/report/main.pdf](main.pdf) |
| **Video demo (thư mục Google Drive)** | https://drive.google.com/drive/folders/1Ux9WegBjPh6y4vEQRrVT6CqOSfVxE1wv |
| **Tệp video demo trực tiếp** | https://drive.google.com/file/d/1YvzFT9I-YzrU6-TagG-x5E0Qs-r3up7Y/view (`Assignment_IoT_Demo_SmartGreenhouse.mp4`, 383.2 MB) |
| **Dashboard CoreIOT (public link)** | https://app.coreiot.io/dashboard/67d278a0-e4bb-11f1-9e5a-0bef1c51c7aa?publicId=63a02680-cc86-11f1-93c2-abfd9e7a28d9 |
| **Sơ đồ kiến trúc & luồng (FigJam)** | https://www.figma.com/board/NO93jbouR3lLngWmrA8S16 |
| **Ngày nộp** | `15/12/2026` |

---

## Bảng phân công công việc

| STT | Họ và tên | MSSV | Công việc phụ trách | Đóng góp |
| :-: | :--- | :-: | :--- | :-: |
| 1 | Nguyễn Hoàng Minh Phú | 2312655 | Kiến trúc hybrid edge-cloud, PC IoT Gateway (`T08`, `T15`), Gateway AI 60 phút (`T09`), FastAPI local dashboard & event logging (`T10`, `N06`), cơ chế đơn chủ quyền, dashboard & RuleChain CoreIOT (`T11`, `T12`, `T13`), QA Chương 4 | `34%` |
| 2 | Lê Thanh Phong | 2312618 | Thiết kế & đấu nối phần cứng Master/Slave YoloUNO, cảm biến công nghiệp Modbus RS485 (`T02`), DHT20 I2C & LCD, cách ly cổng Grove, ESP-NOW (`T06`), webserver cục bộ AP + Captive Portal (`T07`), quay demo & tài liệu | `33%` |
| 3 | Cao Quang Đôn | 2310752 | Bộ dữ liệu 3,000 mẫu, huấn luyện Keras MLP không rò rỉ dữ liệu & xuất `model.h` (`T05`), suy luận TinyML trên ESP32-S3 (`T04`), ArduinoOTA (`T14`), trợ lý nông học Google Gemini LLM (`N01`) | `33%` |

---

## Bảng tự đánh giá các yếu tố công nghệ

### Bảng A. Các yếu tố công nghệ (tối đa 8.0 điểm)

| Mã | Yếu tố công nghệ | Điểm | Hiện thực | Mục báo cáo | Minh chứng |
| :-: | :--- | :-: | :-: | :-: | :--- |
| **T01** | Cảm biến sử dụng giao tiếp I2C trên Tasmota | 0.5 | Không | -- | Không sử dụng |
| **T02** | Cảm biến sử dụng giao tiếp Modbus RS485 | 1.0 | **Có** | Mục 3.1, 3.2.1 | `firmware/shared/lib/RS485Sensor/`, `picture/hw_rs485_sensor.jpg` |
| **T03** | Cảm biến sử dụng kết nối BLE với thiết bị khác | 1.5 | Không | -- | Không sử dụng (thay bằng ESP-NOW `T06`) |
| **T04** | Thông tin được nội suy từ AI (TinyML chạy trên thiết bị) | 1.0 | **Có** | Mục 3.5.3, 4.2 | `firmware/master_node/src/tinyml_task.cpp` |
| **T05** | Công cụ thu thập dữ liệu, huấn luyện và xuất mô hình TinyML | 1.0 | **Có** | Mục 3.5.1--3.5.2 | `ai_training/train_tinyml.py`, `model.h` (`3,164 B`) |
| **T06** | Giao tiếp không dây sử dụng ESP-NOW | 1.5 | **Có** | Mục 3.3 | `firmware/shared/include/espnow_protocol.h`, `firmware/slave_node/` |
| **T07** | Webserver trên thiết bị (hiển thị, điều khiển cục bộ) | 1.0 | **Có** | Mục 3.2.3 | `firmware/master_node/src/webserver_task.cpp` (`192.168.4.1`) |
| **T08** | IoT Gateway trên PC: tổng hợp, gửi CoreIOT, nhận lệnh RPC | 1.0 | **Có** | Mục 3.4 | `gateway/gateway_service.py` |
| **T09** | AI chạy trên IoT Gateway cục bộ để phân tích và dự báo | 1.0 | **Có** | Mục 3.5.3 | `gateway/gateway_ai.py` (60 phút, sốc nhiệt, đọng sương) |
| **T10** | Giao diện giám sát -- điều khiển trên IoT Gateway cục bộ | 1.0 | **Có** | Mục 3.4, 3.7.2 | `gateway/web_app.py` (`localhost:8080`) |
| **T11** | Template, thiết kế dashboard CoreIOT giám sát & điều khiển | 1.0 | **Có** | Mục 3.6.1 | `picture/demo_coreiot_dashboard.jpg` + public link |
| **T12** | RuleChain trên CoreIOT phát triển tính năng thông minh | 1.0 | **Có** | Mục 3.6.2 | `picture/demo_coreiot_rulechain.jpg` (`AUTO_CLOUD`) |
| **T13** | Gửi cảnh báo notification khi dữ liệu vượt ngưỡng | 0.5 | **Có** | Mục 3.6.2 | CoreIOT Notification Center & Telegram |
| **T14** | Cập nhật firmware OTA cho thiết bị | 2.0 | **Có** | Mục 3.6.3 | `firmware/master_node/src/ota_service.cpp` (ArduinoOTA) |
| **T15** | IoT Gateway trên CoreIOT đồng bộ với IoT Gateway cục bộ | 2.0 | **Có** | Mục 3.4, 4.2 | `gateway/gateway_service.py` (`v1/gateway/*`, SQLite WAL offline buffer) |

### Bảng B. Các tính năng nâng cao (tối đa 1.0 điểm)

| Mã | Tính năng nâng cao | Điểm | Hiện thực | Mục báo cáo | Minh chứng |
| :-: | :--- | :-: | :-: | :-: | :--- |
| **N01** | Trợ lý ảo -- LLM | 1.0 | **Có** | Mục 3.7.1 | `gateway/llm_assistant.py` (Google Gemini REST API) |
| **N06** | Dashboard thiết kế riêng, phát hiện và ghi nhận sự kiện | 1.0 | **Có** | Mục 3.7.2 | `gateway/web_app.py`, `gateway/greenhouse_db.py` (SQLite events + CSV) |
| **N07** | Tự triển khai (deploy) ThingsBoard trên máy cục bộ | 1.0 | Không | -- | Không sử dụng |

> **Tổng điểm tự đánh giá:** Công nghệ: **8.0 / 8.0** *(tổng hiện thực 14.0 điểm, lấy trần 8.0)* -- Nâng cao: **1.0 / 1.0** *(tổng hiện thực 2.0 điểm, lấy trần 1.0)* -- Báo cáo: **2.0 / 2.0** $\Rightarrow$ **10.0 / 10.0**.

---

## Tổng hợp kết quả đo đạc đồng bộ với Chương 4 (`main.pdf`)

1. **Quy mô mã nguồn và tài nguyên biên dịch (`pio run`):**
   - Toàn dự án: **54 tệp mã nguồn thực thi / 15,341 dòng mã** (`Firmware C++`: 33 tệp / 5,407 dòng; `PC Gateway & Web UI`: 13 tệp / 8,101 dòng; `ai_training & tests`: 8 tệp / 1,833 dòng).
   - `master_node (yolo_uno)`: **RAM 21.4%** (`70,136 / 327,680 B`), **Flash 34.7%** (`1,158,729 / 3,342,336 B`), Tensor Arena tĩnh `10 KB`.
   - `slave_node (yolo_uno)`: **RAM 13.7%** (`44,984 / 327,680 B`), **Flash 22.8%** (`762,345 / 3,342,336 B`).
   - `slave_node (esp32dev)`: **RAM 13.7%** (`44,848 / 327,680 B`), **Flash 60.9%** (`798,681 / 1,310,720 B`).
2. **Đánh giá TinyML (`tests/benchmark_tinyml.py` trên 600 mẫu kiểm thử độc lập phân tầng):**
   - **Accuracy:** **98.83%** (200/200/200 mẫu; không rò rỉ `StandardScaler`, hiệu chuẩn nhiễu DHT20).
   - **Ma trận nhầm lẫn:** `[[197, 1, 2], [2, 198, 0], [2, 0, 198]]` (0% nhầm lẫn chéo giữa `HEAT_STRESS_DRY` và `DISEASE_MOLD_RISK`).
   - **Precision / Recall / F1-Score:** `OPTIMAL` (`0.980 / 0.985 / 0.983`), `HEAT_STRESS_DRY` (`0.995 / 0.990 / 0.992`), `DISEASE_MOLD_RISK` (`0.990 / 0.990 / 0.990`), macro `0.988`.
   - **Kích thước FlatBuffer:** **3,164 B** (mục tiêu $< 4,096\,\text{B}$).
   - **Latency PC TFLite Interpreter:** trung bình **2.76 µs** (Min `1.40 µs`, Max `709.40 µs`).
3. **Kiểm thử tự động & Phương án A (Cloud-Centric Single Control Authority):**
   - `python tests/test_greenhouse_os.py`: **7/7 PASSED** (xác nhận `MANUAL` $\leftrightarrow$ `AUTO_CLOUD`, chặn RPC nguồn RuleChain khi ở chế độ thủ công, không có vòng lặp tự động cục bộ trên Gateway).
   - `python tests/test_web_dashboard.py`: **PASSED**.
   - `python tests/test_tinyml_scenarios.py`: **3/3 kịch bản đạt 100.0% độ tin cậy**.
   - `node --check gateway/web/app.js`: **EXIT 0**.
