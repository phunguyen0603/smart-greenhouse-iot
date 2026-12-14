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
OFFLINE_FALLBACK_GRACE_SEC = float(GW_SYNC_CFG.get("offline_fallback_grace_sec", 15.0))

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
mqtt_client = None
mqtt_disconnected_since = None
_authority_lock = threading.RLock()
_last_control_authority = None
_last_synced_mode_tuple = None
serial_ready_data = False
serial_lock = threading.Lock()
_cmd_dispatch_lock = threading.Lock()
serial_conn = None
latest_slaves_info = []
active_irrigation_shutoffs = {}  # target_mac -> {"stop_ts": float, "rule_name": str}
last_climate_auto_ts = {}        # target_key -> float unix seconds

# Track per-zone AI predictors and alert state machines cleanly
gateway_ai_by_zone = {"ZONE_A": gateway_ai}
active_alerts_by_zone = {}
active_alerts = {
    "heat_stress": False,
    "mold_risk": False,
    "thermal_shock": False,
    "dew_risk": False,
}
provisioned_gw_devices = set()

actuator_state = {
    "fan": False,
    "fan_speed": 0,
    "pump": False,
    "lcd": True,
    "light": False
}

latest_data = {
    "temp": 26.2,
    "humidity": 77.5,
    "delta_temp": 0.0,
    "delta_humi": 0.0,
    "vpd": 0.77,
    "soil": 0.0,
    "lux": 0.0,
    "co2": 0.0,
    "master_caps": 0,
    "rs485": None,
    "active_source": "",
    "zone_ai_state": 0,
    "zone_ai_state_str": "OPTIMAL",
    "zone_states": {},
    "ai_state": 0,
    "ai_state_str": "OPTIMAL",
    "ai_conf": 0.98,
    "infer_us": 2,
    "slaves": 0,
    "fan": False,
    "fan_speed": 0,
    "pump": False,
    "lcd": True,
    "light": False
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


def detect_and_record_events(telemetry, zone_id="ZONE_A"):
    t = telemetry["temperature"]
    h = telemetry["humidity"]
    vpd = telemetry["vpd"]
    ai_state = telemetry["tinyml_state"]
    if t < 5.0 or h < 5.0:
        return
    flags = active_alerts_by_zone.setdefault(
        zone_id,
        {"heat_stress": False, "mold_risk": False, "thermal_shock": False, "dew_risk": False},
    )
    snap = {"zone_id": zone_id, "temperature": t, "humidity": h, "vpd": vpd, "ai_state": telemetry["tinyml_state_str"]}

    z_cfg = store.get_zone(zone_id) or {}
    th_t_high = float(z_cfg.get("temp_high", TEMP_HIGH))
    th_h_high = float(z_cfg.get("humi_high", HUMI_HIGH))
    th_h_low = float(z_cfg.get("humi_low", HUMI_LOW))
    th_v_high = float(z_cfg.get("vpd_high", VPD_HIGH))
    th_v_low = float(z_cfg.get("vpd_low", VPD_LOW))

    heat_now = (t > th_t_high) or (ai_state == 1 and (t > th_t_high or h < th_h_low or vpd > th_v_high))
    mold_now = (ai_state == 2) or (h > th_h_high) or (vpd < th_v_low)
    shock_now = bool(telemetry.get("thermal_shock_risk", False))
    dew_now = bool(telemetry.get("dew_risk", False))

    if heat_now and not flags["heat_stress"]:
        if t > th_t_high:
            desc = f"[{zone_id}] Phát hiện quá nhiệt (T={t:.1f}°C > {th_t_high}°C, VPD={vpd:.2f} kPa)."
        else:
            desc = f"[{zone_id}] Phát hiện khô hạn cục bộ (H={h:.1f}% < {th_h_low}%, VPD={vpd:.2f} kPa)."
        store.record_event(
            SUB_DEVICE_NAME, zone_id, "HEAT_STRESS", "CRITICAL" if t > th_t_high + 2.0 else "WARNING",
            desc, snap
        )
    if mold_now and not flags["mold_risk"]:
        store.record_event(
            SUB_DEVICE_NAME, zone_id, "MOLD_RISK", "CRITICAL" if h > 92.0 else "WARNING",
            f"[{zone_id}] Phát hiện nguy cơ nấm mốc / quá ẩm (H={h:.1f}% > {th_h_high}%, VPD={vpd:.2f} kPa).", snap
        )
    if shock_now and not flags["thermal_shock"]:
        store.record_event(
            SUB_DEVICE_NAME, zone_id, "THERMAL_SHOCK", "CRITICAL",
            f"[{zone_id}] AI dự báo tốc độ biến thiên nhiệt nhanh ({telemetry['temp_rate_per_min']} °C/phút).", snap
        )
    if dew_now and not flags["dew_risk"]:
        store.record_event(
            SUB_DEVICE_NAME, zone_id, "DEW_RISK", "WARNING",
            f"[{zone_id}] Cảnh báo nguy cơ đọng sương bề mặt lá (H={h:.1f}%).", snap
        )

    was_alerting = any(flags.values())
    flags["heat_stress"] = heat_now
    flags["mold_risk"] = mold_now
    flags["thermal_shock"] = shock_now
    flags["dew_risk"] = dew_now

    if was_alerting and not any(flags.values()):
        store.record_event(
            SUB_DEVICE_NAME, zone_id, "RETURN_TO_OPTIMAL", "INFO",
            f"[{zone_id}] Vi khí hậu đã trở lại vùng an toàn (T={t:.1f}°C, H={h:.1f}%, VPD={vpd:.2f} kPa).", snap
        )


# ================= SERIAL & RPC HELPERS =================
def parse_bool_param(params):
    if isinstance(params, bool):
        return params
    if isinstance(params, str):
        return params.strip().lower() in ("true", "1", "on", "yes")
    return bool(params)


def send_serial_command(cmd_str):
    global serial_conn, serial_ready_data
    with serial_lock:
        if serial_conn and serial_conn.is_open:
            try:
                serial_conn.write((cmd_str + "\n").encode())
                print(f"[Gateway Serial] Sent command to ESP32: {cmd_str}")
                return True
            except Exception as e:
                print(f"[Gateway Serial] Error sending command: {e}")
                is_ser_err = isinstance(e, OSError) or (serial is not None and isinstance(e, serial.SerialException))
                if is_ser_err:
                    try:
                        serial_conn.close()
                    except Exception:
                        pass
                    serial_conn = None
                    serial_ready_data = False
                return False
    return False


def _serial_is_open():
    with serial_lock:
        return bool(serial_conn and serial_conn.is_open)


def handle_rpc_command(method, params, source="CoreIOT RPC", target_node=None, cmd_id=None):
    method_upper = (method or "").upper()
    node = target_node or SUB_DEVICE_NAME

    # Defense-in-depth: ignore RuleChain-tagged auto RPCs when operator chose MANUAL
    if isinstance(params, dict) and str(params.get("source", "")).strip().lower() == "rulechain":
        if get_control_mode() != "AUTO":
            if cmd_id is not None:
                store.mark_command_status(cmd_id, "FAILED", "Ignored RuleChain RPC in MANUAL mode")
            return {"ignored": True, "reason": "control_mode is MANUAL"}
        if method_upper not in ("SLAVE_CMD", "MESH_CMD", "ENT_CMD") and ("value" in params or "state" in params):
            params = params.get("value", params.get("state"))

    if method_upper == "EMERGENCY_STOP":
        store.set_preference("control_mode", "MANUAL")
        ok_m = (
            send_serial_command("FAN_PWM|0")
            and send_serial_command("PUMP_OFF")
            and send_serial_command("LED_OFF")
            and send_serial_command("MESH_CMD|all_off|0")
        )
        if not ok_m and not REQUIRE_HARDWARE:
            actuator_state["fan"] = False
            actuator_state["fan_speed"] = 0
            actuator_state["pump"] = False
            actuator_state["light"] = False
        if cmd_id is not None:
            store.mark_command_status(cmd_id, "CONFIRMED" if (ok_m or not REQUIRE_HARDWARE) else "FAILED", "Emergency Stop dispatched")
        store.record_event("ALL_NODES", MASTER_NODE_ID, "EMERGENCY_STOP", "CRITICAL", f"[{source}] Emergency All-Actuators OFF triggered.")
        reconcile_control_authority(mqtt_client)
        _publish_system_heartbeat()
        return {"status": "stopped"}

    if method_upper in ("GETCONTROLMODE", "GET_CONTROL_MODE"):
        return get_control_mode()

    if method_upper in ("GETAUTOMODE", "GET_AUTO_MODE"):
        return get_control_mode() == "AUTO"

    if method_upper in ("SETCONTROLMODE", "SET_CONTROL_MODE", "SETAUTOMODE", "SET_AUTO_MODE"):
        raw_p = params.get("mode", params.get("value", params.get("state", params))) if isinstance(params, dict) else params
        if isinstance(raw_p, str) and raw_p.strip().upper() in ("AUTO", "MANUAL"):
            new_mode = raw_p.strip().upper()
            ret_val = new_mode
        else:
            is_auto_val = parse_bool_param(raw_p)
            new_mode = "AUTO" if is_auto_val else "MANUAL"
            ret_val = is_auto_val if (isinstance(raw_p, bool) or "AUTO" in method_upper) else new_mode
        if new_mode != get_control_mode():
            store.set_preference("control_mode", new_mode)
            store.record_event(
                SUB_DEVICE_NAME,
                MASTER_NODE_ID,
                "CONTROL_MODE_CHANGE",
                "INFO",
                f"[{source}] Chuyển chế độ vận hành sang {new_mode}.",
                {"control_mode": new_mode},
            )
        reconcile_control_authority(mqtt_client)
        _publish_system_heartbeat()
        if cmd_id is not None:
            store.mark_command_status(cmd_id, "CONFIRMED", f"Mode -> {new_mode}")
        return ret_val

    if method_upper == "MESH_CMD" and isinstance(params, dict):
        target = str(params.get("target", "fan")).strip().lower()
        raw_val = params.get("state", 0)
        val = max(0, min(100, int(raw_val))) if (target == "fan" and isinstance(raw_val, (int, float)) and not isinstance(raw_val, bool)) else (1 if parse_bool_param(raw_val) else 0)
        if target in ("fan", "pump", "light", "all_off"):
            sent_ok = send_serial_command(f"MESH_CMD|{target}|{val}")
            if not sent_ok:
                if cmd_id is not None:
                    store.mark_command_status(cmd_id, "FAILED", "USB Serial disconnected — Mesh unreachable")
                return {"error": "USB Serial disconnected"}
            if cmd_id is not None:
                store.mark_command_status(cmd_id, "CONFIRMED", f"Mesh {target} -> {val}")
            store.record_event("MESH_ALL", MASTER_NODE_ID, "SLAVE_RPC", "INFO", f"[{source}] Mesh Broadcast {target.upper()} -> {val}")
            return val

    if method_upper == "ENT_CMD" and isinstance(params, dict):
        mac = str(params.get("mac", "")).strip()
        etype = int(params.get("entity_type", 0))
        ch = int(params.get("channel", 0))
        val = float(params.get("value", 0.0))
        if mac and etype > 0:
            sent_ok = send_serial_command(f"ENT_CMD|{mac}|{etype}|{ch}|{val}")
            if cmd_id is not None:
                store.mark_command_status(cmd_id, "SENT" if sent_ok else "FAILED", "" if sent_ok else "USB Serial disconnected")
            return val if sent_ok else {"error": "USB Serial disconnected"}

    # Map CoreIOT Gateway Sync sub-device RPC ("Slave-84F0" / MAC) directly to SLAVE_CMD
    if method_upper != "SLAVE_CMD" and target_node and target_node not in (SUB_DEVICE_NAME, "Master", "Master-YoloUNO", "MASTER", "SYSTEM"):
        matched_slave = next(
            (s for s in store.get_espnow_slaves() if target_node in (s.get("device_id"), s.get("mac"))),
            None,
        )
        if matched_slave:
            t_mac = matched_slave["mac"]
            if "FAN" in method_upper:
                st_v = int(params) if (isinstance(params, (int, float)) and not isinstance(params, bool)) else (100 if parse_bool_param(params) else 0)
                return handle_rpc_command("SLAVE_CMD", {"mac": t_mac, "target": "fan", "state": st_v}, source=source, target_node=t_mac, cmd_id=cmd_id)
            if "PUMP" in method_upper:
                return handle_rpc_command("SLAVE_CMD", {"mac": t_mac, "target": "pump", "state": 1 if parse_bool_param(params) else 0}, source=source, target_node=t_mac, cmd_id=cmd_id)
            if "LCD" in method_upper:
                return handle_rpc_command("SLAVE_CMD", {"mac": t_mac, "target": "lcd", "state": 1 if parse_bool_param(params) else 0}, source=source, target_node=t_mac, cmd_id=cmd_id)
            if "LIGHT" in method_upper or "LED" in method_upper:
                return handle_rpc_command("SLAVE_CMD", {"mac": t_mac, "target": "light", "state": 1 if parse_bool_param(params) else 0}, source=source, target_node=t_mac, cmd_id=cmd_id)

    if method_upper == "SLAVE_CMD" and isinstance(params, dict):
        mac = str(params.get("mac", "")).strip()
        target = str(params.get("target", "fan")).strip().lower()
        raw_state = params.get("state", False)
        if target == "fan" and isinstance(raw_state, (int, float)) and not isinstance(raw_state, bool):
            state_val = max(0, min(100, int(raw_state)))
        else:
            state_val = 1 if parse_bool_param(raw_state) else 0
        if mac and target in ("fan", "pump", "lcd", "light"):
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


def _open_serial_port(device: str, baud: int, read_timeout: float):
    ser = serial.Serial()
    ser.port = device
    ser.baudrate = baud
    ser.timeout = min(0.1, float(read_timeout or 0.1))
    ser.write_timeout = 1.0
    ser.dtr = False
    ser.rts = False
    ser.open()
    return ser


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

    with serial_lock:
        if serial_conn is not None:
            try:
                if serial_conn.is_open:
                    serial_conn.close()
            except Exception:
                pass
            serial_conn = None

    # Check if configured port is actually a Bluetooth virtual COM port
    ports_now = list(serial.tools.list_ports.comports())
    configured_info = next((p for p in ports_now if p.device.upper() == str(port).upper()), None)
    skip_configured = (str(port).upper() == "AUTO") or (
        auto_detect and configured_info is not None and _is_bluetooth_port(configured_info)
    )

    if not skip_configured:
        try:
            opened = _open_serial_port(port, baud, timeout)
            with serial_lock:
                serial_conn = opened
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
                opened = _open_serial_port(p.device, baud, timeout)
                with serial_lock:
                    serial_conn = opened
                print(f"[Gateway Serial] Auto-detected ESP32 on {p.device} ({p.description}).")
                return True
            except Exception:
                pass
    if not quiet:
        mode_msg = "Đang chờ cắm mạch thật..." if REQUIRE_HARDWARE else "Đang chạy chế độ giả lập (Simulation Mode)."
        print(f"[Gateway Serial] Chưa thấy mạch ở {port} ({last_err}). {mode_msg}")
    with serial_lock:
        serial_conn = None
    return False


_last_invalid_dht_warn_ts = 0.0


def _process_serial_line(line: str) -> bool:
    global serial_ready_data, latest_slaves_info, _last_invalid_dht_warn_ts
    cleaned = (line or "").strip()
    if not (cleaned.startswith("{") and cleaned.endswith("}")):
        return False
    try:
        pkt = json.loads(cleaned)
    except (json.JSONDecodeError, ValueError, TypeError):
        return False
    if not isinstance(pkt, dict):
        return False

    try:
        m_caps = int(pkt.get("master_caps", 1))
        t_val = float(pkt.get("temp", 0.0))
        h_val = float(pkt.get("humidity", 0.0))
    except (ValueError, TypeError):
        return False

    has_dht = (m_caps & 1) != 0
    if has_dht and (t_val < 5.0 or h_val < 5.0):
        now_ts = time.time()
        if now_ts - _last_invalid_dht_warn_ts >= 5.0:
            _last_invalid_dht_warn_ts = now_ts
            print("[Gateway Serial] Cảm biến DHT20 trên Master Node đang báo 0.0 (kiểm tra dây cắm I2C SDA=11, SCL=12)...")
        return False

    for k in ("temp", "humidity", "delta_temp", "delta_humi", "vpd", "soil", "lux", "co2", "master_caps", "ai_state", "ai_state_str", "ai_conf", "infer_us", "slaves", "fan_speed"):
        if k in pkt:
            latest_data[k] = pkt[k]
    if (int(latest_data.get("master_caps", 0)) & 64) == 0:
        latest_data["lux"] = 0.0
    if (int(latest_data.get("master_caps", 0)) & 128) == 0:
        latest_data["co2"] = 0.0
    raw_rs = pkt.get("rs485")
    if isinstance(raw_rs, dict) and (raw_rs.get("detected", True) and int(raw_rs.get("type", 0) or 0) > 0):
        latest_data["rs485"] = raw_rs
    else:
        latest_data["rs485"] = None
    for act in ("fan", "pump", "lcd", "light"):
        if act in pkt:
            val = bool(pkt[act])
            actuator_state[act] = val
            latest_data[act] = val
    if "fan_speed" in pkt:
        spd = int(pkt["fan_speed"])
        actuator_state["fan_speed"] = spd
        latest_data["fan_speed"] = spd
    if "slaves_info" in pkt and isinstance(pkt["slaves_info"], list):
        latest_slaves_info = pkt["slaves_info"]
        try:
            store.sync_espnow_slaves(latest_slaves_info)
        except Exception as db_err:
            print(f"[Gateway Serial] Lỗi cập nhật SQLite slaves: {db_err}")
    if not serial_ready_data:
        serial_ready_data = True
        print(f"[Gateway Serial] Đã nhận gói tin thật từ YoloUNO: Master T={latest_data['temp']}C, H={latest_data['humidity']}%, Slaves={latest_data.get('slaves', 0)}")
    return True


def serial_reader_loop():
    global serial_conn, serial_ready_data
    rx_buf = ""
    while True:
        if not _serial_is_open():
            serial_ready_data = False
            rx_buf = ""
            if init_serial(quiet=True):
                continue
            time.sleep(2)
            continue

        raw_bytes = b""
        try:
            with serial_lock:
                if serial_conn and serial_conn.is_open:
                    n_wait = serial_conn.in_waiting
                    if n_wait > 0:
                        raw_bytes = serial_conn.read(n_wait)
        except Exception as e:
            is_ser_err = isinstance(e, OSError) or (serial is not None and isinstance(e, serial.SerialException))
            if not is_ser_err:
                print(f"[Gateway Serial] Lỗi đọc Serial: {e}")
                time.sleep(0.2)
                continue
            print(f"[Gateway Serial] Mất kết nối Serial ({e}), đang thử kết nối lại...")
            with serial_lock:
                try:
                    if serial_conn:
                        serial_conn.close()
                except Exception:
                    pass
                serial_conn = None
            serial_ready_data = False
            rx_buf = ""
            time.sleep(2)
            continue

        if raw_bytes:
            rx_buf += raw_bytes.decode("utf-8", errors="ignore")
            if len(rx_buf) > 32768:
                rx_buf = rx_buf[-16384:]
            drained_any = False
            while "\n" in rx_buf:
                raw_line, rx_buf = rx_buf.split("\n", 1)
                if _process_serial_line(raw_line):
                    drained_any = True
            if drained_any:
                try:
                    _publish_system_heartbeat()
                except Exception as hb_err:
                    print(f"[Gateway Serial] Lỗi cập nhật heartbeat: {hb_err}")

        time.sleep(0.01)


# ================= MQTT CALLBACKS =================
def on_connect(client, userdata, flags, reason_code, properties=None):
    global is_connected, was_disconnected, mqtt_disconnected_since, _last_synced_mode_tuple
    if reason_code == 0:
        is_connected = True
        mqtt_disconnected_since = None
        _last_synced_mode_tuple = None
        mode_str = "GATEWAY SYNC (T15)" if GATEWAY_SYNC_ENABLED else "DIRECT DEVICE (T08)"
        print(f"[Gateway] Connected to CoreIOT ({BROKER}:{PORT}) | Mode: {mode_str}")

        if was_disconnected:
            was_disconnected = False
        else:
            store.record_event(SUB_DEVICE_NAME, MASTER_NODE_ID, "GATEWAY_ONLINE", "INFO", f"Gateway kết nối CoreIOT thành công ({mode_str}).")

        if GATEWAY_SYNC_ENABLED:
            provisioned_gw_devices.clear()
            connect_payload = {"device": SUB_DEVICE_NAME, "type": "Greenhouse_Profile"}
            client.publish("v1/gateway/connect", json.dumps(connect_payload), qos=1)
            provisioned_gw_devices.add(SUB_DEVICE_NAME)
            client.subscribe("v1/gateway/rpc")
            client.subscribe("v1/gateway/attributes")
            print(f"[Gateway T15] Auto-provisioned & subscribed RPC/Attributes for sub-device: {SUB_DEVICE_NAME}")
        else:
            client.subscribe("v1/devices/me/rpc/request/+")
            client.subscribe("v1/devices/me/attributes")
            print("[Gateway] Subscribed to CoreIOT RPC & Shared Attributes.")

        flush_offline_buffer(client)
        reconcile_control_authority(client)
        _publish_system_heartbeat()
    else:
        is_connected = False
        print(f"[Gateway] Connection failed with code: {reason_code}")


def on_disconnect(client, userdata, disconnect_flags, reason_code, properties=None):
    global is_connected, was_disconnected, mqtt_disconnected_since
    is_connected = False
    if mqtt_disconnected_since is None:
        mqtt_disconnected_since = time.time()
    if not was_disconnected:
        was_disconnected = True
        store.record_event(SUB_DEVICE_NAME, MASTER_NODE_ID, "NETWORK_OFFLINE", "WARNING", "Mất kết nối CoreIOT! Kích hoạt lưu đệm SQLite Offline Buffer.")
    print("[Gateway] Mất kết nối CoreIOT! Kích hoạt chế độ lưu đệm Offline...")


def on_message(client, userdata, msg):
    try:
        req = json.loads(msg.payload)
    except json.JSONDecodeError:
        print("[Gateway] Invalid MQTT JSON payload:", msg.payload)
        return

    if msg.topic in ("v1/gateway/attributes", "v1/devices/me/attributes"):
        if not isinstance(req, dict):
            return
        if msg.topic == "v1/gateway/attributes":
            target_dev = str(req.get("device", "") or "").strip()
            if target_dev and target_dev not in (SUB_DEVICE_NAME, "Master-YoloUNO", "Master", "MASTER"):
                return
            data = req.get("data") if isinstance(req.get("data"), dict) else req
        else:
            data = req.get("shared") if isinstance(req.get("shared"), dict) else req
        if not isinstance(data, dict):
            return

        new_mode = None
        if "control_mode" in data:
            raw_val = data.get("control_mode")
            if isinstance(raw_val, bool):
                new_mode = "AUTO" if raw_val else "MANUAL"
            else:
                mode_cand = str(raw_val or "").strip().upper()
                if mode_cand in ("AUTO", "MANUAL"):
                    new_mode = mode_cand
        elif "auto_mode" in data:
            new_mode = "AUTO" if parse_bool_param(data.get("auto_mode")) else "MANUAL"

        if new_mode in ("AUTO", "MANUAL") and new_mode != get_control_mode():
            store.set_preference("control_mode", new_mode)
            store.record_event(
                SUB_DEVICE_NAME,
                MASTER_NODE_ID,
                "CONTROL_MODE_CHANGE",
                "INFO",
                f"[CoreIOT Shared Attributes] Chuyển chế độ vận hành sang {new_mode}.",
                {"control_mode": new_mode},
            )
            reconcile_control_authority(client)
            _publish_system_heartbeat()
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
    with _cmd_dispatch_lock:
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


def command_dispatch_loop():
    last_seen_mode_auth = None
    while True:
        try:
            process_local_commands()
            cur_tuple = (get_control_mode(), compute_control_authority())
            if cur_tuple != last_seen_mode_auth or (is_connected and cur_tuple != _last_synced_mode_tuple):
                reconcile_control_authority(mqtt_client)
                _publish_system_heartbeat()
                last_seen_mode_auth = cur_tuple
        except Exception as e:
            print(f"[Gateway CmdLoop] Error: {e}")
        time.sleep(0.05)


def get_control_mode() -> str:
    mode = store.get_preference("control_mode", "MANUAL")
    val = str(mode or "MANUAL").strip().upper()
    return val if val in ("AUTO", "MANUAL") else "MANUAL"


def compute_control_authority(now_s=None) -> str:
    """Single Control Authority arbiter: MANUAL | AUTO_CLOUD | AUTO_EDGE_FALLBACK."""
    if get_control_mode() != "AUTO":
        return "MANUAL"
    if is_connected:
        return "AUTO_CLOUD"
    now_val = time.time() if now_s is None else float(now_s)
    if mqtt_disconnected_since is not None and (now_val - float(mqtt_disconnected_since)) >= OFFLINE_FALLBACK_GRACE_SEC:
        return "AUTO_EDGE_FALLBACK"
    return "AUTO_CLOUD"


def publish_control_attributes(client=None, authority=None) -> bool:
    global _last_synced_mode_tuple
    c = client or mqtt_client
    if c is None or not is_connected:
        return False
    mode = get_control_mode()
    auth = authority or compute_control_authority()
    zone_a = store.get_zone("ZONE_A") or {}
    attrs = {
        "control_mode": mode,
        "control_authority": auth,
        "temp_high": float(zone_a.get("temp_high", TEMP_HIGH)),
        "temp_low": float(zone_a.get("temp_low", AI_CFG.get("temp_low_threshold", 18.0))),
        "humi_high": float(zone_a.get("humi_high", HUMI_HIGH)),
        "humi_low": float(zone_a.get("humi_low", HUMI_LOW)),
        "vpd_high": float(zone_a.get("vpd_high", VPD_HIGH)),
        "vpd_low": float(zone_a.get("vpd_low", VPD_LOW)),
    }
    try:
        for rule in store.get_irrigation_rules():
            if rule.get("enabled") and rule.get("auto_mode"):
                attrs["soil_low_threshold"] = float(rule["moisture_threshold"])
                break
        if GATEWAY_SYNC_ENABLED:
            topic = "v1/gateway/attributes"
            payload = {SUB_DEVICE_NAME: attrs}
        else:
            topic = "v1/devices/me/attributes"
            payload = attrs
        res = c.publish(topic, json.dumps(payload), qos=1)
        rc = getattr(res, "rc", mqtt.MQTT_ERR_SUCCESS)
        if rc == mqtt.MQTT_ERR_SUCCESS:
            _last_synced_mode_tuple = (mode, auth)
            return True
    except Exception as e:
        print(f"[Gateway] Lỗi đồng bộ attributes lên CoreIOT: {e}")
    return False


def reconcile_control_authority(client=None, now_s=None) -> str:
    global _last_control_authority
    with _authority_lock:
        mode = get_control_mode()
        authority = compute_control_authority(now_s)
        if _last_control_authority != "AUTO_EDGE_FALLBACK" and authority == "AUTO_EDGE_FALLBACK":
            store.record_event(
                SUB_DEVICE_NAME,
                MASTER_NODE_ID,
                "EDGE_FALLBACK_ACTIVE",
                "WARNING",
                f"Mất kết nối CoreIOT >= {int(OFFLINE_FALLBACK_GRACE_SEC)}s ở chế độ AUTO — Gateway tự động tiếp quản quyền điều khiển dự phòng tại biên (Edge Fallback).",
                {"control_mode": mode, "control_authority": authority},
            )
            print(f"[Authority] -> {authority} (Offline >= {int(OFFLINE_FALLBACK_GRACE_SEC)}s)")
        elif _last_control_authority == "AUTO_EDGE_FALLBACK" and authority == "AUTO_CLOUD":
            store.record_event(
                SUB_DEVICE_NAME,
                MASTER_NODE_ID,
                "CLOUD_AUTHORITY_RESTORED",
                "INFO",
                "Kết nối CoreIOT đã phục hồi — Gateway trả lại quyền điều khiển tự động cho CoreIOT RuleChain (AUTO_CLOUD).",
                {"control_mode": mode, "control_authority": authority},
            )
            print("[Authority] -> AUTO_CLOUD (CoreIOT RuleChain restored)")

        _last_control_authority = authority
        c = client or mqtt_client
        if c is not None and is_connected and (mode, authority) != _last_synced_mode_tuple:
            publish_control_attributes(c, authority=authority)
        return authority


def _rs485_has_soil_chemistry(rs485_obj) -> bool:
    if not isinstance(rs485_obj, dict):
        return False
    return (
        float(rs485_obj.get("ec") or 0.0) > 0.0
        or float(rs485_obj.get("ph") or 0.0) > 0.1
        or int(rs485_obj.get("n") or 0) > 0
        or int(rs485_obj.get("p") or 0) > 0
        or int(rs485_obj.get("k") or 0) > 0
    )


def _rs485_is_air(rs485_obj, role_pref="auto", has_dht: bool = False) -> bool:
    if not isinstance(rs485_obj, dict):
        return False
    detected = bool(rs485_obj.get("detected", False)) or int(rs485_obj.get("type", 0) or 0) > 0
    if not detected:
        return False
    t_id = int(rs485_obj.get("type", 0) or 0)
    name = str(rs485_obj.get("name") or rs485_obj.get("type_name") or "").lower()
    if role_pref == "soil" and t_id in (3, 4) and "xy-md02" not in name:
        return False
    if role_pref == "air" and t_id in (3, 4):
        return True
    if ("air" in name) or (t_id == 4):
        return True
    if role_pref == "auto" and t_id == 3 and not has_dht and not _rs485_has_soil_chemistry(rs485_obj):
        return True
    return False


def _rs485_is_soil(rs485_obj, role_pref="auto", has_dht: bool = False) -> bool:
    if not isinstance(rs485_obj, dict):
        return False
    detected = bool(rs485_obj.get("detected", False)) or int(rs485_obj.get("type", 0) or 0) > 0
    if not detected:
        return False
    if _rs485_is_air(rs485_obj, role_pref=role_pref, has_dht=has_dht):
        return False
    t_id = int(rs485_obj.get("type", 0) or 0)
    name = str(rs485_obj.get("name") or rs485_obj.get("type_name") or "").lower()
    return ("soil" in name) or t_id in (1, 2, 3, 4)


def classify_ai_state(temp_c: float, humi_pct: float, vpd_kpa: float, zone_cfg=None):
    if temp_c < 5.0 or humi_pct < 5.0:
        return 0, "OPTIMAL"
    th_t_high = float((zone_cfg or {}).get("temp_high", TEMP_HIGH))
    th_h_high = float((zone_cfg or {}).get("humi_high", HUMI_HIGH))
    th_h_low = float((zone_cfg or {}).get("humi_low", HUMI_LOW))
    th_v_high = float((zone_cfg or {}).get("vpd_high", VPD_HIGH))
    th_v_low = float((zone_cfg or {}).get("vpd_low", VPD_LOW))
    if temp_c > th_t_high or humi_pct < th_h_low or vpd_kpa > th_v_high:
        return 1, "HEAT_STRESS_DRY"
    if humi_pct > th_h_high or vpd_kpa < th_v_low:
        return 2, "DISEASE_MOLD_RISK"
    return 0, "OPTIMAL"


def build_node_readings():
    """Extract normalized sensor readings from Master and all currently online ESP-NOW Slaves."""
    nodes = []
    role_pref = str(store.get_preference("rs485_2reg_role", "auto") or "auto").lower()
    m_caps = int(latest_data.get("master_caps", 0))
    m_rs = latest_data.get("rs485")
    m_t = float(latest_data.get("temp", 0.0))
    m_h = float(latest_data.get("humidity", 0.0))
    m_has_dht = (m_caps & 1) != 0 and m_t >= 5.0 and m_h >= 5.0
    if m_has_dht:
        mt, mh = m_t, m_h
    elif _rs485_is_air(m_rs, role_pref, has_dht=m_has_dht) and float(m_rs.get("temp", 0.0)) >= 5.0 and float(m_rs.get("moist", 0.0)) >= 5.0:
        mt, mh = float(m_rs["temp"]), float(m_rs["moist"])
    else:
        mt, mh = None, None

    if (m_caps & 16) != 0:
        m_soil = float(latest_data.get("soil", 0.0))
    elif _rs485_is_soil(m_rs, role_pref, has_dht=m_has_dht):
        m_soil = float(m_rs.get("moist", 0.0))
    else:
        m_soil = None

    m_rs_role = ("air" if _rs485_is_air(m_rs, role_pref, has_dht=m_has_dht) else "soil") if isinstance(m_rs, dict) else None
    m_lux = float(latest_data.get("lux", 0.0)) if (m_caps & 64) != 0 else None
    m_co2 = float(latest_data.get("co2", 0.0)) if ((m_caps & 128) != 0 and float(latest_data.get("co2", 0.0)) > 0) else None

    nodes.append({
        "node_id": SUB_DEVICE_NAME,
        "node_name": "Master-YoloUNO",
        "is_master": True,
        "online": True,
        "caps_mask": m_caps,
        "t": mt,
        "h": mh,
        "vpd": round(calc_vpd(mt, mh), 3) if (mt is not None and mh is not None) else None,
        "soil": m_soil,
        "lux": m_lux,
        "co2": m_co2,
        "rs485": m_rs,
        "rs485_role": m_rs_role,
        "fan_state": bool(actuator_state.get("fan", False)),
        "pump_state": bool(actuator_state.get("pump", False)),
        "light_state": bool(actuator_state.get("light", False)),
        "has_master_dht": m_has_dht,
    })

    for s in store.get_espnow_slaves():
        if not s.get("online"):
            continue
        s_caps = int(s.get("caps_mask", 0))
        s_rs = s.get("rs485")
        st_raw = float(s.get("temperature", 0.0))
        sh_raw = float(s.get("humidity", 0.0))
        s_has_dht = (s_caps & 1) != 0 and st_raw >= 5.0 and sh_raw >= 5.0
        if s_has_dht:
            st, sh = st_raw, sh_raw
        elif _rs485_is_air(s_rs, role_pref, has_dht=s_has_dht) and float(s_rs.get("temp", 0.0)) >= 5.0 and float(s_rs.get("moist", 0.0)) >= 5.0:
            st, sh = float(s_rs["temp"]), float(s_rs["moist"])
        else:
            st, sh = None, None

        if (s_caps & 16) != 0:
            s_soil = float(s.get("soil_moisture", 0.0))
        elif _rs485_is_soil(s_rs, role_pref, has_dht=s_has_dht):
            s_soil = float(s_rs.get("moist", 0.0))
        else:
            s_soil = None

        s_rs_role = ("air" if _rs485_is_air(s_rs, role_pref, has_dht=s_has_dht) else "soil") if isinstance(s_rs, dict) else None
        s_lux = float(s.get("lux", 0.0)) if (s_caps & 64) != 0 else None
        s_co2 = float(s.get("co2", 0.0)) if ((s_caps & 128) != 0 and float(s.get("co2", 0.0)) > 0) else None

        nodes.append({
            "node_id": s["mac"],
            "node_name": s.get("device_id") or s["mac"],
            "is_master": False,
            "online": True,
            "caps_mask": s_caps,
            "t": st,
            "h": sh,
            "vpd": round(calc_vpd(st, sh), 3) if (st is not None and sh is not None) else None,
            "soil": s_soil,
            "lux": s_lux,
            "co2": s_co2,
            "rs485": s_rs,
            "rs485_role": s_rs_role,
            "fan_state": bool(s.get("fan_state", False)),
            "pump_state": bool(s.get("pump_state", False)),
            "light_state": bool(s.get("light_state", False)),
            "has_master_dht": False,
        })
    return nodes


def _get_node_assigned_zone(node_dict, zone_map):
    if node_dict["is_master"]:
        return zone_map.get("Master-YoloUNO") or zone_map.get(node_dict["node_id"]) or "ZONE_A"
    return zone_map.get(node_dict["node_id"]) or "ZONE_A"


def resolve_zone_sensors(zone_id="ZONE_A", fusion_mode=None, zone_cfg=None, all_nodes=None, zone_map=None):
    """Fuse or select telemetry across nodes belonging to a specific zone_id."""
    if zone_cfg is None:
        zone_cfg = store.get_zone(zone_id) or {}
    if fusion_mode is None:
        if zone_id == "ZONE_A":
            mode = str(store.get_preference("sensor_fusion_mode", zone_cfg.get("fusion_mode", "auto")) or "auto").strip()
        else:
            mode = str(zone_cfg.get("fusion_mode", "auto") or "auto").strip()
    else:
        mode = str(fusion_mode or "auto").strip()

    raw_nodes = all_nodes if all_nodes is not None else build_node_readings()
    zmap = zone_map if zone_map is not None else store.get_node_zone_map()
    nodes = [n for n in raw_nodes if _get_node_assigned_zone(n, zmap) == zone_id]

    climate_nodes = [n for n in nodes if n["t"] is not None and n["h"] is not None]
    soil_nodes = [n for n in nodes if n["soil"] is not None]
    lux_nodes = [n for n in nodes if n.get("lux") is not None]
    co2_nodes = [n for n in nodes if n.get("co2") is not None]
    rs485_nodes = [n for n in nodes if n["rs485"] is not None]

    eff_t, eff_h, eff_vpd = 0.0, 0.0, 0.0
    eff_soil = None
    eff_lux = round(sum(n["lux"] for n in lux_nodes) / len(lux_nodes), 1) if lux_nodes else None
    eff_co2 = round(sum(n["co2"] for n in co2_nodes) / len(co2_nodes), 0) if co2_nodes else None
    eff_rs485 = None
    eff_rs485_role = None
    source_label = "No Sensor"
    ai_state, ai_state_str = 0, "OPTIMAL"

    master = next((n for n in nodes if n["is_master"]), None)
    slaves = [n for n in nodes if not n["is_master"]]

    def _pick_auto():
        nonlocal eff_t, eff_h, eff_vpd, eff_soil, eff_rs485, eff_rs485_role, source_label, ai_state, ai_state_str
        if master is not None and master["t"] is not None and master["h"] is not None:
            eff_t = round(master["t"], 2)
            eff_h = round(master["h"], 2)
            if zone_id == "ZONE_A" and master["has_master_dht"] and float(latest_data.get("vpd", 0.0)) > 0.0:
                eff_vpd = round(float(latest_data.get("vpd", 0.0)), 3)
                ai_state = int(latest_data.get("ai_state", 0))
                ai_state_str = str(latest_data.get("ai_state_str", "OPTIMAL"))
            else:
                eff_vpd = round(calc_vpd(eff_t, eff_h), 3)
                ai_state, ai_state_str = classify_ai_state(eff_t, eff_h, eff_vpd, zone_cfg)
            source_label = master["node_name"]
        elif [n for n in slaves if n["t"] is not None and n["h"] is not None]:
            s_clim = [n for n in slaves if n["t"] is not None and n["h"] is not None]
            if len(s_clim) == 1:
                eff_t = round(s_clim[0]["t"], 2)
                eff_h = round(s_clim[0]["h"], 2)
                source_label = s_clim[0]["node_name"]
            else:
                eff_t = round(sum(n["t"] for n in s_clim) / len(s_clim), 2)
                eff_h = round(sum(n["h"] for n in s_clim) / len(s_clim), 2)
                source_label = f"Slaves Avg ({len(s_clim)} Nodes)"
            eff_vpd = round(calc_vpd(eff_t, eff_h), 3)
            ai_state, ai_state_str = classify_ai_state(eff_t, eff_h, eff_vpd, zone_cfg)
        if master is not None and master["soil"] is not None:
            eff_soil = round(master["soil"], 1)
        elif soil_nodes:
            eff_soil = round(sum(n["soil"] for n in soil_nodes) / len(soil_nodes), 1)
            if source_label == "No Sensor":
                source_label = soil_nodes[0]["node_name"]
        if rs485_nodes:
            eff_rs485 = rs485_nodes[0]["rs485"]
            eff_rs485_role = rs485_nodes[0].get("rs485_role")
            if source_label == "No Sensor":
                source_label = rs485_nodes[0]["node_name"]

    if mode == "average":
        if climate_nodes:
            eff_t = round(sum(n["t"] for n in climate_nodes) / len(climate_nodes), 2)
            eff_h = round(sum(n["h"] for n in climate_nodes) / len(climate_nodes), 2)
            eff_vpd = round(calc_vpd(eff_t, eff_h), 3)
            ai_state, ai_state_str = classify_ai_state(eff_t, eff_h, eff_vpd, zone_cfg)
            source_label = climate_nodes[0]["node_name"] if len(climate_nodes) == 1 else f"Zone Avg ({len(climate_nodes)} Nodes)"
        if soil_nodes:
            eff_soil = round(sum(n["soil"] for n in soil_nodes) / len(soil_nodes), 1)
            if source_label == "No Sensor":
                source_label = soil_nodes[0]["node_name"] if len(soil_nodes) == 1 else f"Zone Avg ({len(soil_nodes)} Soil)"
        if rs485_nodes:
            eff_rs485 = rs485_nodes[0]["rs485"]
            eff_rs485_role = rs485_nodes[0].get("rs485_role")
            if source_label == "No Sensor":
                source_label = rs485_nodes[0]["node_name"]
    elif mode.startswith("node:"):
        target = mode[5:].strip().lower()
        chosen = None
        for n in nodes:
            if target in (n["node_id"].lower(), n["node_name"].lower(), "master" if n["is_master"] else ""):
                chosen = n
                break
        if chosen is None:
            _pick_auto()
        else:
            if chosen["t"] is not None and chosen["h"] is not None:
                eff_t = round(chosen["t"], 2)
                eff_h = round(chosen["h"], 2)
                eff_vpd = round(calc_vpd(eff_t, eff_h), 3)
                ai_state, ai_state_str = classify_ai_state(eff_t, eff_h, eff_vpd, zone_cfg)
                source_label = chosen["node_name"]
            else:
                _pick_auto()
                if chosen["soil"] is not None or chosen["rs485"] is not None:
                    source_label = f"{chosen['node_name']} + {source_label}" if source_label != "No Sensor" else chosen["node_name"]
            if chosen["soil"] is not None:
                eff_soil = round(chosen["soil"], 1)
            elif soil_nodes:
                eff_soil = round(sum(n["soil"] for n in soil_nodes) / len(soil_nodes), 1)
            if chosen["rs485"] is not None:
                eff_rs485 = chosen["rs485"]
                eff_rs485_role = chosen.get("rs485_role")
            elif rs485_nodes:
                eff_rs485 = rs485_nodes[0]["rs485"]
                eff_rs485_role = rs485_nodes[0].get("rs485_role")
    else:
        _pick_auto()

    return {
        "zone_id": zone_id,
        "nodes": nodes,
        "temp": eff_t,
        "humidity": eff_h,
        "vpd": eff_vpd,
        "soil": eff_soil,
        "lux": eff_lux,
        "co2": eff_co2,
        "rs485": eff_rs485,
        "rs485_role": eff_rs485_role,
        "source_label": source_label,
        "ai_state": ai_state,
        "ai_state_str": ai_state_str,
    }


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

    # 2. Evaluate enabled irrigation rules ONLY during Offline Edge Fallback (Cloud RuleChain handles Online AUTO)
    if compute_control_authority(now_s) != "AUTO_EDGE_FALLBACK" or not _serial_is_open():
        return
    rules = store.get_irrigation_rules()
    slaves = {s["mac"]: s for s in store.get_espnow_slaves()}
    hhmm_now = time.strftime("%H:%M", time.localtime(now_s))

    role_pref = str(store.get_preference("rs485_2reg_role", "auto") or "auto").lower()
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
            m_rs = latest_data.get("rs485")
            m_has_dht = (m_caps & 1) != 0 and float(latest_data.get("temp", 0.0)) >= 5.0
            has_pump = (m_caps & 8) != 0
            has_soil = ((m_caps & 16) != 0) or _rs485_is_soil(m_rs, role_pref, has_dht=m_has_dht)
            if (m_caps & 16) != 0:
                soil_val = float(latest_data.get("soil", 0.0))
            elif _rs485_is_soil(m_rs, role_pref, has_dht=m_has_dht):
                soil_val = float(m_rs.get("moist", 0.0))
            else:
                soil_val = None
        else:
            slave = slaves.get(mac)
            if not slave or not slave.get("online"):
                continue
            caps = int(slave.get("caps_mask", 0))
            s_rs = slave.get("rs485")
            s_has_dht = (caps & 1) != 0 and float(slave.get("temperature", 0.0)) >= 5.0
            has_pump = (caps & 8) != 0
            has_soil = ((caps & 16) != 0) or _rs485_is_soil(s_rs, role_pref, has_dht=s_has_dht)
            if (caps & 16) != 0:
                soil_val = float(slave.get("soil_moisture", 0.0))
            elif _rs485_is_soil(s_rs, role_pref, has_dht=s_has_dht):
                soil_val = float(s_rs.get("moist", 0.0))
            else:
                soil_val = None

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
                res = handle_rpc_command("setStatePUMP", True, source="Edge Fallback Irrigation", target_node=SUB_DEVICE_NAME)
            else:
                res = handle_rpc_command("SLAVE_CMD", {"mac": mac, "target": "pump", "state": 1}, source="Edge Fallback Irrigation", target_node=mac)
            if not isinstance(res, dict):
                active_irrigation_shutoffs[mac] = {"stop_ts": now_s + dur, "rule_name": rule["name"]}
                store.mark_rule_triggered(rule["id"], now_ms)
                store.record_irrigation_log(
                    rule["name"], mac, trigger_reason, soil_val, dur, dur * 18.0, "EXECUTED"
                )


def evaluate_climate_automation():
    """Offline Edge Fallback: chỉ tự động điều khiển Quạt/Bơm khi mất CoreIOT >= grace ở chế độ AUTO."""
    now_s = time.time()
    if compute_control_authority(now_s) != "AUTO_EDGE_FALLBACK":
        return
    if not _serial_is_open() or not serial_ready_data:
        return

    cooldown_sec = 10.0
    zmap = store.get_node_zone_map()
    zstates = latest_data.get("zone_states") or {}

    def _targets_for_state(ai_st):
        if ai_st == 1:
            return 100, True, "TinyML HEAT_STRESS_DRY"
        if ai_st == 2:
            return 70, False, "TinyML DISEASE_MOLD_RISK"
        return 0, False, "TinyML OPTIMAL"

    # 1. Master Node (controlled ONLY by Master's assigned Zone)
    m_zone = zmap.get("Master-YoloUNO") or zmap.get(SUB_DEVICE_NAME) or "ZONE_A"
    m_ai = int(zstates.get(m_zone, {}).get("ai_state", latest_data.get("zone_ai_state", latest_data.get("ai_state", 0))))
    m_fan_spd, m_pump_req, m_reason = _targets_for_state(m_ai)
    m_caps = int(latest_data.get("master_caps", 0))
    if (m_caps & 4) != 0 and int(actuator_state.get("fan_speed", 0)) != m_fan_spd:
        if (now_s - last_climate_auto_ts.get("MASTER_FAN", 0.0)) >= cooldown_sec:
            handle_rpc_command("setStateFAN", m_fan_spd, source=f"EDGE FALLBACK {m_zone} ({m_reason})", target_node=SUB_DEVICE_NAME)
            last_climate_auto_ts["MASTER_FAN"] = now_s

    if (m_caps & 8) != 0 and "MASTER" not in active_irrigation_shutoffs and bool(actuator_state.get("pump", False)) != m_pump_req:
        if (now_s - last_climate_auto_ts.get("MASTER_PUMP", 0.0)) >= cooldown_sec:
            handle_rpc_command("setStatePUMP", m_pump_req, source=f"EDGE FALLBACK {m_zone} ({m_reason})", target_node=SUB_DEVICE_NAME)
            last_climate_auto_ts["MASTER_PUMP"] = now_s

    # 2. Paired Online ESP-NOW Slaves (each driven ONLY by its assigned Zone)
    for s in store.get_espnow_slaves():
        if not s.get("online"):
            continue
        mac = s["mac"]
        s_zone = zmap.get(mac, "ZONE_A")
        s_ai = int(zstates.get(s_zone, {}).get("ai_state", latest_data.get("zone_ai_state", 0)))
        s_fan_spd, s_pump_req, s_reason = _targets_for_state(s_ai)
        caps = int(s.get("caps_mask", 0))
        if (caps & 4) != 0 and int(s.get("fan_speed", 0)) != s_fan_spd:
            key_fan = f"{mac}_FAN"
            if (now_s - last_climate_auto_ts.get(key_fan, 0.0)) >= cooldown_sec:
                handle_rpc_command("SLAVE_CMD", {"mac": mac, "target": "fan", "state": s_fan_spd}, source=f"EDGE FALLBACK {s_zone} ({s_reason})", target_node=mac)
                last_climate_auto_ts[key_fan] = now_s
        if (caps & 8) != 0 and mac not in active_irrigation_shutoffs and bool(s.get("pump_state", False)) != s_pump_req:
            key_pump = f"{mac}_PUMP"
            if (now_s - last_climate_auto_ts.get(key_pump, 0.0)) >= cooldown_sec:
                handle_rpc_command("SLAVE_CMD", {"mac": mac, "target": "pump", "state": 1 if s_pump_req else 0}, source=f"EDGE FALLBACK {s_zone} ({s_reason})", target_node=mac)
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
        master_lux=float(latest_data.get("lux", 0.0)),
        master_co2=float(latest_data.get("co2", 0.0)),
        master_fan_state=bool(actuator_state.get("fan", False)),
        master_fan_speed=int(actuator_state.get("fan_speed", 0)),
        master_pump_state=bool(actuator_state.get("pump", False)),
        master_lcd_state=bool(actuator_state.get("lcd", True)),
        master_light_state=bool(actuator_state.get("light", False)),
        master_rs485=latest_data.get("rs485"),
        active_source=str(latest_data.get("active_source", "") or ""),
        control_authority=compute_control_authority(),
    )
    store.reconcile_commands(actuator_state, latest_slaves_info)


def _append_rs485_telemetry(dst_dict, rs485_obj, rs485_role, role_pref, include_type=True):
    if not isinstance(rs485_obj, dict):
        return
    rs_is_air = (rs485_role == "air") or _rs485_is_air(rs485_obj, role_pref)
    rs_type_id = int(rs485_obj.get("type", 0) or 0)
    if include_type:
        dst_dict["rs485_type"] = "Air Temp/Humi (RS485)" if rs_is_air else str(rs485_obj.get("name") or rs485_obj.get("type_name") or "RS485")
    dst_dict["rs485_temp"] = round(float(rs485_obj.get("temp", 0.0)), 1)
    dst_dict["rs485_moist"] = round(float(rs485_obj.get("moist", 0.0)), 1)
    if not rs_is_air:
        if rs_type_id in (1, 2) or float(rs485_obj.get("ec", 0.0) or 0.0) > 0.0 or float(rs485_obj.get("ph", 0.0) or 0.0) > 0.1:
            dst_dict["soil_ec"] = round(float(rs485_obj.get("ec", 0.0)), 0)
            dst_dict["soil_ph"] = round(float(rs485_obj.get("ph", 0.0)), 1)
        if rs_type_id == 1 or int(rs485_obj.get("n", 0) or 0) > 0 or int(rs485_obj.get("p", 0) or 0) > 0 or int(rs485_obj.get("k", 0) or 0) > 0:
            dst_dict["soil_n"] = int(rs485_obj.get("n", 0))
            dst_dict["soil_p"] = int(rs485_obj.get("p", 0))
            dst_dict["soil_k"] = int(rs485_obj.get("k", 0))


def run_gateway():
    global mqtt_client, mqtt_disconnected_since
    init_serial()
    threading.Thread(target=serial_reader_loop, daemon=True).start()
    threading.Thread(target=command_dispatch_loop, daemon=True).start()

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.username_pw_set(ACCESS_TOKEN)
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    mqtt_client = client
    if mqtt_disconnected_since is None and not is_connected:
        mqtt_disconnected_since = time.time()

    try:
        client.connect_async(BROKER, PORT, 60)
        client.loop_start()
    except Exception as e:
        print(f"[Gateway] Error initiating MQTT connection: {e}")

    print("[Gateway] Gateway Service is running. Ingesting telemetry, Event Detection (N06) & Local AI...")

    step = 0
    prev_zone_clim = {}
    while True:
        try:
            zones_cfg = store.get_zones() or [{"zone_id": "ZONE_A", "name": "Zone A · Main Greenhouse", "fusion_mode": "auto"}]
            role_pref = str(store.get_preference("rs485_2reg_role", "auto") or "auto").lower()
            all_nodes = build_node_readings() if serial_ready_data else []
            zone_map = store.get_node_zone_map()
            zone_bundles = {}
            zone_states = {}

            if serial_ready_data:
                for zc in zones_cfg:
                    zid = zc["zone_id"]
                    zb = resolve_zone_sensors(zone_id=zid, zone_cfg=zc, all_nodes=all_nodes, zone_map=zone_map)
                    zone_bundles[zid] = zb
                    zone_states[zid] = {"ai_state": zb["ai_state"], "ai_state_str": zb["ai_state_str"]}
                primary_zone = zone_bundles.get("ZONE_A") or next(iter(zone_bundles.values()), None)
                latest_data["active_source"] = primary_zone["source_label"] if primary_zone else ""
                latest_data["zone_ai_state"] = primary_zone["ai_state"] if primary_zone else 0
                latest_data["zone_ai_state_str"] = primary_zone["ai_state_str"] if primary_zone else "OPTIMAL"
                latest_data["zone_states"] = zone_states
            else:
                latest_data["active_source"] = "Simulation" if not REQUIRE_HARDWARE else ""
                latest_data["zone_states"] = {}

            # 1. Execute queued commands, enforce Single Control Authority & update live heartbeat
            process_local_commands()
            cur_mode = get_control_mode()
            cur_authority = reconcile_control_authority(client)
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

            ts_ms = int(time.time() * 1000)

            # 3. Record & publish per-node telemetry + per-zone fused telemetry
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

                ai_state_val, ai_state_name = classify_ai_state(t, h, latest_data["vpd"])
                latest_data["ai_state"] = ai_state_val
                latest_data["ai_state_str"] = ai_state_name
                latest_data["zone_ai_state"] = ai_state_val
                latest_data["zone_ai_state_str"] = ai_state_name

                gateway_ai.add_reading(t, h)
                ai_insights = gateway_ai.analyze()

                telemetry = {
                    "temperature": round(t, 2),
                    "humidity": round(h, 2),
                    "delta_temp": latest_data["delta_temp"],
                    "delta_humi": latest_data["delta_humi"],
                    "vpd": round(latest_data["vpd"], 3),
                    "tinyml_state": ai_state_val,
                    "tinyml_state_str": ai_state_name,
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
                    "light_state": actuator_state["light"],
                    "control_mode": cur_mode,
                    "control_authority": cur_authority,
                    "telemetry_source": "Simulation",
                }
                store.record_telemetry(SUB_DEVICE_NAME, ts_ms, telemetry, zone_id="ZONE_A")
                detect_and_record_events(telemetry, zone_id="ZONE_A")
                if is_connected:
                    if GATEWAY_SYNC_ENABLED:
                        client.publish("v1/gateway/telemetry", json.dumps({SUB_DEVICE_NAME: [{"ts": ts_ms, "values": telemetry}]}), qos=1)
                    else:
                        client.publish("v1/devices/me/telemetry", json.dumps(telemetry), qos=1)
                    if step % 5 == 0:
                        print(f"[SIMULATION -> CoreIOT] T={t:.2f}C | H={h:.1f}% | VPD={latest_data['vpd']:.2f} | AI: {ai_state_name}")
            else:
                # 3a. Save each physical node's independent history
                for n in all_nodes:
                    if n["t"] is not None or n["soil"] is not None or n.get("lux") is not None or n.get("co2") is not None or n["rs485"] is not None:
                        store.record_node_telemetry(
                            node_id=n["node_id"],
                            node_name=n["node_name"],
                            ts_ms=ts_ms,
                            temperature=round(n["t"], 2) if n["t"] is not None else None,
                            humidity=round(n["h"], 2) if n["h"] is not None else None,
                            vpd=n["vpd"],
                            soil_moisture=round(n["soil"], 1) if n["soil"] is not None else None,
                            lux=round(n["lux"], 1) if n.get("lux") is not None else None,
                            co2=round(n["co2"], 0) if n.get("co2") is not None else None,
                            caps_mask=n["caps_mask"],
                            rs485=n["rs485"],
                        )

                # 3b. Process every configured Zone independently
                gw_payload = {}
                for zc in zones_cfg:
                    zid = zc["zone_id"]
                    zb = zone_bundles[zid]
                    if zid != "ZONE_A" and not zb["nodes"]:
                        continue
                    t = float(zb["temp"])
                    h = float(zb["humidity"])
                    eff_vpd = float(zb["vpd"])
                    eff_soil = zb["soil"]
                    eff_rs485 = zb["rs485"]
                    eff_rs485_role = zb.get("rs485_role")
                    eff_source = zb["source_label"]
                    ai_state_val = int(zb["ai_state"])
                    ai_state_name = str(zb["ai_state_str"])

                    prev_t_z, prev_h_z = prev_zone_clim.get(zid, (None, None))
                    if t >= 5.0 and h >= 5.0 and prev_t_z is not None and prev_h_z is not None:
                        eff_delta_t = round(t - prev_t_z, 3)
                        eff_delta_h = round(h - prev_h_z, 3)
                    elif zid == "ZONE_A" and (int(latest_data.get("master_caps", 0)) & 1):
                        eff_delta_t = float(latest_data.get("delta_temp", 0.0))
                        eff_delta_h = float(latest_data.get("delta_humi", 0.0))
                    else:
                        eff_delta_t, eff_delta_h = 0.0, 0.0
                    if t >= 5.0 and h >= 5.0:
                        prev_zone_clim[zid] = (t, h)

                    z_ai = gateway_ai_by_zone.setdefault(zid, GreenhouseGatewayAI())
                    if t >= 5.0 and h >= 5.0:
                        z_ai.add_reading(t, h)
                    ai_insights = z_ai.analyze()

                    z_tel = {
                        "temperature": round(t, 2),
                        "humidity": round(h, 2),
                        "delta_temp": eff_delta_t,
                        "delta_humi": eff_delta_h,
                        "vpd": round(eff_vpd, 3),
                        "tinyml_state": ai_state_val,
                        "tinyml_state_str": ai_state_name,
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
                        "light_state": actuator_state["light"],
                        "control_mode": cur_mode,
                        "control_authority": cur_authority,
                        "telemetry_source": eff_source,
                        "zone_id": zid,
                    }
                    if eff_soil is not None:
                        z_tel["soil_moisture"] = round(float(eff_soil), 1)
                    if zb.get("lux") is not None:
                        z_tel["lux"] = zb["lux"]
                    if zb.get("co2") is not None:
                        z_tel["co2"] = zb["co2"]
                    _append_rs485_telemetry(z_tel, eff_rs485, eff_rs485_role, role_pref, include_type=True)

                    dev_key = SUB_DEVICE_NAME if zid == "ZONE_A" else f"{SUB_DEVICE_NAME}_{zid}"
                    store.record_telemetry(dev_key, ts_ms, z_tel, zone_id=zid)
                    detect_and_record_events(z_tel, zone_id=zid)
                    if zid == "ZONE_A" or not GATEWAY_SYNC_ENABLED:
                        gw_payload[dev_key] = [{"ts": ts_ms, "values": z_tel}]
                    elif GATEWAY_SYNC_ENABLED:
                        if dev_key not in provisioned_gw_devices:
                            client.publish("v1/gateway/connect", json.dumps({"device": dev_key, "type": "Greenhouse_Zone"}), qos=1)
                            provisioned_gw_devices.add(dev_key)
                        gw_payload[dev_key] = [{"ts": ts_ms, "values": z_tel}]

                if is_connected:
                    if GATEWAY_SYNC_ENABLED:
                        for n in all_nodes:
                            if n["is_master"]:
                                continue
                            if n["t"] is None and n["soil"] is None and n.get("lux") is None and n.get("co2") is None and n["rs485"] is None:
                                continue
                            dev_name = n["node_name"]
                            if dev_name not in provisioned_gw_devices:
                                client.publish("v1/gateway/connect", json.dumps({"device": dev_name, "type": "Greenhouse_Slave"}), qos=1)
                                provisioned_gw_devices.add(dev_name)
                            s_vals = {
                                "fan_state": n["fan_state"],
                                "pump_state": n["pump_state"],
                                "light_state": n["light_state"],
                                "control_mode": cur_mode,
                                "control_authority": cur_authority,
                            }
                            if n["t"] is not None and n["h"] is not None:
                                s_vals["temperature"] = round(n["t"], 2)
                                s_vals["humidity"] = round(n["h"], 2)
                                s_vals["vpd"] = n["vpd"]
                            if n["soil"] is not None:
                                s_vals["soil_moisture"] = round(n["soil"], 1)
                            if n.get("lux") is not None:
                                s_vals["lux"] = round(n["lux"], 1)
                            if n.get("co2") is not None:
                                s_vals["co2"] = round(n["co2"], 0)
                            _append_rs485_telemetry(s_vals, n["rs485"], n.get("rs485_role"), role_pref, include_type=False)
                            gw_payload[dev_name] = [{"ts": ts_ms, "values": s_vals}]
                        client.publish("v1/gateway/telemetry", json.dumps(gw_payload), qos=1)
                    else:
                        primary_tel = gw_payload.get(SUB_DEVICE_NAME, [{}])[0].get("values")
                        if primary_tel:
                            client.publish("v1/devices/me/telemetry", json.dumps(primary_tel), qos=1)

                    zb_a = zone_bundles.get("ZONE_A")
                    if zb_a and (step % 5 == 0 or serial_ready_data):
                        print(f"[REAL SENSOR ({zb_a['source_label']}) -> CoreIOT] T={zb_a['temp']:.2f}C | H={zb_a['humidity']:.1f}% | VPD={zb_a['vpd']:.2f} | AI: {zb_a['ai_state_str']} | Zones={len(zone_bundles)}")
                else:
                    primary_tel = gw_payload.get(SUB_DEVICE_NAME, [{}])[0].get("values")
                    if primary_tel:
                        buffered_count = store.save_offline_packet(SUB_DEVICE_NAME, ts_ms, primary_tel)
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
    with serial_lock:
        if serial_conn and serial_conn.is_open:
            serial_conn.close()


if __name__ == "__main__":
    run_gateway()
