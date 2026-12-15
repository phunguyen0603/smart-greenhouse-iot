"""
End-to-End API & Frontend Contract Tests for the Smart Greenhouse FastAPI Web Dashboard.
Uses an isolated temporary SQLite database so real gateway_buffer.db and config.yaml are untouched.
"""

import os
import shutil
import sys
import tempfile
import time

from fastapi.testclient import TestClient

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATEWAY_DIR = os.path.join(ROOT_DIR, "gateway")
if GATEWAY_DIR not in sys.path:
    sys.path.insert(0, GATEWAY_DIR)

from web_app import create_app  # noqa: E402
from constants import CAPABILITY_FLAGS  # noqa: E402


def test_web_dashboard_routes_and_lifecycle():
    tmp_dir = tempfile.mkdtemp(prefix="gh_web_test_")
    try:
        db_path = os.path.join(tmp_dir, "web_test.db")
        app = create_app(db_path=db_path)
        client = TestClient(app)
        store = app.state.store

        # 1. Serve index HTML and static assets with all 5 Vietnamese tabs
        r_idx = client.get("/")
        assert r_idx.status_code == 200
        html = r_idx.text
        for tab_lbl in [
            "Tổng quan &amp; Điều khiển",
            "Node &amp; Cảm biến",
            "Biểu đồ &amp; AI",
            "Tưới &amp; Cảnh báo",
            "Hệ thống",
            "Dừng khẩn cấp",
        ]:
            assert tab_lbl in html, f"Missing expected UI text: {tab_lbl}"

        assert "/static/app.js?v=6" in html
        assert "ctrl-authority-pill" in html
        assert client.get("/static/styles.css").status_code == 200
        assert client.get("/static/charts.js").status_code == 200
        r_app_js = client.get("/static/app.js")
        assert r_app_js.status_code == 200
        assert "no-cache" in r_app_js.headers.get("cache-control", "").lower()
        app_js_src = r_app_js.text
        assert "const hasLight = caps.has(\"grow_light\") || Boolean(node.light_state) || simMasterFallback || showAllPorts;" in app_js_src
        assert "const simMasterFallback = isMaster && isSim && node.caps_mask === 0;" in app_js_src

        # 2. Snapshot on empty live database
        s_empty = client.get("/api/snapshot?hours=6")
        assert s_empty.status_code == 200
        d_empty = s_empty.json()
        assert d_empty["connection"]["mode"] == "OFFLINE"
        assert d_empty["latest"]["has_valid_climate"] is False
        assert len(d_empty["zones"]) >= 1

        # 3. Demo Mode snapshot & command blocking
        assert client.post("/api/preferences", json={"demo_mode": True}).status_code == 200
        s_demo = client.get("/api/snapshot?hours=6")
        assert s_demo.status_code == 200
        d_demo = s_demo.json()
        assert d_demo["connection"]["mode"] == "DEMO"
        assert d_demo["latest"]["has_valid_climate"] is True
        assert len(d_demo["series"]) >= 24
        assert len(d_demo["slaves"]) >= 1

        cmd_demo = client.post("/api/command", json={"node_id": "Master", "method": "setStateFAN", "params": 60})
        assert cmd_demo.status_code == 400

        # Disable Demo Mode -> test Offline Gateway command honesty (503 + FAILED)
        assert client.post("/api/preferences", json={"demo_mode": False}).status_code == 200
        cmd_off = client.post("/api/command", json={"node_id": "Master", "method": "setStateFAN", "params": 60})
        assert cmd_off.status_code == 503
        assert cmd_off.json()["status"] == "FAILED"

        # 4. Live Gateway heartbeat + telemetry + ESP-NOW Slave + command queueing & E-STOP
        now_ms = int(time.time() * 1000)
        store.update_system_status(
            serial_connected=True,
            serial_ready=True,
            serial_port="COM17",
            mqtt_connected=True,
            coreiot_broker="app.coreiot.io:1883",
            coreiot_mode="DIRECT_DEVICE",
            require_hardware=True,
            master_caps=1 | 2 | 4 | 8 | 16,
            master_soil=58.2,
            master_fan_state=True,
            master_fan_speed=50,
            master_pump_state=False,
            master_lcd_state=True,
            master_light_state=True,
        )
        store.record_telemetry(
            "YoloUNO_Node1",
            now_ms,
            {
                "temperature": 28.4,
                "humidity": 66.5,
                "vpd": 1.29,
                "tinyml_state": 0,
                "tinyml_state_str": "OPTIMAL",
                "predicted_temp_60m": 29.1,
                "predicted_vpd_60m": 1.42,
                "fan_state": True,
                "pump_state": False,
                "light_state": True,
            },
            zone_id="ZONE_A",
        )
        store.sync_espnow_slaves([
            {
                "id": "Slave-01",
                "mac": "10:20:BA:11:22:33",
                "online": True,
                "caps": 1 | CAPABILITY_FLAGS["soil"] | CAPABILITY_FLAGS["fan"] | CAPABILITY_FLAGS["pump"] | CAPABILITY_FLAGS["grow_light"],
                "temp": 27.9,
                "humi": 68.0,
                "soil": 49.0,
                "fan": False,
                "fan_speed": 0,
                "pump": False,
                "lcd": True,
                "light": True,
            }
        ])

        s_live = client.get("/api/snapshot?hours=1")
        assert s_live.status_code == 200
        d_live = s_live.json()
        assert d_live["connection"]["mode"] == "LIVE"
        assert d_live["latest"]["has_valid_climate"] is True
        assert abs(d_live["latest"]["temperature"] - 28.4) < 0.05
        assert len(d_live["slaves"]) == 1
        assert "grow_light" in d_live["slaves"][0]["caps_list"]
        assert d_live["slaves"][0]["light_state"] is True

        # Master partial capabilities (only fan=4 | pump=8 -> caps=12): no false grow_light/lcd
        store.update_system_status(
            serial_connected=True,
            serial_ready=True,
            serial_port="COM17",
            mqtt_connected=True,
            coreiot_broker="app.coreiot.io:1883",
            coreiot_mode="DIRECT_DEVICE",
            require_hardware=True,
            master_caps=12,
            master_soil=0.0,
            master_fan_state=False,
            master_fan_speed=0,
            master_pump_state=False,
            master_lcd_state=True,
            master_light_state=False,
        )
        d_partial = client.get("/api/snapshot?hours=1").json()
        assert d_partial["master"]["caps_mask"] == 12
        assert set(d_partial["master"]["caps_list"]) == {"fan", "pump"}

        # Preferences fast refresh_sec=1
        assert client.post("/api/preferences", json={"refresh_sec": 1}).status_code == 200
        assert client.get("/api/snapshot?hours=1").json()["preferences"]["refresh_sec"] == 1

        # Control mode -> MANUAL / AUTO_CLOUD transitions (100% CoreIOT RuleChain) & EMERGENCY_STOP forces MANUAL
        assert d_live["connection"]["control_authority"] == "MANUAL"
        r_auto = client.post("/api/control-mode", json={"mode": "AUTO"})
        assert r_auto.status_code == 200
        assert r_auto.json()["control_authority"] == "AUTO_CLOUD"

        store.update_system_status(
            serial_connected=True,
            serial_ready=True,
            serial_port="COM17",
            mqtt_connected=True,
            coreiot_broker="app.coreiot.io:1883",
            coreiot_mode="DIRECT_DEVICE",
            require_hardware=True,
            master_caps=1 | 2 | 4 | 8 | 16,
            master_soil=58.2,
            master_fan_state=True,
            master_fan_speed=50,
            master_pump_state=False,
            master_lcd_state=True,
            master_light_state=True,
            control_authority="AUTO_CLOUD",
        )
        assert client.get("/api/snapshot").json()["connection"]["control_authority"] == "AUTO_CLOUD"

        store.update_system_status(
            serial_connected=True,
            serial_ready=True,
            serial_port="COM17",
            mqtt_connected=False,
            coreiot_broker="app.coreiot.io:1883",
            coreiot_mode="DIRECT_DEVICE",
            require_hardware=True,
            master_caps=1 | 2 | 4 | 8 | 16,
            master_soil=58.2,
            master_fan_state=True,
            master_fan_speed=50,
            master_pump_state=False,
            master_lcd_state=True,
            master_light_state=True,
            control_authority="AUTO_CLOUD",
        )
        assert client.get("/api/snapshot").json()["connection"]["control_authority"] == "AUTO_CLOUD"

        cmd_slave_light = client.post(
            "/api/command",
            json={"node_id": "10:20:BA:11:22:33", "method": "SLAVE_CMD", "params": {"mac": "10:20:BA:11:22:33", "target": "light", "state": 1}},
        )
        assert cmd_slave_light.status_code == 200
        light_cmd_id = cmd_slave_light.json()["command_id"]
        store.pop_pending_commands()
        store.reconcile_commands(
            {"fan": True, "fan_speed": 50, "pump": False, "lcd": True, "light": True},
            [{"mac": "10:20:BA:11:22:33", "online": True, "fan": False, "fan_speed": 0, "pump": False, "lcd": True, "light": True}],
        )
        recent_cmds = {c["id"]: c for c in store.get_recent_commands(limit=5)}
        assert recent_cmds[light_cmd_id]["status"] == "CONFIRMED"

        cmd_ok = client.post("/api/command", json={"node_id": "Master", "method": "setStateFAN", "params": 80})
        assert cmd_ok.status_code == 200
        assert cmd_ok.json()["status"] == "PENDING"

        cmd_estop = client.post(
            "/api/command",
            json={"node_id": "ALL_NODES", "method": "EMERGENCY_STOP", "params": {"all_off": True}, "switch_manual": True},
        )
        assert cmd_estop.status_code == 200
        snap_after_estop = client.get("/api/snapshot").json()
        assert snap_after_estop["preferences"]["control_mode"] == "MANUAL"
        assert snap_after_estop["connection"]["control_authority"] == "MANUAL"

        # 5. Irrigation Rules CRUD + Toggle
        r_irr = client.post(
            "/api/irrigation/rules",
            json={
                "name": "Rule Test",
                "target_mac": "10:20:BA:11:22:33",
                "moisture_threshold": 36.0,
                "duration_sec": 10,
                "cooldown_min": 20,
                "schedule_time": "06:30",
                "schedule_enabled": True,
                "auto_mode": True,
            },
        )
        assert r_irr.status_code == 200
        rid = r_irr.json()["id"]
        irr_list = client.get("/api/irrigation").json()
        assert irr_list["summary"]["enabled_count"] == 1

        assert client.post(f"/api/irrigation/rules/{rid}/toggle").json()["enabled"] is False
        assert client.delete(f"/api/irrigation/rules/{rid}").status_code == 200

        # 6. Alerts filter, ack, CSV export
        store.record_event("Master", "MASTER-ZONE-A", "THRESHOLD_WARN", "WARNING", "Test warning alert")
        al = client.get("/api/alerts?ack=UNREAD").json()
        assert al["unack_count"] >= 1
        first_ev_id = al["events"][0]["id"]
        assert client.post(f"/api/alerts/{first_ev_id}/ack").status_code == 200
        assert client.post("/api/alerts/ack-all").status_code == 200
        csv_res = client.get("/api/alerts/export.csv")
        assert csv_res.status_code == 200
        assert "Timestamp,Node,Event Type" in csv_res.text

        # 7. Multi-Zone CRUD (numeric crop profile thresholds!) + Node assignment
        z_create = client.post(
            "/api/zones",
            json={
                "zone_id": "ZONE_B",
                "name": "Zone B · Dâu tây",
                "crop_profile": "Strawberry (Dâu tây)",
                "fusion_mode": "average",
            },
        )
        assert z_create.status_code == 200
        zb = next(z for z in z_create.json()["zones"] if z["zone_id"] == "ZONE_B")
        assert zb["temp_low"] == 18.0 and zb["temp_high"] == 25.0
        assert zb["vpd_low"] == 0.7 and zb["vpd_high"] == 1.1

        assert client.post("/api/nodes/zone", json={"node_id": "10:20:BA:11:22:33", "zone_id": "ZONE_B"}).status_code == 200
        assert client.delete("/api/zones/ZONE_A").status_code == 400
        assert client.delete("/api/zones/ZONE_B").status_code == 200

        # 8. Settings read & token masking
        r_set = client.get("/api/settings")
        assert r_set.status_code == 200
        set_data = r_set.json()
        assert "access_token" not in set_data["coreiot"]
        assert "masked_token" in set_data["coreiot"]

        # 9. AI endpoint returns structured response even when key missing (no crash)
        r_ai = client.post("/api/ai/analyze", json={"zone_id": "ZONE_A", "api_key": "", "question": "Kiểm tra VPD"})
        assert r_ai.status_code == 200
        assert "content" in r_ai.json()

    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    print("[PASS] test_web_dashboard_routes_and_lifecycle")


if __name__ == "__main__":
    test_web_dashboard_routes_and_lifecycle()
    print("ALL_WEB_DASHBOARD_TESTS_PASSED")
