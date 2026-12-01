## Mô tả thay đổi
- [ ] Master Node (`firmware/master_node/`)
- [ ] Slave Node (`firmware/slave_node/`)
- [ ] Shared Contract / Drivers (`firmware/shared/`)
- [ ] Gateway / AI / Tests / Docs

## Kiểm tra trước khi Merge
- [ ] `firmware/master_node` biên dịch thành công (`pio run -d firmware/master_node`)
- [ ] `firmware/slave_node` biên dịch thành công (`pio run -d firmware/slave_node -e yolo_uno` & `-e esp32dev`)
- [ ] Nếu có chỉnh sửa `firmware/shared/include/espnow_protocol.h`, đã thông báo cho thành viên phụ trách node còn lại
- [ ] Không commit token/API key thật (`gateway/config.yaml`, `.env`)
