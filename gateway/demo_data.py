"""
Explicit Demo / Development synthetic dataset generator.
NEVER used automatically when Demo Mode is disabled.
"""

import math
import time
import numpy as np
import pandas as pd


def generate_demo_telemetry(hours: int = 6) -> pd.DataFrame:
    points = max(24, hours * 12)
    now = time.time()
    step_sec = (hours * 3600) / points
    timestamps = [now - (points - 1 - i) * step_sec for i in range(points)]

    temps = []
    humis = []
    vpds = []
    ai_states = []
    ai_strs = []
    pred_temps = []
    pred_vpds = []

    for i in range(points):
        phase = i / max(1, points - 1) * math.pi * 2.0
        t = 27.2 + 3.4 * math.sin(phase - 0.6)
        h = 74.0 - 9.0 * math.sin(phase - 0.6)
        vp_sat = 0.61078 * math.exp((17.27 * t) / (t + 237.3))
        vpd = max(0.0, vp_sat * (1.0 - h / 100.0))

        if t > 33.0 or vpd > 1.8:
            st_i, st_s = 1, "HEAT_STRESS_DRY"
        elif h > 88.0 or vpd < 0.45:
            st_i, st_s = 2, "DISEASE_MOLD_RISK"
        else:
            st_i, st_s = 0, "OPTIMAL"

        temps.append(round(t, 2))
        humis.append(round(h, 2))
        vpds.append(round(vpd, 3))
        ai_states.append(st_i)
        ai_strs.append(st_s)
        pred_temps.append(round(t + 0.4 * math.cos(phase), 2))
        pred_vpds.append(round(max(0.1, vpd + 0.05 * math.cos(phase)), 3))

    return pd.DataFrame({
        "timestamp": pd.to_datetime(timestamps, unit="s"),
        "node_id": ["DEMO_YoloUNO_Node1"] * points,
        "temperature": temps,
        "humidity": humis,
        "vpd": vpds,
        "ai_state": ai_states,
        "ai_state_str": ai_strs,
        "predicted_temp_60m": pred_temps,
        "predicted_vpd_60m": pred_vpds,
        "thermal_shock_risk": [0] * points,
        "dew_risk": [0] * points,
        "fan_state": [1 if t > 29.0 else 0 for t in temps],
        "pump_state": [0] * points,
        "light_state": [1] * points,
    })


def generate_demo_slaves() -> list:
    now_ms = int(time.time() * 1000)
    return [
        {
            "mac": "DEMO:AA:BB:11:22:01",
            "device_id": "Demo-Slave-ZoneA",
            "online": 1,
            "caps_mask": 1 | 2 | 4 | 8 | 16,
            "temperature": 27.6,
            "humidity": 68.4,
            "soil_moisture": 54.0,
            "fan_state": 1,
            "fan_speed": 40,
            "pump_state": 0,
            "lcd_state": 1,
            "updated_at_ms": now_ms,
        }
    ]
