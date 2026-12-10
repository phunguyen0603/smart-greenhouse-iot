"""
Multi-node greenhouse zone & sensor fusion resolver for the FastAPI Web Dashboard (`gateway/web_app.py`).
"""

import math
import time
import pandas as pd

try:
    from .constants import CAPABILITY_FLAGS
except ImportError:
    from constants import CAPABILITY_FLAGS


def calc_vpd_kpa(temp_c: float, humi_pct: float) -> float:
    svp = 0.61078 * math.exp((17.27 * temp_c) / (temp_c + 237.3))
    return max(0.0, svp * (1.0 - humi_pct / 100.0))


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


def rs485_is_air(rs485_obj, role_pref: str = "auto", has_dht: bool = False) -> bool:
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
    # Older firmware classified 2-register RS485 Air Temp/Humi probes as type=3;
    # treat them as Air climate when EC/pH/NPK are absent and no DHT20 is attached.
    if role_pref == "auto" and t_id == 3 and not has_dht and not _rs485_has_soil_chemistry(rs485_obj):
        return True
    return False


def rs485_is_soil(rs485_obj, role_pref: str = "auto", has_dht: bool = False) -> bool:
    if not isinstance(rs485_obj, dict):
        return False
    detected = bool(rs485_obj.get("detected", False)) or int(rs485_obj.get("type", 0) or 0) > 0
    if not detected:
        return False
    if rs485_is_air(rs485_obj, role_pref=role_pref, has_dht=has_dht):
        return False
    t_id = int(rs485_obj.get("type", 0) or 0)
    name = str(rs485_obj.get("name") or rs485_obj.get("type_name") or "").lower()
    return ("soil" in name) or t_id in (1, 2, 3, 4)


def classify_climate_state(temp_c: float, humi_pct: float, vpd_kpa: float, config: dict = None):
    if temp_c < 5.0 or humi_pct < 5.0:
        return 0, "OPTIMAL"
    ai_cfg = (config or {}).get("ai", {})
    t_high = float(ai_cfg.get("temp_high_threshold", 33.0))
    h_high = float(ai_cfg.get("humi_high_threshold", 88.0))
    h_low = float(ai_cfg.get("humi_low_threshold", 45.0))
    v_high = float(ai_cfg.get("vpd_high_threshold", 1.80))
    v_low = float(ai_cfg.get("vpd_low_threshold", 0.45))
    if temp_c > t_high or humi_pct < h_low or vpd_kpa > v_high:
        return 1, "HEAT_STRESS_DRY"
    if humi_pct > h_high or vpd_kpa < v_low:
        return 2, "DISEASE_MOLD_RISK"
    return 0, "OPTIMAL"


def build_fusion_options(slaves: list) -> list:
    opts = ["auto", "average", "node:Master-YoloUNO"]
    for s in slaves or []:
        mac = str(s.get("mac", "")).strip()
        if mac:
            opts.append(f"node:{mac}")
    return opts


def format_fusion_label(mode: str, slaves: list) -> str:
    if mode == "auto":
        return "Auto (Master -> Slave Fallback)"
    if mode == "average":
        return "Zone Average (All Active Nodes)"
    if mode == "node:Master-YoloUNO":
        return "Node Only: Master-YoloUNO"
    if mode.startswith("node:"):
        mac = mode[5:]
        for s in slaves or []:
            if s.get("mac") == mac:
                return f"Node Only: {s.get('device_id') or mac}"
        return f"Node Only: {mac}"
    return mode


def format_fusion_label_vi(mode: str, slaves: list) -> str:
    if mode == "auto":
        return "Tự động (Master → Slave dự phòng)"
    if mode == "average":
        return "Trung bình vùng (Mọi Node online)"
    if mode == "node:Master-YoloUNO":
        return "Chỉ Node: Master-YoloUNO"
    if mode.startswith("node:"):
        mac = mode[5:]
        for s in slaves or []:
            if s.get("mac") == mac:
                return f"Chỉ Node: {s.get('device_id') or mac}"
        return f"Chỉ Node: {mac}"
    return mode


def _build_df_from_node_rows(rows: list, source_name: str, config: dict = None) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    records = []
    for r in rows:
        temp_v = r.get("temperature")
        humi_v = r.get("humidity")
        if temp_v is None or humi_v is None or float(temp_v) < 5.0 or float(humi_v) < 5.0:
            continue
        t_f = float(temp_v)
        h_f = float(humi_v)
        v_f = float(r.get("vpd")) if r.get("vpd") is not None else round(calc_vpd_kpa(t_f, h_f), 3)
        ai_i, ai_s = classify_climate_state(t_f, h_f, v_f, config)
        records.append({
            "node_id": r.get("node_id"),
            "ts_ms": int(r.get("ts_ms", 0)),
            "timestamp": pd.to_datetime(int(r.get("ts_ms", 0)), unit="ms"),
            "temperature": round(t_f, 2),
            "humidity": round(h_f, 2),
            "vpd": round(v_f, 3),
            "soil_moisture": r.get("soil_moisture"),
            "ai_state": ai_i,
            "ai_state_str": ai_s,
            "predicted_temp_60m": round(t_f, 2),
            "predicted_humi_60m": round(h_f, 2),
            "predicted_vpd_60m": round(v_f, 3),
            "thermal_shock_risk": 0,
            "dew_risk": 0,
            "fan_state": 0,
            "pump_state": 0,
            "light_state": 1,
            "telemetry_source": source_name,
        })
    return pd.DataFrame(records)


def evaluate_connection_state(df, has_rows: bool, sys_status: dict, demo_mode: bool) -> dict:
    """Return pure connection health dictionary without HTML markup."""
    if demo_mode:
        return {
            "mode": "DEMO",
            "is_live": False,
            "summary": "Đang bật chế độ Demo (dữ liệu mô phỏng — không gửi lệnh ra phần cứng thật).",
            "summary_en": "Explicit synthetic demonstration dataset active (no real hardware altered).",
        }

    gw_online = bool(sys_status.get("gateway_online"))
    serial_ready = bool(sys_status.get("serial_ready"))
    serial_conn = bool(sys_status.get("serial_connected"))

    if gw_online and (serial_ready or not sys_status.get("require_hardware", True)):
        return {
            "mode": "LIVE",
            "is_live": True,
            "summary": "Gateway đang hoạt động và nhận dữ liệu thời gian thực.",
            "summary_en": "Gateway service active and streaming telemetry.",
        }

    if gw_online and not serial_ready:
        msg_vi = (
            "Gateway đang chạy, chờ dữ liệu từ cổng USB Serial Master."
            if serial_conn
            else "Gateway đang chạy — cáp USB ESP32 Master chưa kết nối."
        )
        msg_en = (
            "Gateway running, waiting for Master USB Serial telemetry."
            if serial_conn
            else "Gateway running — Master ESP32 USB cable disconnected."
        )
        return {
            "mode": "WAIT_SERIAL",
            "is_live": False,
            "summary": msg_vi,
            "summary_en": msg_en,
        }

    if has_rows and df is not None and not df.empty:
        latest_ts = df["timestamp"].iloc[-1]
        age_s = max(0, int(time.time() - latest_ts.timestamp()))
        return {
            "mode": "OFFLINE",
            "is_live": False,
            "summary": f"PC Gateway ngoại tuyến. Đang hiển thị bản ghi gần nhất ({age_s} giây trước).",
            "summary_en": f"Gateway service disconnected. Showing last recorded snapshot ({age_s}s ago).",
        }

    return {
        "mode": "OFFLINE",
        "is_live": False,
        "summary": "Chưa có dữ liệu trực tiếp. Hãy chạy gateway_service.py hoặc bật Chế độ Demo trong Hệ thống.",
        "summary_en": "No live telemetry yet. Start gateway_service.py or enable Demo Preview in System Settings.",
    }


def resolve_zone_state(
    store,
    df,
    has_rows: bool,
    sys_status: dict,
    slaves: list,
    demo_mode: bool,
    fusion_mode: str = "auto",
    config: dict = None,
    zone_id: str = "ZONE_A",
) -> dict:
    """Compute unified multi-node zone snapshot & cleaned DataFrame across Master + Slaves for zone_id."""
    m_caps = int(sys_status.get("master_caps", 0))
    m_rs485 = sys_status.get("master_rs485")
    m_online = bool(sys_status.get("serial_ready")) or demo_mode
    role_pref = "auto" if demo_mode else str(store.get_preference("rs485_2reg_role", "auto") or "auto").lower()
    zone_map = {} if demo_mode else store.get_node_zone_map()
    zone_cfg = {} if demo_mode else (store.get_zone(zone_id) or {})

    if zone_cfg and not demo_mode:
        eff_cfg = {
            **(config or {}),
            "ai": {
                **((config or {}).get("ai", {})),
                "temp_high_threshold": zone_cfg.get("temp_high", 33.0),
                "temp_low_threshold": zone_cfg.get("temp_low", 18.0),
                "humi_high_threshold": zone_cfg.get("humi_high", 88.0),
                "humi_low_threshold": zone_cfg.get("humi_low", 45.0),
                "vpd_high_threshold": zone_cfg.get("vpd_high", 1.80),
                "vpd_low_threshold": zone_cfg.get("vpd_low", 0.45),
            },
        }
    else:
        eff_cfg = config

    if demo_mode:
        m_has_dht = True
        m_soil = float(sys_status.get("master_soil", 0.0)) if (m_caps & CAPABILITY_FLAGS["soil"]) else None
        m_lux = float(sys_status.get("master_lux", 0.0)) if (m_caps & CAPABILITY_FLAGS["light_lux"]) else None
        m_co2 = float(sys_status.get("master_co2", 0.0)) if (m_caps & CAPABILITY_FLAGS["co2"]) else None
    else:
        m_has_dht = bool(m_caps & CAPABILITY_FLAGS["dht20"])
        if m_caps & CAPABILITY_FLAGS["soil"]:
            m_soil = float(sys_status.get("master_soil", 0.0))
        elif rs485_is_soil(m_rs485, role_pref, has_dht=m_has_dht):
            m_soil = float(m_rs485.get("moist", 0.0))
        else:
            m_soil = None
        m_lux = float(sys_status.get("master_lux", 0.0)) if (m_caps & CAPABILITY_FLAGS["light_lux"]) else None
        m_co2 = float(sys_status.get("master_co2", 0.0)) if ((m_caps & CAPABILITY_FLAGS["co2"]) and float(sys_status.get("master_co2", 0.0)) > 0) else None

    latest_per_node = {} if demo_mode else store.get_latest_node_snapshots()

    all_node_summaries = []
    m_snap = None
    for nid, snap in latest_per_node.items():
        if snap.get("node_name") == "Master-YoloUNO" or nid == "YoloUNO_Node1":
            m_snap = snap
            break

    m_temp = None
    m_humi = None
    m_vpd = None
    if demo_mode and df is not None and not df.empty:
        m_temp = float(df.iloc[-1]["temperature"])
        m_humi = float(df.iloc[-1]["humidity"])
        m_vpd = float(df.iloc[-1]["vpd"])
    elif m_online:
        if rs485_is_air(m_rs485, role_pref, has_dht=m_has_dht) and not m_has_dht and float(m_rs485.get("temp", 0.0)) >= 5.0 and float(m_rs485.get("moist", 0.0)) >= 5.0:
            m_temp = float(m_rs485["temp"])
            m_humi = float(m_rs485["moist"])
            m_vpd = round(calc_vpd_kpa(m_temp, m_humi), 3)
        elif m_has_dht and m_snap and m_snap.get("temperature") is not None and float(m_snap["temperature"]) >= 5.0:
            m_temp = float(m_snap["temperature"])
            m_humi = float(m_snap["humidity"])
            m_vpd = float(m_snap.get("vpd") or calc_vpd_kpa(m_temp, m_humi))
        elif m_has_dht and df is not None and not df.empty and float(df.iloc[-1]["temperature"]) >= 5.0:
            m_temp = float(df.iloc[-1]["temperature"])
            m_humi = float(df.iloc[-1]["humidity"])
            m_vpd = float(df.iloc[-1]["vpd"])

    m_zone = zone_map.get("Master-YoloUNO") or (zone_map.get(m_snap["node_id"]) if m_snap else None) or "ZONE_A"
    m_rs_out = (
        {**m_rs485, "role": "air" if rs485_is_air(m_rs485, role_pref, has_dht=m_has_dht) else "soil"}
        if (m_online and isinstance(m_rs485, dict))
        else None
    )
    all_node_summaries.append({
        "node_id": "Master-YoloUNO",
        "device_id": "Master-YoloUNO",
        "zone_id": m_zone,
        "is_master": True,
        "online": m_online,
        "caps_mask": m_caps,
        "temp": m_temp,
        "humi": m_humi,
        "vpd": m_vpd,
        "soil": m_soil if m_online else None,
        "lux": m_lux if m_online else None,
        "co2": m_co2 if m_online else None,
        "rs485": m_rs_out,
    })

    for s in slaves or []:
        s_on = bool(s.get("online"))
        s_caps = int(s.get("caps_mask", 0))
        s_rs = s.get("rs485")
        t_raw = float(s.get("temperature", 0.0))
        h_raw = float(s.get("humidity", 0.0))
        s_has_dht = bool(s_caps & CAPABILITY_FLAGS["dht20"]) and t_raw >= 5.0 and h_raw >= 5.0
        st_v, sh_v, sv_v = None, None, None
        if s_on:
            if s_has_dht:
                st_v, sh_v = t_raw, h_raw
                sv_v = round(calc_vpd_kpa(st_v, sh_v), 3)
            elif rs485_is_air(s_rs, role_pref, has_dht=s_has_dht) and float(s_rs.get("temp", 0.0)) >= 5.0 and float(s_rs.get("moist", 0.0)) >= 5.0:
                st_v, sh_v = float(s_rs["temp"]), float(s_rs["moist"])
                sv_v = round(calc_vpd_kpa(st_v, sh_v), 3)
        if s_on and (s_caps & CAPABILITY_FLAGS["soil"]):
            s_soil = float(s.get("soil_moisture", 0.0))
        elif s_on and rs485_is_soil(s_rs, role_pref, has_dht=s_has_dht):
            s_soil = float(s_rs.get("moist", 0.0))
        else:
            s_soil = None
        s_lux = float(s.get("lux", 0.0)) if (s_on and (s_caps & CAPABILITY_FLAGS["light_lux"])) else None
        s_co2 = float(s.get("co2", 0.0)) if (s_on and (s_caps & CAPABILITY_FLAGS["co2"]) and float(s.get("co2", 0.0)) > 0) else None
        s_rs_out = (
            {**s_rs, "role": "air" if rs485_is_air(s_rs, role_pref, has_dht=s_has_dht) else "soil"}
            if (s_on and isinstance(s_rs, dict))
            else None
        )
        all_node_summaries.append({
            "node_id": s["mac"],
            "device_id": s.get("device_id") or s["mac"],
            "zone_id": zone_map.get(s["mac"], "ZONE_A"),
            "is_master": False,
            "online": s_on,
            "caps_mask": s_caps,
            "temp": st_v,
            "humi": sh_v,
            "vpd": sv_v,
            "soil": s_soil,
            "lux": s_lux,
            "co2": s_co2,
            "rs485": s_rs_out,
            "updated_at_ms": int(s.get("updated_at_ms", 0)),
        })

    node_summaries = [n for n in all_node_summaries if n["zone_id"] == zone_id] if (zone_id and not demo_mode) else list(all_node_summaries)

    out_df = df.copy() if (df is not None and not df.empty) else pd.DataFrame()
    active_source = str(sys_status.get("active_source", "") or "").strip() if zone_id == "ZONE_A" else ""

    if demo_mode:
        active_source = "Master-YoloUNO + Demo Slave"
    elif fusion_mode == "node:Master-YoloUNO":
        active_source = "Master-YoloUNO" if m_temp is not None else "Master-YoloUNO (No Air Sensor)"
        m_node_id = m_snap["node_id"] if m_snap else None
        if m_node_id:
            n_df = _build_df_from_node_rows(store.get_recent_node_telemetry(node_id=m_node_id, limit=360), "Master-YoloUNO", eff_cfg)
            if not n_df.empty:
                out_df = n_df
        if m_temp is None:
            out_df = pd.DataFrame()
    elif fusion_mode.startswith("node:"):
        target_mac = fusion_mode[5:].strip()
        picked = next((n for n in all_node_summaries if n["node_id"] == target_mac), None)
        p_name = picked["device_id"] if picked else target_mac
        active_source = p_name
        n_df = _build_df_from_node_rows(store.get_recent_node_telemetry(node_id=target_mac, limit=360), p_name, eff_cfg)
        if not n_df.empty:
            out_df = n_df
        elif picked and picked["online"] and picked["temp"] is not None:
            out_df = _build_df_from_node_rows([{
                "node_id": target_mac,
                "ts_ms": picked.get("updated_at_ms") or int(time.time() * 1000),
                "temperature": picked["temp"],
                "humidity": picked["humi"],
                "vpd": picked["vpd"],
            }], p_name, eff_cfg)
        else:
            out_df = pd.DataFrame()
    else:
        clim_nodes = [n for n in node_summaries if n["online"] and n["temp"] is not None and n["humi"] is not None]
        if not out_df.empty and clim_nodes:
            valid_rows = out_df[out_df["temperature"] >= 5.0]
            if not valid_rows.empty:
                out_df = valid_rows.copy()
        elif not clim_nodes and not fusion_mode.startswith("node:"):
            out_df = pd.DataFrame()
        if clim_nodes:
            m_node = next((n for n in clim_nodes if n["is_master"]), None)
            if fusion_mode == "average":
                eff_t = round(sum(n["temp"] for n in clim_nodes) / len(clim_nodes), 2)
                eff_h = round(sum(n["humi"] for n in clim_nodes) / len(clim_nodes), 2)
                eff_v = round(calc_vpd_kpa(eff_t, eff_h), 3)
                calc_source = clim_nodes[0]["device_id"] if len(clim_nodes) == 1 else f"Zone Avg ({len(clim_nodes)} Nodes)"
            else:
                if m_node is not None:
                    eff_t, eff_h = m_node["temp"], m_node["humi"]
                    eff_v = m_node["vpd"] or round(calc_vpd_kpa(eff_t, eff_h), 3)
                    calc_source = "Master-YoloUNO"
                else:
                    s_clim = [n for n in clim_nodes if not n["is_master"]]
                    eff_t = round(sum(n["temp"] for n in s_clim) / len(s_clim), 2)
                    eff_h = round(sum(n["humi"] for n in s_clim) / len(s_clim), 2)
                    eff_v = round(calc_vpd_kpa(eff_t, eff_h), 3)
                    calc_source = s_clim[0]["device_id"] if len(s_clim) == 1 else f"Slaves Avg ({len(s_clim)} Nodes)"

            if not active_source or fusion_mode == "average" or out_df.empty or float(out_df.iloc[-1]["temperature"]) < 5.0:
                active_source = calc_source

            needs_overlay = out_df.empty or float(out_df.iloc[-1]["temperature"]) < 5.0
            if not needs_overlay and fusion_mode == "average" and len(clim_nodes) > 1:
                if abs(float(out_df.iloc[-1]["temperature"]) - eff_t) > 0.25 and "Avg" not in str(active_source):
                    needs_overlay = True
            if needs_overlay:
                ts_now = max([int(n.get("updated_at_ms", 0)) for n in clim_nodes if n.get("updated_at_ms")] or [int(time.time() * 1000)])
                live_df = _build_df_from_node_rows([{
                    "node_id": clim_nodes[0]["node_id"],
                    "ts_ms": ts_now,
                    "temperature": eff_t,
                    "humidity": eff_h,
                    "vpd": eff_v,
                }], calc_source, eff_cfg)
                if out_df.empty or float(out_df.iloc[-1]["temperature"]) < 5.0:
                    out_df = live_df
                else:
                    out_df = pd.concat([out_df, live_df], ignore_index=True)

    has_valid_climate = bool(
        not out_df.empty
        and float(out_df.iloc[-1]["temperature"]) >= 5.0
        and float(out_df.iloc[-1]["humidity"]) >= 5.0
    )

    if fusion_mode.startswith("node:"):
        target_id = fusion_mode[5:].strip()
        scope_nodes = [n for n in all_node_summaries if n["node_id"] == target_id and n["online"]]
    else:
        scope_nodes = [n for n in node_summaries if n["online"]]

    soil_vals = [(n["device_id"], n["soil"]) for n in scope_nodes if n["soil"] is not None]
    soil_avg = (sum(v for _, v in soil_vals) / len(soil_vals)) if soil_vals else None
    soil_source = (
        f"{soil_vals[0][0]}" if len(soil_vals) == 1
        else (f"{len(soil_vals)} Soil Probes Avg" if len(soil_vals) > 1 else "Not Installed")
    )

    lux_vals = [n["lux"] for n in scope_nodes if n.get("lux") is not None]
    lux_avg = round(sum(lux_vals) / len(lux_vals), 1) if lux_vals else None
    co2_vals = [n["co2"] for n in scope_nodes if n.get("co2") is not None]
    co2_avg = round(sum(co2_vals) / len(co2_vals), 0) if co2_vals else None

    all_rs485 = [(n["device_id"], n["rs485"]) for n in scope_nodes if isinstance(n.get("rs485"), dict)]
    if not all_rs485 and fusion_mode.startswith("node:"):
        all_rs485 = [(n["device_id"], n["rs485"]) for n in all_node_summaries if n["online"] and isinstance(n.get("rs485"), dict)]

    return {
        "zone_id": zone_id,
        "df": out_df,
        "has_valid_climate": has_valid_climate,
        "active_source": active_source or ("Master-YoloUNO" if m_has_dht else "No Climate Sensor"),
        "soil_avg": soil_avg,
        "soil_source": soil_source,
        "lux_avg": lux_avg,
        "co2_avg": co2_avg,
        "all_rs485": all_rs485,
        "node_summaries": node_summaries,
        "all_node_summaries": all_node_summaries,
        "m_has_dht": m_has_dht,
        "m_soil": m_soil,
    }
