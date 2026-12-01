# Firmware Shared Layer (`firmware/shared`)

Thư mục này chứa **contract giao tiếp và driver phần cứng dùng chung** giữa `firmware/master_node/` và `firmware/slave_node/`.

## Thành phần
- `include/espnow_protocol.h`: Định nghĩa duy nhất cho `struct_greenhouse_msg`, `MessageType`, bitmask `CAP_*`, `DEFAULT_NETWORK_ID`, `MASTER_NODE_ID`.
- `boards/yolo_uno.json`: File định nghĩa phần cứng board **YoloUNO (ESP32-S3)** cho PlatformIO (`boards_dir = ../shared/boards`).
- `lib/`: Thư viện driver phần cứng dùng chung (`DHT20`, `LCD`, `RS485Sensor`) được nạp qua `lib_extra_dirs = ../shared/lib`.

## Quy tắc tránh Git Conflict khi làm việc song song
1. **Người làm Master** chỉ chỉnh sửa trong `firmware/master_node/`.
2. **Người làm Slave** chỉ chỉnh sửa trong `firmware/slave_node/`.
3. **Không tự ý sửa `firmware/shared/` trên branch tính năng riêng** nếu chưa thống nhất với thành viên còn lại. Khi cần thêm trường vào `struct_greenhouse_msg` hoặc sửa driver trong `lib/`, hãy tạo một nhánh/PR riêng vào `main`, thông báo cho người kia `git pull` trước khi code tiếp.
