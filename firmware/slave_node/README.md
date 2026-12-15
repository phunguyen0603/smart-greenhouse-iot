# Firmware Node Chấp Hành & Cảm Biến Vệ Tinh (`firmware/slave_node`)

Thư mục này chứa toàn bộ mã nguồn Firmware dành cho **Slave Node** trong hệ thống Smart Greenhouse IoT (HK261).

> **Lưu ý làm việc song song:** Developer phụ trách **Slave Node** chỉ làm việc trong thư mục này. Contract giao thức ESP-NOW, board definition và driver dùng chung nằm tại [`../shared/`](../shared/README.md).

---

## 1. Kiến trúc Module
| Module | Vai trò |
| :--- | :--- |
| `include/slave_config.h` | Định danh Node, cấu hình chân GPIO (`yolo_uno`), chu kỳ Heartbeat & Failsafe |
| `src/hardware_manager.cpp` | Tự dò phần cứng Plug & Play (DHT20, LCD, Soil, Fan PWM, Pump 2 cổng, RS485) & điều khiển tải |
| `src/espnow_slave.cpp` | Giao tiếp ESP-NOW, quét kênh 1–13 khi `PAIR_REQ`, lưu Flash NVS (`slave_cfg`), gửi Heartbeat |
| `src/main.cpp` | Vòng lặp điều phối nút nhấn Reset Pair, Heartbeat 3s và Watchdog Failsafe 45s |
* **Chức năng chính**: Nhận lệnh không dây qua **ESP-NOW** từ Master Node để đóng/ngắt các mạch **Rơ-le (Quạt thông gió, Máy bơm tưới)** và đọc cảm biến phân khu riêng (độ ẩm đất).
* **Đặc tính kỹ thuật**:
  * **Dynamic Pairing (Cắm là xin kết nạp)**: Tự động gửi gói tin xin ghép đôi `MSG_PAIR_REQ` đến Master khi chưa ghép đôi.
  * **Cơ chế Phê duyệt an toàn (Manual Approval)**: Master chỉ cấp quyền khi người dùng bấm `[✅ CHẤP NHẬN KẾT NẠP]` trên Web Dashboard của Master.
  * **Lưu trữ vĩnh viễn (NVS Flash)**: Địa chỉ MAC của Master và Network ID được lưu vào bộ nhớ Flash của chip, khi cúp điện khởi động lại vẫn tự nhớ Master của mình mà không cần cấu hình lại.
  * **Heartbeat thời gian thực**: Cứ mỗi **3 giây**, Node con tự động bắn một nhịp tim `MSG_HEARTBEAT` kèm thông số độ ẩm đất về Master. Nếu Master mất liên lạc quá **30 giây**, Web UI sẽ báo `🔴 MẤT LIÊN LẠC`.
  * **Đổi Master dễ dàng**: Nhấn giữ nút **BOOT** trong 3 giây để xóa ghép đôi khỏi Flash và chuyển sang quét tìm Master mới.
  * **Bảo vệ an toàn (Failsafe Watchdog)**: Nếu mất tín hiệu Master quá 45 giây, Node con sẽ tự động ngắt tải (tắt bơm/quạt) để chống ngập úng hoặc cháy thiết bị.

---

## 2. Sơ đồ chân đấu nối phần cứng (Pinout)

Firmware chạy trên bo mạch **ESP32-S3 (YoloUNO)** với cấu hình cách ly cổng Grove:

| Thiết bị ngoại vi | Chân trên YoloUNO (`yolo_uno`) | Ghi chú |
| :--- | :--- | :--- |
| **Quạt thông gió (PWM)** | `GPIO 6` (cổng `D3--D4`, cặp `GPIO 7` giữ LOW) | `0%`/`100%` xuất DC thuần; `1--99%` xuất PWM |
| **Máy bơm tưới 5 V** | `GPIO 8` (cổng `D5--D6`, cặp `GPIO 9` giữ LOW) | Active HIGH (`RELAY_ACTIVE_LOW = false`) |
| **Đèn Grow Light 4-LED RGB** | `GPIO 10` (cổng `D7`) | NeoPixel WS2812B 4 LED |
| **Bus I2C (DHT20 / LCD)** | `SDA=11, SCL=12` | Tự nhận diện plug-and-play |
| **Modbus RTU RS485** | `TX=18 (D9), RX=21 (D10)` | Cảm biến nhiệt ẩm không khí / đất RS485 |
| **Nút Ghép đôi (Pair/Reset)** | `GPIO 0` (Nút BOOT) | Nhấn giữ 3s để hủy ghép đôi NVS |
| **LED báo trạng thái** | `GPIO 48` | Nháy nhanh: đang tìm Master; Nháy chậm: Online |
| **Cảm biến đất (Tùy chọn)** | `GPIO 1` (`A0`, ADC1) | Đọc độ ẩm đất gửi về Master |

---

## 3. Cách nạp code vào board

Mở Terminal và đứng tại thư mục dự án:

```bash
pio run -d ./firmware/slave_node -e yolo_uno -t upload
```

---

## 4. Quy trình Ghép đôi & Thử nghiệm thực tế

1. **Kết nối Web Dashboard của Master**:
   * Dùng điện thoại / laptop kết nối vào Wi-Fi **`SmartGreenhouse-AP`** (mạng mở, không cần mật khẩu).
   * Cơ chế **Captive Portal** sẽ tự động mở trang web điều khiển (hoặc truy cập `http://192.168.4.1`).
2. **Cắm nguồn Node con**:
   * Cắm điện board Node con.
   * Node con phát sóng xin kết nạp `MSG_PAIR_REQ`.
   * Trên Web Dashboard của Master, tab **`⚙️ CÀI ĐẶT & KẾT NẠP`** sẽ sáng huy hiệu cam báo có thiết bị xin kết nạp (`⚠️ Yêu Cầu Kết Nạp Chờ Duyệt: Slave-Relay-01`).
3. **Phê duyệt trên Web**:
   * Chuyển sang tab **`⚙️ CÀI ĐẶT & KẾT NẠP`** và bấm **`[✅ CHẤP NHẬN KẾT NẠP]`**.
   * Master sẽ lưu Node này vào bộ nhớ Flash vĩnh viễn và gửi gói tin xác nhận `MSG_PAIR_ACK`.
   * Chuyển lại tab **`📊 MÀN HÌNH CHÍNH`**, bạn sẽ thấy ngay thẻ điều khiển độc lập của `Slave-Relay-01` xuất hiện với chỉ số độ ẩm đất riêng và các nút bật/tắt Quạt, Bơm.
4. **Theo dõi nhịp tim sống / chết (Heartbeat)**:
   * Node con gửi Heartbeat mỗi 3 giây: Thẻ hiển thị `🟢 ĐANG HOẠT ĐỘNG (X giây trước)` kèm chấm xanh nhấp nháy.
   * Nếu rút điện Node con quá 30 giây: Web đổi sang `🔴 MẤT LIÊN LẠC`, viền chuyển sang nét đứt đỏ và các nút điều khiển tự động khóa an toàn.
5. **Hủy kết nạp / Đổi Master**:
   * Trên Web: Vào tab **`⚙️ CÀI ĐẶT & KẾT NẠP`** $\rightarrow$ Danh Sách Node Đã Lưu $\rightarrow$ Bấm **`[🗑️ Hủy kết nạp]`**.
   * Trên phần cứng Node con: Nhấn giữ nút **BOOT** trong 3 giây để xóa cấu hình Flash và sẵn sàng kết nối Master mới.
