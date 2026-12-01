"""
End-to-End QA Suite for GREENHOUSE OS:
1. SQLite system_status freshness, command confirmation lifecycle (PENDING->SENT->CONFIRMED/FAILED/TIMEOUT),
   irrigation rules/logs, and user preferences.
2. Config manager masking and Altair chart generation.
3. Streamlit AppTest navigation across all 7 GREENHOUSE OS modules with zero exceptions.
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
from ui.config_manager import mask_token, load_gateway_config  # noqa: E402
from ui.demo_data import generate_demo_telemetry, generate_demo_slaves  # noqa: E402
from ui.charts import (  # noqa: E402
    render_climate_chart,
    render_vpd_chart,
    render_metric_chart,
    render_forecast_chart,
    render_event_bar_chart,
)
from ui.tokens import MODULES  # noqa: E402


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
        cmd_master_pwm = store.enqueue_command("Master", "setStateFAN", 70)
        cmd_master_lcd = store.enqueue_command("Master", "setStateLCD", False)
        cmd_fail = store.enqueue_command("Master", "setStatePUMP", True)
        popped = store.pop_pending_commands()
        assert len(popped) == 4

        store.mark_command_status(cmd_fail, "FAILED", "USB Serial disconnected")
        store.reconcile_commands(
            {"fan": True, "fan_speed": 70, "pump": False, "lcd": False, "light": True},
            [{"mac": "AA:BB:CC:11:22:33", "online": True, "fan": True, "fan_speed": 60, "pump": False, "lcd": True}],
            timeout_ms=5000,
        )
        recent = {r["id"]: r for r in store.get_recent_commands(limit=10)}
        assert recent[cmd_ok]["status"] == "CONFIRMED"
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


def test_config_and_charts():
    assert mask_token("abcdefghijklmnop") == "abcd••••••••mnop"
    assert mask_token("YOUR_COREIOT_ACCESS_TOKEN_HERE") == "Not configured"
    cfg = load_gateway_config()
    assert "ai" in cfg and "coreiot" in cfg

    demo_df = generate_demo_telemetry(hours=4)
    slaves = generate_demo_slaves()
    assert len(demo_df) >= 24 and len(slaves) == 1

    assert render_climate_chart(demo_df) is not None
    assert render_vpd_chart(demo_df) is not None
    assert render_metric_chart(demo_df, "temperature", "Temp", 18, 33) is not None
    assert render_forecast_chart(demo_df) is not None
    assert render_event_bar_chart([{"event_type": "HEAT_STRESS"}, {"event_type": "ACTUATOR_RPC"}]) is not None
    print("[PASS] test_config_and_charts")


def test_streamlit_apptest_all_routes():
    from streamlit.testing.v1 import AppTest

    app_path = os.path.join(GATEWAY_DIR, "dashboard_app.py")
    at = AppTest.from_file(app_path, default_timeout=15)
    at.run()
    assert not at.exception, f"Initial overview load failed: {at.exception}"

    for mod_key, mod_title, _ in MODULES:
        btn_matches = [b for b in at.sidebar.button if b.key == f"nav_sb_{mod_key}"]
        assert btn_matches, f"Missing sidebar navigation button for {mod_key}"
        btn_matches[0].click().run()
        assert not at.exception, f"Module '{mod_title}' raised exception: {at.exception}"

    print(f"[PASS] test_streamlit_apptest_all_routes ({len(MODULES)}/7 modules verified)")


if __name__ == "__main__":
    test_store_lifecycle()
    test_config_and_charts()
    test_streamlit_apptest_all_routes()
    print("ALL_GREENHOUSE_OS_QA_PASSED")
