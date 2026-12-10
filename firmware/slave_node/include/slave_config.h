#ifndef __SLAVE_CONFIG_H__
#define __SLAVE_CONFIG_H__

// Định danh Node con
#define SLAVE_DEVICE_ID         "Slave-Relay-01"
#define SLAVE_ROLE              "Actuator"

// Cấu hình chân (Hỗ trợ cả ESP32 DevKit thông dụng và YoloUNO)
#if defined(CONFIG_IDF_TARGET_ESP32S3)
  // Dành cho ESP32-S3 / YoloUNO (Cổng Grove tách biệt hoàn toàn, không chồng chéo)
  #define PIN_RELAY_FAN         6   // D3-D4 trên YoloUNO (GPIO 6 / 7)
  #define PIN_FAN_PAIR          7   // Chân ghép cặp trên cổng D3-D4
  #define PIN_RELAY_PUMP        8   // D5-D6 trên YoloUNO (GPIO 8 / 9 - Bơm 2 cổng USB)
  #define PIN_PUMP_PAIR         9   // Chân ghép cặp trên cổng D5-D6
  #define PIN_GROW_LIGHT        10  // D7 trên YoloUNO (GPIO 10 - Đèn RGB 4 LED NeoPixel)
  #define GROW_LIGHT_COUNT      4   // Số LED RGB trên module Grow Light
  #define PIN_BUTTON_PAIR       0   // Nút BOOT trên mạch
  #define PIN_STATUS_LED        48  // LED tích hợp trên YoloUNO
  #define PIN_SOIL_ANALOG       1   // Cảm biến độ ẩm đất (chân A0 / GPIO 1)
  #define PIN_I2C_SDA           11  // Bus I2C SDA cho DHT20 & LCD
  #define PIN_I2C_SCL           12  // Bus I2C SCL cho DHT20 & LCD
  #define PIN_RS485_TX          18  // D9 trên YoloUNO (ESP32-S3)
  #define PIN_RS485_RX          21  // D10 trên YoloUNO (ESP32-S3)
#else
  // Dành cho ESP32 DevKit / ESP32 NodeMCU thông thường
  #define PIN_RELAY_FAN         18  // Chân điều khiển Relay Quạt
  #define PIN_FAN_PAIR          0
  #define PIN_RELAY_PUMP        19  // Chân điều khiển Relay Máy bơm
  #define PIN_PUMP_PAIR         0
  #define PIN_GROW_LIGHT        23  // Chân điều khiển Đèn Grow Light RGB
  #define GROW_LIGHT_COUNT      4
  #define PIN_BUTTON_PAIR       0   // Nút BOOT trên ESP32 DevKit
  #define PIN_STATUS_LED        2   // LED báo trạng thái (có sẵn trên chân D2)
  #define PIN_SOIL_ANALOG       34  // Cảm biến độ ẩm đất (chân ADC GPIO 34)
  #define PIN_I2C_SDA           21  // Bus I2C SDA mặc định ESP32
  #define PIN_I2C_SCL           22  // Bus I2C SCL mặc định ESP32
  #define PIN_RS485_TX          17  // UART2 TX trên ESP32 DevKit
  #define PIN_RS485_RX          16  // UART2 RX trên ESP32 DevKit
#endif

// Module Quạt & USB Pump Switch (OhStem/Grove 4-pin như ảnh) kích mức CAO (1 = ON, 0 = OFF).
// Nếu bạn dùng module Relay kích mức THẤP (Active LOW), đổi thành true.
#define RELAY_ACTIVE_LOW        false

// Địa chỉ I2C mặc định của DHT20 và các dòng LCD1602 I2C phổ biến
#define DHT20_I2C_ADDR          0x38
#define LCD_I2C_ADDR_PRIMARY    0x21
#define LCD_I2C_ADDR_ALT1       0x27
#define LCD_I2C_ADDR_ALT2       0x3F

// Chu kỳ & thời gian chờ vận hành
#define HEARTBEAT_INTERVAL_MS   3000   // Gửi Heartbeat mỗi 3 giây
#define PAIR_REQ_INTERVAL_MS    1500   // Gửi PAIR_REQ mỗi 1.5 giây khi chưa ghép đôi
#define PAIR_RESET_HOLD_MS      3000   // Nhấn giữ nút BOOT 3 giây để hủy ghép đôi
#define FAILSAFE_TIMEOUT_MS     45000  // Ngắt tải an toàn nếu mất Master > 45 giây

#endif // __SLAVE_CONFIG_H__
