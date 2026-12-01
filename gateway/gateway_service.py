"""
IoT Gateway Core Service (T08 & T15) + Event Detection Feed (N06)
Bridges ESP32-S3 (YoloUNO) Node with CoreIOT Cloud Platform & Local Custom Dashboard.
- Ingests telemetry via USB Serial (or smooth simulated fallback when hardware is absent)
- Integrates Gateway Local AI (T09)
- Supports Direct Device Mode (T08: v1/devices/me/*) and Gateway Sync Mode (T15: v1/gateway/*)
- Built-in SQLite Offline Buffer & Event Recording (greenhouse_db.py)
- Listens to both CoreIOT RPC commands and Local Custom Dashboard command queue
"""

import sys
import os
import time
import json
import math
import random
import threading
import yaml
import paho.mqtt.client as mqtt

try:
    import serial
    import serial.tools.list_ports
except ImportError:
    serial = None

# Add current directory to path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.append(BASE_DIR)
from gateway_ai import GreenhouseGatewayAI
from greenhouse_db import GreenhouseStore

# Load Configuration
CONFIG_PATH = os.path.join(BASE_DIR, "config.yaml")
with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    CONFIG = yaml.safe_load(f)

BROKER = CONFIG["coreiot"]["broker"]
PORT = CONFIG["coreiot"]["port"]
ACCESS_TOKEN = CONFIG["coreiot"]["access_token"]

GW_SYNC_CFG = CONFIG.get("gateway_sync", {})
GATEWAY_SYNC_ENABLED = bool(GW_SYNC_CFG.get("enabled", False))
SUB_DEVICE_NAME = GW_SYNC_CFG.get("sub_device_name", "YoloUNO_Node1")
MASTER_NODE_ID = "MASTER-ZONE-A"
BUFFER_DB_PATH = os.path.join(BASE_DIR, GW_SYNC_CFG.get("offline_buffer_db", "gateway_buffer.db"))

AI_CFG = CONFIG.get("ai", {})
TEMP_HIGH = float(AI_CFG.get("temp_high_threshold", 33.0))
HUMI_HIGH = float(AI_CFG.get("humi_high_threshold", 88.0))
HUMI_LOW = float(AI_CFG.get("humi_low_threshold", 45.0))
VPD_HIGH = float(AI_CFG.get("vpd_high_threshold", 1.8))
VPD_LOW = float(AI_CFG.get("vpd_low_threshold", 0.45))
REQUIRE_HARDWARE = bool(CONFIG.get("serial", {}).get("require_hardware", False))

# Initialize Shared Store & Gateway AI
store = GreenhouseStore(BUFFER_DB_PATH)
gateway_ai = GreenhouseGatewayAI()

# Global States
is_connected = False
was_disconnected = False
serial_ready_data = False
serial_lock = threading.Lock()
serial_conn = None
latest_slaves_info = []
active_irrigation_shutoffs = {}  # target_mac -> {"stop_ts": float, "rule_name": str}
last_climate_auto_ts = {}        # target_key -> float unix seconds

# Track active alert flags to record clean state-transition events without duplicate spam
active_alerts = {
    "heat_stress": False,
    "mold_risk": False,
    "thermal_shock": False,
    "dew_risk": False,
}

actuator_state = {
    "fan": False,
    "fan_speed": 0,
    "pump": False,
    "lcd": True,
    "light": True
}

latest_data = {
    "temp": 26.2,
    "humidity": 77.5,
    "delta_temp": 0.0,
    "delta_humi": 0.0,
    "vpd": 0.77,
    "soil": 0.0,
    "master_caps": 0,
    "ai_state": 0,
    "ai_state_str": "OPTIMAL",
    "ai_conf": 0.98,
    "infer_us": 2,
    "slaves": 0,
    "fan": False,
    "fan_speed": 0,
    "pump": False,
    "lcd": True,
    "light": True
}


# ================= OFFLINE SYNC & EVENT DETECTION =================
def flush_offline_buffer(client):
    rows = store.get_offline_packets()
    if not rows:
        return
    print(f"[Offline Sync] Phát hiện {len(rows)} gói tin offline. Đang đồng bộ bù lên CoreIOT...")
    synced = 0
    for row in rows:
        values = json.loads(row["values_json"])
        if GATEWAY_SYNC_ENABLED:
            payload = {row["device_name"]: [{"ts": row["ts_ms"], "values": values}]}
            topic = "v1/gateway/telemetry"
        else:
            payload = {"ts": row["ts_ms"], "values": values}
            topic = "v1/devices/me/telemetry"

        res = client.publish(topic, json.dumps(payload), qos=1)
        if res.rc == mqtt.MQTT_ERR_SUCCESS:
            store.delete_offline_packet(row["id"])
            synced += 1
        else:
            break
    print(f"[Offline Sync] Đã đồng bộ bù thành công {synced}/{len(rows)} gói tin!")
    if synced > 0:
        store.record_event(
            SUB_DEVICE_NAME, MASTER_NODE_ID, "OFFLINE_SYNC_OK", "INFO",
            f"Đồng bộ bù thành công {synced}/{len(rows)} gói tin từ SQLite lên CoreIOT.",
            {"synced": synced, "total": len(rows)},
        )


def detect_and_record_events(telemetry):
    t = telemetry["temperature"]
    h = telemetry["humidity"]
    vpd = telemetry["vpd"]
    ai_state = telemetry["tinyml_state"]
    if t < 5.0 or h < 5.0:
        return
    snap = {"temperature": t, "humidity": h, "vpd": vpd, "ai_state": telemetry["tinyml_state_str"]}

    heat_now = (t > TEMP_HIGH) or (ai_state == 1 and (t > TEMP_HIGH or h < HUMI_LOW or vpd > VPD_HIGH))
    mold_now = (ai_state == 2) or (h > HUMI_HIGH) or (vpd < VPD_LOW)
    shock_now = bool(telemetry.get("thermal_shock_risk", False))
    dew_now = bool(telemetry.get("dew_risk", False))

    if heat_now and not active_alerts["heat_stress"]:
        if t > TEMP_HIGH:
            desc = f"Phát hiện quá nhiệt (T={t:.1f}°C > {TEMP_HIGH}°C, VPD={vpd:.2f} kPa)."
        else:
            desc = f"Phát hiện khô hạn cục bộ (H={h:.1f}% < {HUMI_LOW}%, VPD={vpd:.2f} kPa)."
        store.record_event(
            SUB_DEVICE_NAME, MASTER_NODE_ID, "HEAT_STRESS", "CRITICAL" if t > TEMP_HIGH + 2.0 else "WARNING",
            desc, snap
        )
    if mold_now and not active_alerts["mold_risk"]:
        store.record_event(
            SUB_DEVICE_NAME, MASTER_NODE_ID, "MOLD_RISK", "CRITICAL" if h > 92.0 else "WARNING",
            f"Phát hiện nguy cơ nấm mốc / quá ẩm (H={h:.1f}% > {HUMI_HIGH}%, VPD={vpd:.2f} kPa).", snap
        )
    if shock_now and not active_alerts["thermal_shock"]:
        store.record_event(
            SUB_DEVICE_NAME, MASTER_NODE_ID, "THERMAL_SHOCK", "CRITICAL",
            f"AI dự báo tốc độ biến thiên nhiệt nhanh ({telemetry['temp_rate_per_min']} °C/phút).", snap
        )
    if dew_now and not active_alerts["dew_risk"]:
        store.record_event(
            SUB_DEVICE_NAME, MASTER_NODE_ID, "DEW_RISK", "WARNING",
            f"Cảnh báo nguy cơ đọng sương bề mặt lá (H={h:.1f}%).", snap
        )

    was_alerting = any(active_alerts.values())
    active_alerts["heat_stress"] = heat_now
    active_alerts["mold_risk"] = mold_now
    active_alerts["thermal_shock"] = shock_now
    active_alerts["dew_risk"] = dew_now

    if was_alerting and not any(active_alerts.values()):
        store.record_event(
            SUB_DEVICE_NAME, MASTER_NODE_ID, "RETURN_TO_OPTIMAL", "INFO",
            f"Vi khí hậu đã trở lại vùng an toàn (T={t:.1f}°C, H={h:.1f}%, VPD={vpd:.2f} kPa).", snap
        )


# ================= SERIAL & RPC HELPERS =================
def parse_bool_param(params):
    if isinstance(params, bool):
        return params
    if isinstance(params, str):
        return params.strip().lower() in ("true", "1", "on", "yes")
    return bool(params)


def send_serial_command(cmd_str):
    global serial_conn
    with serial_lock:
        if serial_conn and serial_conn.is_open:
            try:
                serial_conn.write((cmd_str + "\n").encode())
                print(f"[Gateway Serial] Sent command to ESP32: {cmd_str}")
                return True
            except Exception as e:
                print(f"[Gateway Serial] Error sending command: {e}")
                return False
    return False


def _serial_is_open():
    with serial_lock:
        return bool(serial_conn and serial_conn.is_open)


def handle_rpc_command(method, params, source="CoreIOT RPC", target_node=None, cmd_id=None):
    method_upper = (method or "").upper()
    node = target_node or SUB_DEVICE_NAME

    if method_upper == "SLAVE_CMD" and isinstance(params, dict):
        mac = str(params.get("mac", "")).strip()
        target = str(params.get("target", "fan")).strip().lower()
        raw_state = params.get("state", False)
        if target == "fan" and isinstance(raw_state, (int, float)) and not isinstance(raw_state, bool):
            state_val = max(0, min(100, int(raw_state)))
        else:
            state_val = 1 if parse_bool_param(raw_state) else 0
        if mac and target in ("fan", "pump", "lcd"):
            sent_ok = send_serial_command(f"SLAVE_CMD|{mac}|{target}|{state_val}")
            if not sent_ok:
                if cmd_id is not None:
                    store.mark_command_status(cmd_id, "FAILED", "USB Serial disconnected — Slave unreachable")
                store.record_event(mac, MASTER_NODE_ID, "COMMAND_FAILED", "WARNING", f"[{source}] Không gửi được lệnh {target.upper()}={state_val} tới {mac}: Mất kết nối USB Serial Master.")
                return {"error": "USB Serial disconnected"}
            store.record_event(mac, MASTER_NODE_ID, "SLAVE_RPC", "INFO", f"[{source}] Đã gửi tới Slave {mac}: {target.upper()} -> {state_val}")
            print(f"[Gateway Slave RPC] >>> {mac} {target.upper()}={state_val} ({source})")
            return state_val
        if cmd_id is not None:
            store.mark_command_status(cmd_id, "FAILED", "Invalid SLAVE_CMD parameters")
        return {"error": "Invalid SLAVE_CMD params"}

    if "GET" in method_upper and "FAN" in method_upper:
        return actuator_state["fan"]
    if "GET" in method_upper and "PUMP" in method_upper:
        return actuator_state["pump"]
    if "GET" in method_upper and ("LIGHT" in method_upper or "LED" in method_upper):
        return actuator_state["light"]

    def _dispatch_master_actuator(serial_cmd, key, new_val, label):
        sent_ok = send_serial_command(serial_cmd)
        if sent_ok:
            store.record_event(node, MASTER_NODE_ID, "ACTUATOR_RPC", "INFO", f"[{source}] Đã gửi {label} -> {'ON' if new_val else 'OFF'}")
            print(f"[Gateway RPC] >>> {label} -> {'ON' if new_val else 'OFF'} ({source})")
            return new_val
        if not REQUIRE_HARDWARE:
            actuator_state[key] = new_val
            store.update_node_actuators(node, **{key: new_val})
            if cmd_id is not None:
                store.mark_command_status(cmd_id, "CONFIRMED", "Applied in Simulation Mode")
            store.record_event(node, MASTER_NODE_ID, "ACTUATOR_RPC", "INFO", f"[{source} | Simulation] {label} -> {'ON' if new_val else 'OFF'}")
            return new_val
        if cmd_id is not None:
            store.mark_command_status(cmd_id, "FAILED", "USB Serial disconnected — hardware unreachable")
        store.record_event(node, MASTER_NODE_ID, "COMMAND_FAILED", "WARNING", f"[{source}] Thất bại khi điều khiển {label}: Mất kết nối USB Serial Master.")
        return {"error": "USB Serial disconnected"}

    if "SET" in method_upper and "FAN" in method_upper:
        if isinstance(params, (int, float)) and not isinstance(params, bool):
            spd = max(0, min(100, int(params)))
            if spd == 1:
                spd = 100
            serial_cmd = f"FAN_PWM|{spd}"
            return _dispatch_master_actuator(serial_cmd, "fan", spd > 0, f"Quạt thông gió ({spd}%)")
        new_val = parse_bool_param(params)
        return _dispatch_master_actuator("FAN_ON" if new_val else "FAN_OFF", "fan", new_val, "Quạt thông gió")

    if "SET" in method_upper and "PUMP" in method_upper:
        new_val = parse_bool_param(params)
        return _dispatch_master_actuator("PUMP_ON" if new_val else "PUMP_OFF", "pump", new_val, "Máy bơm tưới")

    if "SET" in method_upper and "LCD" in method_upper:
        new_val = parse_bool_param(params)
        return _dispatch_master_actuator("LCD_ON" if new_val else "LCD_OFF", "lcd", new_val, "Đèn nền LCD")

    if "SET" in method_upper and ("LIGHT" in method_upper or "LED" in method_upper):
        new_val = parse_bool_param(params)
        return _dispatch_master_actuator("LED_ON" if new_val else "LED_OFF", "light", new_val, "Đèn quang hợp")

    if cmd_id is not None:
        store.mark_command_status(cmd_id, "FAILED", f"Unknown method: {method}")
    return {"error": f"Unknown method: {method}"}


def init_serial(quiet=False):
    global serial_conn
    if serial is None:
        if not quiet:
            print("[Gateway Serial] pyserial chưa được cài.")
        return False

    ser_cfg = CONFIG.get("serial", {})
    port = ser_cfg.get("port", "AUTO")
    baud = ser_cfg.get("baudrate", 115200)
    timeout = ser_cfg.get("timeout", 1.0)
    auto_detect = bool(ser_cfg.get("auto_detect", False))

    def _is_bluetooth_port(port_info) -> bool:
        desc = (port_info.description or "").upper()
        hwid = (port_info.hwid or "").upper()
        return "BLUETOOTH" in desc or "BTHENUM" in hwid

    def _is_usb_esp_port(port_info) -> bool:
        if _is_bluetooth_port(port_info):
            return False
        desc = (port_info.description or "").upper()
        hwid = (port_info.hwid or "").upper()
        return (
            "VID:PID=303A" in hwid
            or "USB" in hwid
            or any(k in desc for k in ["USB", "UART", "CP210", "CH340", "ESP32", "JTAG"])
        )

    # Check if configured port is actually a Bluetooth virtual COM port
    ports_now = list(serial.tools.list_ports.comports())
    configured_info = next((p for p in ports_now if p.device.upper() == str(port).upper()), None)
    skip_configured = (str(port).upper() == "AUTO") or (
        auto_detect and configured_info is not None and _is_bluetooth_port(configured_info)
    )

    if not skip_configured:
        try:
            serial_conn = serial.Serial(port, baud, timeout=timeout)
            print(f"[Gateway Serial] Connected to ESP32 on {port} ({baud} baud).")
            return True
        except Exception as e:
            last_err = e
    else:
        last_err = f"{port} is Bluetooth/AUTO"

    if auto_detect or str(port).upper() == "AUTO":
        # Prefer Espressif native USB (VID:PID=303A) first, then other USB-UART bridges
        candidates = sorted(
            [p for p in ports_now if _is_usb_esp_port(p)],
            key=lambda p: 0 if "VID:PID=303A" in (p.hwid or "").upper() else 1,
        )
        for p in candidates:
            try:
                serial_conn = serial.Serial(p.device, baud, timeout=timeout)
                print(f"[Gateway Serial] Auto-detected ESP32 on {p.device} ({p.description}).")
                return True
            except Exception:
                pass
    if not quiet:
        mode_msg = "Đang chờ cắm mạch thật..." if REQUIRE_HARDWARE else "Đang chạy chế độ giả lập (Simulation Mode)."
        print(f"[Gateway Serial] Chưa thấy mạch ở {port} ({last_err}). {mode_msg}")
    serial_conn = None
    return False


def serial_reader_loop():
    global serial_conn, serial_ready_data, latest_slaves_info
    last_invalid_warn_ts = 0.0
    while True:
        if serial_conn is None or not serial_conn.is_open:
            serial_ready_data = False
            if init_serial(quiet=True):
                continue
            time.sleep(2)
            continue

        try:
            if serial_conn.in_waiting > 0:
                line = serial_conn.readline().decode("utf-8", errors="ignore").strip()
                if line.startswith("{") and line.endswith("}"):
                    pkt = json.loads(line)
                    m_caps = int(pkt.get("master_caps", 1))
                    has_dht = (m_caps & 1) != 0
                    t_val = float(pkt.get("temp", 0.0))
                    h_val = float(pkt.get("humidity", 0.0))
                    if has_dht and (t_val < 5.0 or h_val < 5.0):
                        now_ts = time.time()
                        if now_ts - last_invalid_warn_ts >= 5.0:
                            last_invalid_warn_ts = now_ts
                            print("[Gateway Serial] Cảm biến DHT20 trên Master Node đang báo 0.0 (kiểm tra dây cắm I2C SDA=11, SCL=12)...")
                        continue

                    for k in ("temp", "humidity", "delta_temp", "delta_humi", "vpd", "soil", "master_caps", "ai_state", "ai_state_str", "ai_conf", "infer_us", "slaves", "fan_speed"):
                        if k in pkt:
                            latest_data[k] = pkt[k]
                    for act in ("fan", "pump", "lcd", "light"):
                        if act in pkt:
                            actuator_state[act] = bool(pkt[act])
                    if "fan_speed" in pkt:
                        actuator_state["fan_speed"] = int(pkt["fan_speed"])
                    if "slaves_info" in pkt and isinstance(pkt["slaves_info"], list):
                        latest_slaves_info = pkt["slaves_info"]
                        store.sync_espnow_slaves(latest_slaves_info)
                    store.reconcile_commands(actuator_state, latest_slaves_info)
                    if not serial_ready_data:
                        serial_ready_data = True
                        print(f"[Gateway Serial] Đã nhận gói tin thật đầu tiên từ YoloUNO: T={latest_data['temp']}C, H={latest_data['humidity']}%")
        except Exception as e:
            print(f"[Gateway Serial] Mất kết nối Serial ({e}), đang thử kết nối lại...")
            try:
                serial_conn.close()
            except Exception:
                pass
            serial_conn = None
            serial_ready_data = False
            time.sleep(2)
        time.sleep(0.05)


# ================= MQTT CALLBACKS =================
def on_connect(client, userdata, flags, reason_code, properties=None):
    global is_connected, was_disconnected
    if reason_code == 0:
        is_connected = True
        mode_str = "GATEWAY SYNC (T15)" if GATEWAY_SYNC_ENABLED else "DIRECT DEVICE (T08)"
        print(f"[Gateway] Connected to CoreIOT ({BROKER}:{PORT}) | Mode: {mode_str}")

        if was_disconnected:
            was_disconnected = False
        else:
            store.record_event(SUB_DEVICE_NAME, MASTER_NODE_ID, "GATEWAY_ONLINE", "INFO", f"Gateway kết nối CoreIOT thành công ({mode_str}).")

        if GATEWAY_SYNC_ENABLED:
            connect_payload = {"device": SUB_DEVICE_NAME, "type": "Greenhouse_Profile"}
            client.publish("v1/gateway/connect", json.dumps(connect_payload), qos=1)
            client.subscribe("v1/gateway/rpc")
            print(f"[Gateway T15] Auto-provisioned & subscribed RPC for sub-device: {SUB_DEVICE_NAME}")
        else:
            client.subscribe("v1/devices/me/rpc/request/+")
            print("[Gateway] Subscribed to CoreIOT RPC requests (v1/devices/me/rpc/request/+).")

        flush_offline_buffer(client)
    else:
        is_connected = False
        print(f"[Gateway] Connection failed with code: {reason_code}")


def on_disconnect(client, userdata, disconnect_flags, reason_code, properties=None):
    global is_connected, was_disconnected
    is_connected = False
    if not was_disconnected:
        was_disconnected = True
        store.record_event(SUB_DEVICE_NAME, MASTER_NODE_ID, "NETWORK_OFFLINE", "WARNING", "Mất kết nối CoreIOT! Kích hoạt lưu đệm SQLite Offline Buffer.")
    print("[Gateway] Mất kết nối CoreIOT! Kích hoạt chế độ lưu đệm Offline...")


def on_message(client, userdata, msg):
    try:
        req = json.loads(msg.payload)
    except json.JSONDecodeError:
        print("[Gateway] Invalid RPC JSON payload:", msg.payload)
        return

    if msg.topic == "v1/gateway/rpc":
        device = req.get("device", SUB_DEVICE_NAME)
        data = req.get("data", {})
        request_id = data.get("id")
        method = data.get("method", "")
        params = data.get("params")
        print(f"[Gateway T15 RPC] Device: {device} | ID: {request_id} | Method: {method} | Params: {params}")

        result = handle_rpc_command(method, params, source="CoreIOT T15 RPC", target_node=device)
        resp_payload = {"device": device, "id": request_id, "data": result}
        client.publish("v1/gateway/rpc", json.dumps(resp_payload), qos=1)
    else:
        request_id = msg.topic.split("/")[-1]
        method = req.get("method", "")
        params = req.get("params")
        print(f"[Gateway RPC] Request ID: {request_id} | Method: {method} | Params: {params}")

        result = handle_rpc_command(method, params, source="CoreIOT RPC", target_node=SUB_DEVICE_NAME)
        resp_topic = f"v1/devices/me/rpc/response/{request_id}"
        client.publish(resp_topic, json.dumps(result), qos=1)


def calc_vpd(temp_c, humi_pct):
    svp = 0.61078 * math.exp((17.27 * temp_c) / (temp_c + 237.3))
    return svp * (1.0 - humi_pct / 100.0)


def process_local_commands():
    pending = store.pop_pending_commands()
    for cmd in pending:
        params = json.loads(cmd["params_json"])
        handle_rpc_command(
            cmd["method"],
            params,
            source="GREENHOUSE OS",
            target_node=cmd["node_id"],
            cmd_id=cmd["id"],
        )


def get_control_mode() -> str:
    mode = store.get_preference("control_mode", "MANUAL")
    return str(mode or "MANUAL").strip().upper()


def evaluate_irrigation_automation():
    now_s = time.time()
    now_ms = int(now_s * 1000)

    # 1. Handle scheduled shutoffs when duration expires (always active for safety)
    for target_mac, info in list(active_irrigation_shutoffs.items()):
        if now_s >= info["stop_ts"]:
            if target_mac == "MASTER":
                handle_rpc_command("setStatePUMP", False, source="Auto Irrigation Timer", target_node=SUB_DEVICE_NAME)
            else:
                handle_rpc_command("SLAVE_CMD", {"mac": target_mac, "target": "pump", "state": 0}, source="Auto Irrigation Timer", target_node=target_mac)
            active_irrigation_shutoffs.pop(target_mac, None)

    # 2. Evaluate enabled irrigation rules only when control_mode == AUTO
    if get_control_mode() != "AUTO" or not _serial_is_open():
        return
    rules = store.get_irrigation_rules()
    slaves = {s["mac"]: s for s in store.get_espnow_slaves()}
    hhmm_now = time.strftime("%H:%M", time.localtime(now_s))

    for rule in rules:
        if not rule.get("enabled"):
            continue
        mac = rule["target_mac"]
        if mac in active_irrigation_shutoffs:
            continue
        cooldown_ms = int(rule.get("cooldown_min", 15)) * 60 * 1000
        if (now_ms - int(rule.get("last_triggered_ms", 0))) < cooldown_ms:
            continue

        if mac == "MASTER":
            m_caps = int(latest_data.get("master_caps", 0))
            has_pump = (m_caps & 8) != 0
            has_soil = (m_caps & 16) != 0
            soil_val = float(latest_data.get("soil", 0.0)) if has_soil else None
        else:
            slave = slaves.get(mac)
            if not slave or not slave.get("online"):
                continue
            caps = int(slave.get("caps_mask", 0))
            has_pump = (caps & 8) != 0
            has_soil = (caps & 16) != 0
            soil_val = float(slave.get("soil_moisture", 0.0)) if has_soil else None

        if not has_pump:
            continue

        trigger_reason = None
        if rule.get("auto_mode") and has_soil and soil_val is not None and soil_val < float(rule["moisture_threshold"]):
            trigger_reason = f"Soil moisture {soil_val:.1f}% < {rule['moisture_threshold']:.1f}%"
        elif rule.get("schedule_enabled") and rule.get("schedule_time") == hhmm_now:
            trigger_reason = f"Scheduled cycle at {hhmm_now}"

        if trigger_reason:
            dur = max(2, min(120, int(rule.get("duration_sec", 10))))
            if mac == "MASTER":
                res = handle_rpc_command("setStatePUMP", True, source="Auto Irrigation", target_node=SUB_DEVICE_NAME)
            else:
                res = handle_rpc_command("SLAVE_CMD", {"mac": mac, "target": "pump", "state": 1}, source="Auto Irrigation", target_node=mac)
            if not isinstance(res, dict):
                active_irrigation_shutoffs[mac] = {"stop_ts": now_s + dur, "rule_name": rule["name"]}
                store.mark_rule_triggered(rule["id"], now_ms)
                store.record_irrigation_log(
                    rule["name"], mac, trigger_reason, soil_val, dur, dur * 18.0, "EXECUTED"
                )


def evaluate_climate_automation():
    """Tự động điều khiển Quạt/Bơm theo trạng thái TinyML (HEAT_STRESS / MOLD_RISK / OPTIMAL) khi ở chế độ AUTO."""
    if get_control_mode() != "AUTO":
        return
    if not _serial_is_open() or not serial_ready_data:
        return

    now_s = time.time()
    ai_state = int(latest_data.get("ai_state", 0))
    if ai_state == 1:  # HEAT_STRESS_DRY
        target_fan_spd = 100
        target_pump = True
        reason = "TinyML HEAT_STRESS_DRY"
    elif ai_state == 2:  # DISEASE_MOLD_RISK
        target_fan_spd = 70
        target_pump = False
        reason = "TinyML DISEASE_MOLD_RISK"
    else:  # OPTIMAL
        target_fan_spd = 0
        target_pump = False
        reason = "TinyML OPTIMAL"

    cooldown_sec = 10.0

    # 1. Master Node
    m_caps = int(latest_data.get("master_caps", 0))
    if (m_caps & 4) != 0 and int(actuator_state.get("fan_speed", 0)) != target_fan_spd:
        if (now_s - last_climate_auto_ts.get("MASTER_FAN", 0.0)) >= cooldown_sec:
            handle_rpc_command("setStateFAN", target_fan_spd, source=f"AUTO ({reason})", target_node=SUB_DEVICE_NAME)
            last_climate_auto_ts["MASTER_FAN"] = now_s

    if (m_caps & 8) != 0 and "MASTER" not in active_irrigation_shutoffs and bool(actuator_state.get("pump", False)) != target_pump:
        if (now_s - last_climate_auto_ts.get("MASTER_PUMP", 0.0)) >= cooldown_sec:
            handle_rpc_command("setStatePUMP", target_pump, source=f"AUTO ({reason})", target_node=SUB_DEVICE_NAME)
            last_climate_auto_ts["MASTER_PUMP"] = now_s

    # 2. Paired Online ESP-NOW Slaves
    for s in store.get_espnow_slaves():
        if not s.get("online"):
            continue
        mac = s["mac"]
        caps = int(s.get("caps_mask", 0))
        if (caps & 4) != 0 and int(s.get("fan_speed", 0)) != target_fan_spd:
            key_fan = f"{mac}_FAN"
            if (now_s - last_climate_auto_ts.get(key_fan, 0.0)) >= cooldown_sec:
                handle_rpc_command("SLAVE_CMD", {"mac": mac, "target": "fan", "state": target_fan_spd}, source=f"AUTO ({reason})", target_node=mac)
                last_climate_auto_ts[key_fan] = now_s
        if (caps & 8) != 0 and mac not in active_irrigation_shutoffs and bool(s.get("pump_state", False)) != target_pump:
            key_pump = f"{mac}_PUMP"
            if (now_s - last_climate_auto_ts.get(key_pump, 0.0)) >= cooldown_sec:
                handle_rpc_command("SLAVE_CMD", {"mac": mac, "target": "pump", "state": 1 if target_pump else 0}, source=f"AUTO ({reason})", target_node=mac)
                last_climate_auto_ts[key_pump] = now_s


def _publish_system_heartbeat():
    port_name = ""
    ser_ok = False
    with serial_lock:
        if serial_conn and serial_conn.is_open:
            ser_ok = True
            port_name = getattr(serial_conn, "port", "") or ""
    store.update_system_status(
        serial_connected=ser_ok,
        serial_ready=serial_ready_data,
        serial_port=port_name,
        mqtt_connected=is_connected,
        coreiot_broker=f"{BROKER}:{PORT}",
        coreiot_mode="GATEWAY_SYNC" if GATEWAY_SYNC_ENABLED else "DIRECT_DEVICE",
        require_hardware=REQUIRE_HARDWARE,
        master_caps=int(latest_data.get("master_caps", 0)),
        master_soil=float(latest_data.get("soil", 0.0)),
        master_fan_state=bool(actuator_state.get("fan", False)),
        master_fan_speed=int(actuator_state.get("fan_speed", 0)),
        master_pump_state=bool(actuator_state.get("pump", False)),
        master_lcd_state=bool(actuator_state.get("lcd", True)),
        master_light_state=bool(actuator_state.get("light", True)),
    )
    store.reconcile_commands(actuator_state, latest_slaves_info)


def run_gateway():
    init_serial()
    threading.Thread(target=serial_reader_loop, daemon=True).start()

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.username_pw_set(ACCESS_TOKEN)
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message

    try:
        client.connect_async(BROKER, PORT, 60)
        client.loop_start()
    except Exception as e:
        print(f"[Gateway] Error initiating MQTT connection: {e}")

    print("[Gateway] Gateway Service is running. Ingesting telemetry, Event Detection (N06) & Local AI...")

    step = 0
    while True:
        try:
            # 1. Execute any queued commands & automation loops, and update live heartbeat
            process_local_commands()
            evaluate_irrigation_automation()
            evaluate_climate_automation()
            _publish_system_heartbeat()

            # 2. Require real hardware if configured
            if REQUIRE_HARDWARE and not serial_ready_data:
                if step % 3 == 0:
                    print("[Gateway Serial] Đang chờ số liệu cảm biến thật từ YoloUNO (hãy cắm cáp USB-C truyền dữ liệu)...")
                step += 1
                time.sleep(2)
                continue

            # 3. Acquire sensor values (real USB Serial or smooth simulation)
            if not serial_ready_data:
                prev_t = latest_data["temp"]
                prev_h = latest_data["humidity"]
                target_t = 26.5 + 1.8 * math.sin(step * 0.08) + random.uniform(-0.03, 0.03)
                target_h = 77.5 - 3.5 * math.sin(step * 0.08) + random.uniform(-0.08, 0.08)
                t = round(prev_t * 0.85 + target_t * 0.15, 2)
                h = round(prev_h * 0.85 + target_h * 0.15, 2)

                latest_data["delta_temp"] = round(t - prev_t, 3)
                latest_data["delta_humi"] = round(h - prev_h, 3)
                latest_data["temp"] = t
                latest_data["humidity"] = h
                latest_data["vpd"] = round(calc_vpd(t, h), 3)

                if t > TEMP_HIGH or h < HUMI_LOW or latest_data["vpd"] > VPD_HIGH:
                    latest_data["ai_state"] = 1
                    latest_data["ai_state_str"] = "HEAT_STRESS_DRY"
                elif h > HUMI_HIGH or latest_data["vpd"] < VPD_LOW:
                    latest_data["ai_state"] = 2
                    latest_data["ai_state_str"] = "DISEASE_MOLD_RISK"
                else:
                    latest_data["ai_state"] = 0
                    latest_data["ai_state_str"] = "OPTIMAL"
            else:
                t = latest_data["temp"]
                h = latest_data["humidity"]

            gateway_ai.add_reading(t, h)
            ai_insights = gateway_ai.analyze()

            telemetry = {
                "temperature": round(t, 2),
                "humidity": round(h, 2),
                "delta_temp": latest_data["delta_temp"],
                "delta_humi": latest_data["delta_humi"],
                "vpd": round(latest_data["vpd"], 3),
                "tinyml_state": latest_data["ai_state"],
                "tinyml_state_str": latest_data["ai_state_str"],
                "tinyml_confidence": latest_data["ai_conf"],
                "predicted_temp_60m": ai_insights["predicted_temp_60m"],
                "predicted_humi_60m": ai_insights["predicted_humi_60m"],
                "predicted_vpd_60m": ai_insights["predicted_vpd_60m"],
                "temp_rate_per_min": ai_insights["temp_rate_per_min"],
                "thermal_shock_risk": ai_insights["thermal_shock_risk"],
                "dew_risk": ai_insights["dew_risk"],
                "slaves": latest_data.get("slaves", 0),
                "fan_state": actuator_state["fan"],
                "pump_state": actuator_state["pump"],
                "light_state": actuator_state["light"]
            }
            if int(latest_data.get("master_caps", 0)) & 16:
                telemetry["soil_moisture"] = round(float(latest_data.get("soil", 0.0)), 1)

            ts_ms = int(time.time() * 1000)

            # 4. Record live telemetry & automated events locally for Custom Dashboard (T10 / N06)
            store.record_telemetry(SUB_DEVICE_NAME, ts_ms, telemetry)
            detect_and_record_events(telemetry)

            # 5. Publish to CoreIOT or save to offline buffer
            if is_connected:
                if GATEWAY_SYNC_ENABLED:
                    payload = {SUB_DEVICE_NAME: [{"ts": ts_ms, "values": telemetry}]}
                    client.publish("v1/gateway/telemetry", json.dumps(payload), qos=1)
                else:
                    client.publish("v1/devices/me/telemetry", json.dumps(telemetry), qos=1)

                src_tag = "REAL SENSOR" if serial_ready_data else "SIMULATION"
                if step % 5 == 0 or serial_ready_data:
                    print(f"[{src_tag} -> CoreIOT] T={t:.2f}C | H={h:.1f}% | VPD={latest_data['vpd']:.2f} | AI: {latest_data['ai_state_str']} | Slaves={latest_data.get('slaves', 0)}")
            else:
                buffered_count = store.save_offline_packet(SUB_DEVICE_NAME, ts_ms, telemetry)
                print(f"[Offline Buffer] Đã lưu SQLite (Tổng chờ đồng bộ: {buffered_count})")

            step += 1
            time.sleep(AI_CFG.get("sample_interval_sec", 2))
        except KeyboardInterrupt:
            print("\n[Gateway] Shutting down...")
            break
        except Exception as e:
            print(f"[Gateway] Loop error: {e}")
            time.sleep(2)

    client.loop_stop()
    client.disconnect()
    if serial_conn and serial_conn.is_open:
        serial_conn.close()


if __name__ == "__main__":
    run_gateway()
