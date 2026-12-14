"""
End-to-End QA Suite for GREENHOUSE OS:
1. SQLite system_status freshness, command confirmation lifecycle (PENDING->SENT->CONFIRMED/FAILED/TIMEOUT),
   irrigation rules/logs, and user preferences.
2. Config manager masking, demo dataset generation, multi-node zone fusion, and RS485 role overrides.
"""

import os
import sys
import time
import tempfile
import shutil

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATEWAY_DIR = os.path.join(ROOT_DIR, "gateway")
if GATEWAY_DIR not in sys.path:
    sys.path.insert(0, GATEWAY_DIR)

from greenhouse_db import GreenhouseStore  # noqa: E402
from config_manager import mask_token, load_gateway_config  # noqa: E402
from demo_data import generate_demo_telemetry, generate_demo_slaves  # noqa: E402
from constants import CAPABILITY_FLAGS  # noqa: E402
from zone_resolver import resolve_zone_state as resolve_ui_zone_state, rs485_is_air, rs485_is_soil  # noqa: E402


def test_store_lifecycle():
    tmp_dir = tempfile.mkdtemp(prefix="gh_os_test_")
    try:
        db_path = os.path.join(tmp_dir, "test_buffer.db")
        store = GreenhouseStore(db_path)

        # 1. System status freshness
        s0 = store.get_system_status()
        assert s0["gateway_online"] is False

        store.update_system_status(
            serial_connected=True,
            serial_ready=True,
            serial_port="COM13",
            mqtt_connected=True,
            coreiot_broker="app.coreiot.io:1883",
            coreiot_mode="DIRECT_DEVICE",
            require_hardware=True,
            master_caps=31,
            master_soil=42.5,
            master_fan_state=True,
            master_fan_speed=70,
            master_pump_state=False,
            master_lcd_state=False,
            master_light_state=True,
        )
        s1 = store.get_system_status(stale_ms=5000)
        assert s1["gateway_online"] is True
        assert s1["serial_connected"] is True
        assert s1["serial_port"] == "COM13"
        assert s1["master_caps"] == 31 and s1["master_soil"] == 42.5 and s1["master_fan_speed"] == 70

        # 2. Honest Command Lifecycle: PENDING -> SENT -> CONFIRMED / TIMEOUT / FAILED
        cmd_ok = store.enqueue_command("AA:BB:CC:11:22:33", "SLAVE_CMD", {"mac": "AA:BB:CC:11:22:33", "target": "fan", "state": 60})
        cmd_slave_light = store.enqueue_command("AA:BB:CC:11:22:33", "SLAVE_CMD", {"mac": "AA:BB:CC:11:22:33", "target": "light", "state": 1})
        cmd_master_pwm = store.enqueue_command("Master", "setStateFAN", 70)
        cmd_master_lcd = store.enqueue_command("Master", "setStateLCD", False)
        cmd_fail = store.enqueue_command("Master", "setStatePUMP", True)
        popped = store.pop_pending_commands()
        assert len(popped) == 5

        store.mark_command_status(cmd_fail, "FAILED", "USB Serial disconnected")
        store.reconcile_commands(
            {"fan": True, "fan_speed": 70, "pump": False, "lcd": False, "light": True},
            [{"mac": "AA:BB:CC:11:22:33", "online": True, "fan": True, "fan_speed": 60, "pump": False, "lcd": True, "light": True}],
            timeout_ms=5000,
        )
        recent = {r["id"]: r for r in store.get_recent_commands(limit=10)}
        assert recent[cmd_ok]["status"] == "CONFIRMED"
        assert recent[cmd_slave_light]["status"] == "CONFIRMED"
        assert recent[cmd_master_pwm]["status"] == "CONFIRMED"
        assert recent[cmd_master_lcd]["status"] == "CONFIRMED"
        assert recent[cmd_fail]["status"] == "FAILED"

        # Timeout check
        cmd_to = store.enqueue_command("Master", "setStateFAN", True)
        store.pop_pending_commands()
        time.sleep(0.05)
        store.reconcile_commands({"fan": False, "pump": False, "light": True}, [], timeout_ms=10)
        recent2 = {r["id"]: r for r in store.get_recent_commands(limit=10)}
        assert recent2[cmd_to]["status"] == "TIMEOUT"

        # 3. Irrigation rules & logs
        rid = store.upsert_irrigation_rule(
            name="Dry Test",
            target_mac="AA:BB:CC:11:22:33",
            moisture_threshold=35.0,
            duration_sec=8,
            cooldown_min=10,
            schedule_time="06:30",
            schedule_enabled=True,
            auto_mode=True,
            enabled=True,
        )
        rules = store.get_irrigation_rules()
        assert len(rules) == 1 and rules[0]["id"] == rid
        store.toggle_irrigation_rule(rid, False)
        assert store.get_irrigation_rules()[0]["enabled"] == 0
        store.record_irrigation_log("Dry Test", "AA:BB:CC:11:22:33", "Soil < 35%", 28.0, 8, 144.0, "EXECUTED")
        assert len(store.get_irrigation_logs()) == 1
        store.delete_irrigation_rule(rid)
        assert len(store.get_irrigation_rules()) == 0

        # 4. Preferences
        store.set_preference("demo_mode", "1")
        assert store.get_preference("demo_mode") == "1"
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    print("[PASS] test_store_lifecycle")


def test_config_and_demo_data():
    assert mask_token("abcdefghijklmnop") == "abcd••••••••mnop"
    assert mask_token("YOUR_COREIOT_ACCESS_TOKEN_HERE") == "Not configured"
    cfg = load_gateway_config()
    assert "ai" in cfg and "coreiot" in cfg

    demo_df = generate_demo_telemetry(hours=4)
    slaves = generate_demo_slaves()
    assert len(demo_df) >= 24 and len(slaves) == 1
    assert {"temperature", "humidity", "vpd", "predicted_temp_60m", "predicted_vpd_60m"}.issubset(demo_df.columns)
    print("[PASS] test_config_and_demo_data")


def test_multinode_slave_fusion_and_rs485():
    import pandas as pd

    tmp_dir = tempfile.mkdtemp(prefix="gh_os_fusion_")
    try:
        db_path = os.path.join(tmp_dir, "fusion.db")
        store = GreenhouseStore(db_path)
        now_ms = int(time.time() * 1000)

        # Case 1: Master has NO sensors (caps=0), stale 0.0 row in DB, Slave has DHT20 + RS485 Soil 7-in-1
        store.update_system_status(
            serial_connected=True,
            serial_ready=True,
            serial_port="COM17",
            mqtt_connected=True,
            coreiot_broker="app.coreiot.io:1883",
            coreiot_mode="DIRECT_DEVICE",
            require_hardware=True,
            master_caps=0,
            master_soil=0.0,
        )
        store.record_telemetry(
            "YoloUNO_Node1",
            now_ms - 5000,
            {"temperature": 0.0, "humidity": 0.0, "vpd": 0.0, "tinyml_state": 0, "tinyml_state_str": "OPTIMAL"},
        )
        slave_rs485 = {
            "detected": True,
            "type": 1,
            "name": "Soil 7-in-1 (NPK+EC+pH)",
            "temp": 25.4,
            "moist": 61.2,
            "ec": 850,
            "ph": 6.4,
            "n": 42,
            "p": 31,
            "k": 55,
        }
        store.sync_espnow_slaves([
            {
                "id": "Slave-Relay-01",
                "mac": "10:20:BA:00:84:F0",
                "online": True,
                "caps": 1 | 32,
                "temp": 26.9,
                "humi": 50.0,
                "soil": 0.0,
                "fan": False,
                "fan_speed": 0,
                "pump": False,
                "lcd": True,
                "rs485": slave_rs485,
            }
        ])

        slaves = store.get_espnow_slaves()
        assert len(slaves) == 1
        assert slaves[0]["device_id"] == "Slave-Relay-01"
        assert isinstance(slaves[0]["rs485"], dict) and slaves[0]["rs485"]["n"] == 42

        rows = store.get_recent_telemetry(limit=50)
        df = pd.DataFrame(rows)
        df["timestamp"] = pd.to_datetime(df["ts_ms"], unit="ms")
        sys_status = store.get_system_status(stale_ms=10000)

        z_auto = resolve_ui_zone_state(store, df, True, sys_status, slaves, demo_mode=False, fusion_mode="auto")
        assert z_auto["has_valid_climate"] is True
        assert abs(float(z_auto["df"].iloc[-1]["temperature"]) - 26.9) < 0.05
        assert abs(float(z_auto["df"].iloc[-1]["humidity"]) - 50.0) < 0.05
        assert z_auto["active_source"] == "Slave-Relay-01"
        assert abs(float(z_auto["soil_avg"]) - 61.2) < 0.1
        assert len(z_auto["all_rs485"]) == 1 and z_auto["all_rs485"][0][0] == "Slave-Relay-01"

        # Case 2: BOTH Master AND Slave have sensors plugged in simultaneously
        store.update_system_status(
            serial_connected=True,
            serial_ready=True,
            serial_port="COM17",
            mqtt_connected=True,
            coreiot_broker="app.coreiot.io:1883",
            coreiot_mode="DIRECT_DEVICE",
            require_hardware=True,
            master_caps=1 | 16,
            master_soil=40.0,
        )
        store.record_node_telemetry(
            node_id="YoloUNO_Node1",
            node_name="Master-YoloUNO",
            ts_ms=now_ms,
            temperature=28.0,
            humidity=60.0,
            vpd=1.51,
            soil_moisture=40.0,
            caps_mask=1 | 16,
        )
        store.record_node_telemetry(
            node_id="10:20:BA:00:84:F0",
            node_name="Slave-Relay-01",
            ts_ms=now_ms,
            temperature=24.0,
            humidity=70.0,
            vpd=0.89,
            soil_moisture=61.2,
            caps_mask=1 | 32,
            rs485=slave_rs485,
        )
        snaps = store.get_latest_node_snapshots()
        assert "YoloUNO_Node1" in snaps and "10:20:BA:00:84:F0" in snaps

        store.sync_espnow_slaves([
            {
                "id": "Slave-Relay-01",
                "mac": "10:20:BA:00:84:F0",
                "online": True,
                "caps": 1 | 32,
                "temp": 24.0,
                "humi": 70.0,
                "soil": 0.0,
                "rs485": slave_rs485,
            }
        ])
        sys_both = store.get_system_status(stale_ms=10000)
        slaves_both = store.get_espnow_slaves()

        z_avg = resolve_ui_zone_state(store, pd.DataFrame(), False, sys_both, slaves_both, demo_mode=False, fusion_mode="average")
        assert abs(float(z_avg["df"].iloc[-1]["temperature"]) - 26.0) < 0.05
        assert abs(float(z_avg["df"].iloc[-1]["humidity"]) - 65.0) < 0.05
        assert "Zone Avg" in z_avg["active_source"]

        z_m = resolve_ui_zone_state(store, pd.DataFrame(), False, sys_both, slaves_both, demo_mode=False, fusion_mode="node:Master-YoloUNO")
        assert abs(float(z_m["df"].iloc[-1]["temperature"]) - 28.0) < 0.05

        z_s = resolve_ui_zone_state(store, pd.DataFrame(), False, sys_both, slaves_both, demo_mode=False, fusion_mode="node:10:20:BA:00:84:F0")
        assert abs(float(z_s["df"].iloc[-1]["temperature"]) - 24.0) < 0.05

        # Case 3: RS485 Air Temp/Humi (PR-300BYH-WS-N01) on Slave WITHOUT DHT20
        store.update_system_status(
            serial_connected=True,
            serial_ready=True,
            serial_port="COM17",
            mqtt_connected=True,
            coreiot_broker="app.coreiot.io:1883",
            coreiot_mode="DIRECT_DEVICE",
            require_hardware=True,
            master_caps=0,
            master_soil=0.0,
        )
        air_rs485 = {
            "detected": True,
            "type": 4,
            "name": "Air Temp/Humi (RS485)",
            "temp": 29.4,
            "moist": 62.5,
        }
        store.sync_espnow_slaves([
            {
                "id": "Slave-Relay-01",
                "mac": "10:20:BA:00:84:F0",
                "online": True,
                "caps": 32,
                "temp": 0.0,
                "humi": 0.0,
                "soil": 0.0,
                "rs485": air_rs485,
            }
        ])
        z_air = resolve_ui_zone_state(
            store, pd.DataFrame(), False, store.get_system_status(stale_ms=10000), store.get_espnow_slaves(), demo_mode=False, fusion_mode="auto"
        )
        assert z_air["has_valid_climate"] is True
        assert abs(float(z_air["df"].iloc[-1]["temperature"]) - 29.4) < 0.05
        assert abs(float(z_air["df"].iloc[-1]["humidity"]) - 62.5) < 0.05
        assert z_air["soil_avg"] is None
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    print("[PASS] test_multinode_slave_fusion_and_rs485")


def test_zones_ext_i2c_rs485_role_and_estop():
    import pandas as pd

    tmp_dir = tempfile.mkdtemp(prefix="gh_os_zones_")
    try:
        db_path = os.path.join(tmp_dir, "test_zones.db")
        store = GreenhouseStore(db_path)
        now_ms = int(time.time() * 1000)

        # 1. Multi-Zone CRUD & node isolation
        zones = store.get_zones()
        assert len(zones) >= 1 and zones[0]["zone_id"] == "ZONE_A"
        zid_b = store.upsert_zone(
            zone_id="ZONE_B",
            name="Zone B · Propagation",
            crop_profile="Strawberry",
            temp_high=26.0,
            temp_low=15.0,
            humi_high=80.0,
            humi_low=55.0,
            vpd_high=1.40,
            vpd_low=0.50,
            fusion_mode="auto",
        )
        assert zid_b == "ZONE_B"

        slave_mac_b = "10:20:BA:AA:BB:CC"
        store.set_node_zone("Master-YoloUNO", "ZONE_A")
        store.set_node_zone(slave_mac_b, "ZONE_B")

        store.update_system_status(
            serial_connected=True,
            serial_ready=True,
            serial_port="COM17",
            mqtt_connected=False,
            coreiot_broker="app.coreiot.io:1883",
            coreiot_mode="DIRECT_DEVICE",
            require_hardware=True,
            master_caps=1 | 16 | CAPABILITY_FLAGS["light_lux"] | CAPABILITY_FLAGS["co2"],
            master_soil=52.0,
            master_lux=18500.0,
            master_co2=640.0,
        )
        store.record_telemetry(
            "YoloUNO_Node1",
            now_ms,
            {
                "temperature": 27.5,
                "humidity": 68.0,
                "vpd": 1.18,
                "tinyml_state": 0,
                "tinyml_state_str": "OPTIMAL",
                "fan_state": False,
                "pump_state": False,
                "light_state": True,
            },
            zone_id="ZONE_A",
        )
        store.sync_espnow_slaves([
            {
                "id": "Slave-BBCC",
                "mac": slave_mac_b,
                "online": True,
                "caps": 1 | CAPABILITY_FLAGS["light_lux"] | CAPABILITY_FLAGS["co2"],
                "temp": 21.0,
                "humi": 74.0,
                "soil": 0.0,
                "lux": 9200.0,
                "co2": 510.0,
            }
        ])

        sys_st = store.get_system_status(stale_ms=10000)
        slaves = store.get_espnow_slaves()
        df_a = pd.DataFrame(store.get_recent_telemetry(limit=50, zone_id="ZONE_A"))
        df_a["timestamp"] = pd.to_datetime(df_a["ts_ms"], unit="ms")

        za = resolve_ui_zone_state(store, df_a, True, sys_st, slaves, demo_mode=False, fusion_mode="average", zone_id="ZONE_A")
        zb = resolve_ui_zone_state(store, pd.DataFrame(), False, sys_st, slaves, demo_mode=False, fusion_mode="auto", zone_id="ZONE_B")

        assert abs(float(za["df"].iloc[-1]["temperature"]) - 27.5) < 0.05
        assert abs(float(za["lux_avg"]) - 18500.0) < 1.0
        assert abs(float(za["co2_avg"]) - 640.0) < 1.0
        assert abs(float(zb["df"].iloc[-1]["temperature"]) - 21.0) < 0.05
        assert abs(float(zb["lux_avg"]) - 9200.0) < 1.0
        assert abs(float(zb["co2_avg"]) - 510.0) < 1.0
        assert zb["soil_avg"] is None

        # Deleting ZONE_B reassigns slave_mac_b back to ZONE_A
        assert store.delete_zone("ZONE_B") is True
        assert store.get_node_zone(slave_mac_b) == "ZONE_A"

        # 2. rs485_2reg_role override between air and soil on 2-register probe
        two_reg = {"detected": True, "type": 3, "name": "2-Reg RS485 Probe", "temp": 25.0, "moist": 58.0}
        assert rs485_is_air(two_reg, role_pref="air") is True
        assert rs485_is_soil(two_reg, role_pref="air") is False
        assert rs485_is_air(two_reg, role_pref="soil") is False
        assert rs485_is_soil(two_reg, role_pref="soil") is True

        # 3. Emergency Stop command lifecycle
        eid = store.enqueue_command("ALL_NODES", "EMERGENCY_STOP", {"all_off": True})
        popped = store.pop_pending_commands()
        assert any(c["id"] == eid and c["method"] == "EMERGENCY_STOP" for c in popped)
        store.mark_command_status(eid, "CONFIRMED", "Emergency Stop dispatched")
        latest_cmds = {c["id"]: c for c in store.get_recent_commands(limit=5)}
        assert latest_cmds[eid]["status"] == "CONFIRMED"
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    print("[PASS] test_zones_ext_i2c_rs485_role_and_estop")


def test_gateway_serial_line_processing():
    import json
    import gateway_service

    tmp_dir = tempfile.mkdtemp(prefix="gh_serial_test_")
    orig_store = gateway_service.store
    orig_ready = gateway_service.serial_ready_data
    orig_slaves = list(gateway_service.latest_slaves_info)
    orig_act = dict(gateway_service.actuator_state)
    orig_data = dict(gateway_service.latest_data)

    try:
        db_path = os.path.join(tmp_dir, "serial_test.db")
        gateway_service.store = GreenhouseStore(db_path)
        gateway_service.serial_ready_data = False

        # 1. Interleaved / corrupt JSON line must fail gracefully and return False
        assert gateway_service._process_serial_line('{"temp":25.0[ESP-NOW] Heartbeat}\n') is False
        assert gateway_service._process_serial_line("plain debug line") is False

        # 2. Valid JSON line updates Master actuators (light=False) and Slave state
        pkt = {
            "temp": 27.4,
            "humidity": 65.2,
            "delta_temp": 0.1,
            "delta_humi": -0.2,
            "vpd": 1.27,
            "soil": 48.5,
            "master_caps": 1 | 4 | 8 | 256,
            "ai_state": 0,
            "ai_state_str": "OPTIMAL",
            "ai_conf": 0.99,
            "infer_us": 120,
            "fan": False,
            "fan_speed": 0,
            "pump": False,
            "lcd": True,
            "light": False,
            "slaves": 1,
            "slaves_info": [
                {
                    "id": "Slave-16E8",
                    "mac": "A4:CB:8F:F1:16:E8",
                    "online": True,
                    "caps": 4 | 8 | 256,
                    "temp": 0.0,
                    "humi": 0.0,
                    "soil": 0.0,
                    "fan": True,
                    "fan_speed": 100,
                    "pump": False,
                    "lcd": True,
                    "light": True,
                }
            ],
        }
        assert gateway_service._process_serial_line(json.dumps(pkt) + "\n") is True
        assert gateway_service.serial_ready_data is True
        assert gateway_service.actuator_state["light"] is False
        assert len(gateway_service.latest_slaves_info) == 1
        slaves = gateway_service.store.get_espnow_slaves()
        assert len(slaves) == 1
        assert slaves[0]["fan_state"] == 1 and slaves[0]["fan_speed"] == 100
        assert slaves[0]["light_state"] == 1
    finally:
        gateway_service.store = orig_store
        gateway_service.serial_ready_data = orig_ready
        gateway_service.latest_slaves_info = orig_slaves
        gateway_service.actuator_state.clear()
        gateway_service.actuator_state.update(orig_act)
        gateway_service.latest_data.clear()
        gateway_service.latest_data.update(orig_data)
        shutil.rmtree(tmp_dir, ignore_errors=True)
    print("[PASS] test_gateway_serial_line_processing")


def test_rs485_air_auto_classification():
    import pandas as pd

    tmp_dir = tempfile.mkdtemp(prefix="gh_rs485_air_")
    try:
        db_path = os.path.join(tmp_dir, "rs485_air.db")
        store = GreenhouseStore(db_path)
        probe = {
            "detected": True,
            "type": 3,
            "name": "Soil 2-in-1 (Temp/Moist)",
            "temp": 28.3,
            "moist": 44.4,
            "ec": 0,
            "ph": 0.0,
            "n": 0,
            "p": 0,
            "k": 0,
        }
        assert rs485_is_air(probe, role_pref="auto", has_dht=False) is True
        assert rs485_is_soil(probe, role_pref="auto", has_dht=False) is False
        assert rs485_is_air(probe, role_pref="auto", has_dht=True) is False
        assert rs485_is_soil(probe, role_pref="auto", has_dht=True) is True

        store.update_system_status(
            serial_connected=True,
            serial_ready=True,
            serial_port="COM11",
            mqtt_connected=True,
            coreiot_broker="app.coreiot.io:1883",
            coreiot_mode="DIRECT_DEVICE",
            require_hardware=True,
            master_caps=0,
            master_soil=0.0,
        )
        store.sync_espnow_slaves([
            {
                "id": "Slave-16E8",
                "mac": "A4:CB:8F:F1:16:E8",
                "online": True,
                "caps": 4 | 8 | 32,
                "temp": 0.0,
                "humi": 0.0,
                "soil": 0.0,
                "fan": False,
                "fan_speed": 0,
                "pump": False,
                "lcd": True,
                "light": False,
                "rs485": probe,
            }
        ])
        z_air = resolve_ui_zone_state(
            store,
            pd.DataFrame(),
            False,
            store.get_system_status(stale_ms=10000),
            store.get_espnow_slaves(),
            demo_mode=False,
            fusion_mode="auto",
        )
        assert z_air["has_valid_climate"] is True
        assert abs(float(z_air["df"].iloc[-1]["temperature"]) - 28.3) < 0.05
        assert abs(float(z_air["df"].iloc[-1]["humidity"]) - 44.4) < 0.05
        assert float(z_air["df"].iloc[-1]["vpd"]) > 0.5
        assert z_air["soil_avg"] is None
        assert len(z_air["all_rs485"]) == 1
        assert z_air["all_rs485"][0][1]["role"] == "air"
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    print("[PASS] test_rs485_air_auto_classification")


def test_single_control_authority_fsm():
    import json
    import gateway_service

    class DummySerial:
        is_open = True

    class DummyMqtt:
        def __init__(self):
            self.published = []

        def publish(self, topic, payload, qos=1):
            self.published.append((topic, json.loads(payload), qos))
            return type("PubRes", (), {"rc": 0})()

    tmp_dir = tempfile.mkdtemp(prefix="gh_auth_fsm_")
    orig_store = gateway_service.store
    orig_connected = gateway_service.is_connected
    orig_disconn = gateway_service.mqtt_disconnected_since
    orig_last_auth = gateway_service._last_control_authority
    orig_last_sync = gateway_service._last_synced_mode_tuple
    orig_ser_conn = gateway_service.serial_conn
    orig_ser_ready = gateway_service.serial_ready_data
    orig_act = dict(gateway_service.actuator_state)
    orig_data = dict(gateway_service.latest_data)
    orig_cli_ts = dict(gateway_service.last_climate_auto_ts)
    orig_shutoffs = dict(gateway_service.active_irrigation_shutoffs)
    orig_mqtt = gateway_service.mqtt_client
    orig_send_serial = gateway_service.send_serial_command

    sent_cmds = []
    dummy_mqtt = DummyMqtt()

    try:
        db_path = os.path.join(tmp_dir, "auth_fsm.db")
        store = GreenhouseStore(db_path)
        gateway_service.store = store
        gateway_service.serial_conn = DummySerial()
        gateway_service.serial_ready_data = True
        gateway_service.mqtt_client = dummy_mqtt
        gateway_service.last_climate_auto_ts.clear()
        gateway_service.active_irrigation_shutoffs.clear()
        gateway_service._last_control_authority = None
        gateway_service._last_synced_mode_tuple = None
        gateway_service.send_serial_command = lambda cmd: sent_cmds.append(cmd) or True

        gateway_service.actuator_state.update({"fan": False, "fan_speed": 0, "pump": False, "lcd": True, "light": False})
        gateway_service.latest_data.update({
            "master_caps": 1 | 4 | 8 | 16,
            "temp": 36.0,
            "humidity": 38.0,
            "soil": 22.0,
            "ai_state": 1,
            "zone_ai_state": 1,
            "zone_states": {"ZONE_A": {"ai_state": 1, "ai_state_str": "HEAT_STRESS_DRY"}},
        })
        store.upsert_irrigation_rule(
            name="Fallback Soil Rule",
            target_mac="MASTER",
            moisture_threshold=40.0,
            duration_sec=8,
            cooldown_min=1,
            auto_mode=True,
            enabled=True,
        )

        # 1. MANUAL -> local auto disabled, RuleChain-tagged RPC rejected
        store.set_preference("control_mode", "MANUAL")
        gateway_service.is_connected = True
        gateway_service.mqtt_disconnected_since = None
        assert gateway_service.compute_control_authority() == "MANUAL"
        gateway_service.evaluate_irrigation_automation()
        gateway_service.evaluate_climate_automation()
        assert sent_cmds == []
        rc_rej = gateway_service.handle_rpc_command("setStateFAN", {"value": 80, "source": "rulechain"})
        assert isinstance(rc_rej, dict) and rc_rej.get("ignored") is True
        assert sent_cmds == []

        # 2. AUTO + Online -> AUTO_CLOUD (Cloud RuleChain authoritative; Gateway frozen)
        store.set_preference("control_mode", "AUTO")
        auth = gateway_service.reconcile_control_authority(dummy_mqtt)
        assert auth == "AUTO_CLOUD"
        assert any(
            isinstance(p, dict) and (p.get("control_mode") == "AUTO" or any(v.get("control_mode") == "AUTO" for v in p.values() if isinstance(v, dict)))
            for _, p, _ in dummy_mqtt.published
        )
        gateway_service.evaluate_irrigation_automation()
        gateway_service.evaluate_climate_automation()
        assert sent_cmds == []
        rc_ok = gateway_service.handle_rpc_command("setStateFAN", {"value": 80, "source": "rulechain"})
        assert rc_ok is True and "FAN_PWM|80" in sent_cmds
        sent_cmds.clear()

        # 3. AUTO + Offline < grace (5s) -> still AUTO_CLOUD (hysteresis prevents flapping)
        gateway_service.is_connected = False
        now_s = time.time()
        gateway_service.mqtt_disconnected_since = now_s - 5.0
        assert gateway_service.compute_control_authority(now_s) == "AUTO_CLOUD"
        assert gateway_service.reconcile_control_authority(dummy_mqtt, now_s=now_s) == "AUTO_CLOUD"
        gateway_service.evaluate_climate_automation()
        assert sent_cmds == []

        # 4. AUTO + Offline >= grace -> AUTO_EDGE_FALLBACK (logs event & takes local control)
        gateway_service.mqtt_disconnected_since = time.time() - (gateway_service.OFFLINE_FALLBACK_GRACE_SEC + 5.0)
        assert gateway_service.reconcile_control_authority(dummy_mqtt) == "AUTO_EDGE_FALLBACK"
        ev_types = [e["event_type"] for e in store.get_events(limit=20)]
        assert "EDGE_FALLBACK_ACTIVE" in ev_types

        gateway_service.last_climate_auto_ts.clear()
        gateway_service.evaluate_climate_automation()
        assert "FAN_PWM|100" in sent_cmds
        assert "PUMP_ON" in sent_cmds
        sent_cmds.clear()

        gateway_service.evaluate_irrigation_automation()
        assert "PUMP_ON" in sent_cmds and "MASTER" in gateway_service.active_irrigation_shutoffs
        sent_cmds.clear()

        # Verify safety irrigation timer shutoff ALWAYS executes even after switching to MANUAL
        gateway_service.active_irrigation_shutoffs["MASTER"]["stop_ts"] = time.time() - 1.0
        store.set_preference("control_mode", "MANUAL")
        gateway_service.evaluate_irrigation_automation()
        assert "PUMP_OFF" in sent_cmds and "MASTER" not in gateway_service.active_irrigation_shutoffs
        sent_cmds.clear()

        # 5. Reconnect -> restores AUTO_CLOUD & logs CLOUD_AUTHORITY_RESTORED
        store.set_preference("control_mode", "AUTO")
        gateway_service.is_connected = True
        gateway_service.mqtt_disconnected_since = None
        assert gateway_service.reconcile_control_authority(dummy_mqtt) == "AUTO_CLOUD"
        ev_types2 = [e["event_type"] for e in store.get_events(limit=20)]
        assert "CLOUD_AUTHORITY_RESTORED" in ev_types2
        gateway_service.last_climate_auto_ts.clear()
        gateway_service.evaluate_climate_automation()
        assert sent_cmds == []

        # 6. Bidirectional mode sync: RPC + Shared Attributes (Direct & Gateway Sync)
        assert gateway_service.handle_rpc_command("setControlMode", "MANUAL") == "MANUAL"
        assert gateway_service.handle_rpc_command("getControlMode", None) == "MANUAL"
        assert gateway_service.handle_rpc_command("setAutoMode", True) is True
        assert gateway_service.get_control_mode() == "AUTO"

        msg_direct = type("MqttMsg", (), {"topic": "v1/devices/me/attributes", "payload": json.dumps({"control_mode": "MANUAL"}).encode()})()
        gateway_service.on_message(dummy_mqtt, None, msg_direct)
        assert gateway_service.get_control_mode() == "MANUAL"

        msg_gw = type(
            "MqttMsg",
            (),
            {
                "topic": "v1/gateway/attributes",
                "payload": json.dumps({"device": gateway_service.SUB_DEVICE_NAME, "data": {"control_mode": "AUTO"}}).encode(),
            },
        )()
        gateway_service.on_message(dummy_mqtt, None, msg_gw)
        assert gateway_service.get_control_mode() == "AUTO"
    finally:
        gateway_service.store = orig_store
        gateway_service.is_connected = orig_connected
        gateway_service.mqtt_disconnected_since = orig_disconn
        gateway_service._last_control_authority = orig_last_auth
        gateway_service._last_synced_mode_tuple = orig_last_sync
        gateway_service.serial_conn = orig_ser_conn
        gateway_service.serial_ready_data = orig_ser_ready
        gateway_service.actuator_state.clear()
        gateway_service.actuator_state.update(orig_act)
        gateway_service.latest_data.clear()
        gateway_service.latest_data.update(orig_data)
        gateway_service.last_climate_auto_ts.clear()
        gateway_service.last_climate_auto_ts.update(orig_cli_ts)
        gateway_service.active_irrigation_shutoffs.clear()
        gateway_service.active_irrigation_shutoffs.update(orig_shutoffs)
        gateway_service.mqtt_client = orig_mqtt
        gateway_service.send_serial_command = orig_send_serial
        shutil.rmtree(tmp_dir, ignore_errors=True)
    print("[PASS] test_single_control_authority_fsm")


if __name__ == "__main__":
    test_store_lifecycle()
    test_config_and_demo_data()
    test_multinode_slave_fusion_and_rs485()
    test_zones_ext_i2c_rs485_role_and_estop()
    test_gateway_serial_line_processing()
    test_rs485_air_auto_classification()
    test_single_control_authority_fsm()
    print("ALL_GREENHOUSE_OS_QA_PASSED")
