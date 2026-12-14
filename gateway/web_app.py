"""
GREENHOUSE OS — FastAPI Web Dashboard Backend
Clean Swiss Precision Lab web server sharing SQLite/MQTT/AI state with gateway_service.py.
Run directly: python gateway/web_app.py
Or with uvicorn: uvicorn gateway.web_app:app --host 0.0.0.0 --port 8080
"""

import asyncio
import csv
import io
import math
import os
import re
import sys
import time
from datetime import datetime
from typing import Any, Optional

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from greenhouse_db import GreenhouseStore  # noqa: E402
from llm_assistant import CROP_PROFILES, analyze_greenhouse_state, get_crop_profile  # noqa: E402
from config_manager import get_active_config_path, load_gateway_config, mask_token, save_settings_to_config  # noqa: E402
from demo_data import generate_demo_slaves, generate_demo_telemetry  # noqa: E402
from constants import CAPABILITY_FLAGS, CROP_PROFILE_OPTIONS, CROP_TARGET_SPECS  # noqa: E402
from zone_resolver import (  # noqa: E402
    build_fusion_options,
    evaluate_connection_state,
    format_fusion_label_vi,
    resolve_zone_state,
)

WEB_DIR = os.path.join(BASE_DIR, "web")
ALLOWED_COMMANDS = {
    "setStateFAN",
    "setStatePUMP",
    "setStateLED",
    "setStateLIGHT",
    "setStateLCD",
    "SLAVE_CMD",
    "MESH_CMD",
    "EMERGENCY_STOP",
}


def _caps_to_list(mask: int) -> list[str]:
    return [name for name, bit in CAPABILITY_FLAGS.items() if int(mask or 0) & bit]


def _resolve_display_authority(control_mode: str, sys_status: dict, demo_mode: bool) -> str:
    mode = str(control_mode or "MANUAL").strip().upper()
    if mode != "AUTO":
        return "MANUAL"
    if demo_mode:
        return "AUTO_CLOUD"
    if sys_status.get("gateway_online"):
        auth = str(sys_status.get("control_authority") or "").strip().upper()
        if auth in ("AUTO_CLOUD", "AUTO_EDGE_FALLBACK"):
            return auth
    return "AUTO_CLOUD" if sys_status.get("mqtt_connected") else "AUTO_EDGE_FALLBACK"


def _safe_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        return None if math.isnan(f) or math.isinf(f) else f
    except (TypeError, ValueError):
        return None


def _downsample_df(df: pd.DataFrame, max_points: int = 240) -> pd.DataFrame:
    if df is None or df.empty or len(df) <= max_points:
        return df
    step = max(1, len(df) // max_points)
    sampled = df.iloc[::step].copy()
    if sampled.index[-1] != df.index[-1]:
        sampled = pd.concat([sampled, df.iloc[[-1]]])
    return sampled


def _load_preferences(store: GreenhouseStore) -> dict[str, Any]:
    zones = store.get_zones()
    zone_ids = [z["zone_id"] for z in zones] or ["ZONE_A"]
    saved_zone = store.get_preference("active_zone", "ZONE_A")
    active_zone = saved_zone if saved_zone in zone_ids else zone_ids[0]
    saved_crop = store.get_preference("crop_profile", "General Greenhouse")
    crop_profile = saved_crop if saved_crop in CROP_PROFILE_OPTIONS else CROP_PROFILE_OPTIONS[0]
    refresh_raw = store.get_preference("refresh_sec", "2") or "2"
    try:
        refresh_sec = max(1, min(30, int(refresh_raw)))
    except ValueError:
        refresh_sec = 2

    return {
        "demo_mode": store.get_preference("demo_mode", "0") == "1",
        "active_zone": active_zone,
        "crop_profile": crop_profile,
        "sensor_fusion_mode": store.get_preference("sensor_fusion_mode", "auto") or "auto",
        "control_mode": str(store.get_preference("control_mode", "MANUAL") or "MANUAL").strip().upper(),
        "rs485_2reg_role": str(store.get_preference("rs485_2reg_role", "auto") or "auto").lower(),
        "refresh_sec": refresh_sec,
        "operator_name": store.get_preference("operator_name", "Kỹ sư vận hành") or "Kỹ sư vận hành",
    }


def _resolve_zone_context(
    store: GreenhouseStore,
    *,
    zone_id: Optional[str] = None,
    hours: int = 6,
) -> dict[str, Any]:
    prefs = _load_preferences(store)
    zones = store.get_zones()
    zone_ids = [z["zone_id"] for z in zones] or ["ZONE_A"]
    cur_zone = zone_id if (zone_id and zone_id in zone_ids) else prefs["active_zone"]
    zone_obj = next((z for z in zones if z["zone_id"] == cur_zone), zones[0] if zones else {"zone_id": "ZONE_A", "name": "Zone A"})

    demo_mode = prefs["demo_mode"]
    fusion_mode = prefs["sensor_fusion_mode"]
    cfg = load_gateway_config()
    sys_status = store.get_system_status(stale_ms=10000)

    if demo_mode:
        df = generate_demo_telemetry(hours=hours)
        slaves = generate_demo_slaves()
        sys_status = {
            **sys_status,
            "master_caps": 1 | 2 | 4 | 8 | 16,
            "master_soil": 64.5,
            "master_fan_state": True,
            "master_fan_speed": 60,
            "master_pump_state": False,
            "master_lcd_state": True,
            "master_light_state": True,
        }
        has_rows = True
    else:
        rows = store.get_recent_telemetry(limit=1500, zone_id=cur_zone)
        if rows:
            df = pd.DataFrame(rows)
            df["timestamp"] = pd.to_datetime(df["ts_ms"], unit="ms")
            has_rows = True
        else:
            df = pd.DataFrame()
            has_rows = False
        slaves = store.get_espnow_slaves()

    resolved = resolve_zone_state(
        store,
        df,
        has_rows,
        sys_status,
        slaves,
        demo_mode,
        fusion_mode=fusion_mode,
        config=cfg,
        zone_id=cur_zone,
    )
    return {
        "prefs": prefs,
        "zones": zones,
        "cur_zone": cur_zone,
        "zone_obj": zone_obj,
        "cfg": cfg,
        "sys_status": sys_status,
        "slaves": slaves,
        "resolved": resolved,
    }


# ---------------- Pydantic Request Schemas ----------------

class CommandRequest(BaseModel):
    node_id: str = Field(..., min_length=1, max_length=120)
    method: str = Field(..., min_length=1, max_length=64)
    params: Any = None
    switch_manual: bool = False


class ControlModeRequest(BaseModel):
    mode: str


class PreferencesRequest(BaseModel):
    active_zone: Optional[str] = None
    crop_profile: Optional[str] = None
    sensor_fusion_mode: Optional[str] = None
    rs485_2reg_role: Optional[str] = None
    demo_mode: Optional[bool] = None
    refresh_sec: Optional[int] = None
    operator_name: Optional[str] = None


class AiAnalyzeRequest(BaseModel):
    zone_id: Optional[str] = None
    crop_profile: Optional[str] = None
    api_key: Optional[str] = None
    question: Optional[str] = None


class IrrigationRuleRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    target_mac: str = Field(..., min_length=1, max_length=64)
    moisture_threshold: float = Field(default=38.0, ge=5.0, le=95.0)
    duration_sec: int = Field(default=8, ge=2, le=120)
    cooldown_min: int = Field(default=15, ge=1, le=1440)
    schedule_time: str = "07:00"
    schedule_enabled: bool = False
    auto_mode: bool = True
    enabled: bool = True


class ZoneUpsertRequest(BaseModel):
    zone_id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=120)
    crop_profile: str = "General Greenhouse"
    fusion_mode: str = "auto"
    temp_low: Optional[float] = None
    temp_high: Optional[float] = None
    humi_low: Optional[float] = None
    humi_high: Optional[float] = None
    vpd_low: Optional[float] = None
    vpd_high: Optional[float] = None


class NodeZoneAssignRequest(BaseModel):
    node_id: str = Field(..., min_length=1, max_length=120)
    zone_id: str = Field(..., min_length=1, max_length=64)


class SettingsUpdateRequest(BaseModel):
    temp_high: float = Field(..., ge=15.0, le=55.0)
    temp_low: float = Field(..., ge=0.0, le=35.0)
    humi_high: float = Field(..., ge=40.0, le=100.0)
    humi_low: float = Field(..., ge=5.0, le=85.0)
    vpd_high: float = Field(..., ge=0.4, le=5.0)
    vpd_low: float = Field(..., ge=0.05, le=2.0)
    sample_interval_sec: int = Field(..., ge=1, le=120)
    require_hardware: bool = True
    gateway_sync_enabled: bool = False
    serial_port: str = "COM3"
    auto_detect: bool = True


def create_app(db_path: Optional[str] = None) -> FastAPI:
    if db_path is None:
        cfg = load_gateway_config()
        db_name = cfg.get("gateway_sync", {}).get("offline_buffer_db", "gateway_buffer.db")
        db_path = db_name if os.path.isabs(db_name) else os.path.join(BASE_DIR, db_name)

    store = GreenhouseStore(db_path)
    app = FastAPI(title="Smart Greenhouse Web Dashboard", version="2.0.0")
    app.state.store = store

    if os.path.isdir(WEB_DIR):
        app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

    @app.middleware("http")
    async def no_cache_static(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return response

    @app.get("/", include_in_schema=False)
    def serve_index():
        index_path = os.path.join(WEB_DIR, "index.html")
        if not os.path.exists(index_path):
            raise HTTPException(status_code=404, detail="Web frontend files not found.")
        return FileResponse(index_path, headers={"Cache-Control": "no-cache"})

    @app.get("/api/snapshot")
    def get_snapshot(
        zone_id: Optional[str] = Query(default=None),
        hours: int = Query(default=6, ge=1, le=24),
    ):
        ctx = _resolve_zone_context(store, zone_id=zone_id, hours=hours)
        prefs = ctx["prefs"]
        zones = ctx["zones"]
        cur_zone = ctx["cur_zone"]
        zone_obj = ctx["zone_obj"]
        cfg = ctx["cfg"]
        sys_status = ctx["sys_status"]
        slaves = ctx["slaves"]
        resolved = ctx["resolved"]
        demo_mode = prefs["demo_mode"]

        out_df = resolved["df"]
        has_df = out_df is not None and not out_df.empty
        conn_state = evaluate_connection_state(out_df, has_df, sys_status, demo_mode)

        ai_cfg = cfg.get("ai", {})
        if demo_mode or not zone_obj:
            thresholds = {
                "temp_low": float(ai_cfg.get("temp_low_threshold", 18.0)),
                "temp_high": float(ai_cfg.get("temp_high_threshold", 33.0)),
                "humi_low": float(ai_cfg.get("humi_low_threshold", 45.0)),
                "humi_high": float(ai_cfg.get("humi_high_threshold", 88.0)),
                "vpd_low": float(ai_cfg.get("vpd_low_threshold", 0.45)),
                "vpd_high": float(ai_cfg.get("vpd_high_threshold", 1.80)),
            }
        else:
            thresholds = {
                "temp_low": float(zone_obj.get("temp_low", ai_cfg.get("temp_low_threshold", 18.0))),
                "temp_high": float(zone_obj.get("temp_high", ai_cfg.get("temp_high_threshold", 33.0))),
                "humi_low": float(zone_obj.get("humi_low", ai_cfg.get("humi_low_threshold", 45.0))),
                "humi_high": float(zone_obj.get("humi_high", ai_cfg.get("humi_high_threshold", 88.0))),
                "vpd_low": float(zone_obj.get("vpd_low", ai_cfg.get("vpd_low_threshold", 0.45))),
                "vpd_high": float(zone_obj.get("vpd_high", ai_cfg.get("vpd_high_threshold", 1.80))),
            }

        # Filter time-series to selected window
        series = []
        df_window = out_df
        if has_df:
            work = out_df.copy()
            if "ts_ms" not in work.columns or work["ts_ms"].isna().any():
                work["ts_ms"] = (work["timestamp"].astype("datetime64[ns]").astype("int64") // 10**6)
            cutoff_ms = int((time.time() - hours * 3600) * 1000)
            filtered_win = work[work["ts_ms"] >= cutoff_ms]
            df_window = filtered_win if not filtered_win.empty else work.tail(min(len(work), 60))
            df_window = _downsample_df(df_window, max_points=240)
            for _, row in df_window.iterrows():
                ts_ms = int(row["ts_ms"])
                series.append({
                    "ts_ms": ts_ms,
                    "time_label": datetime.fromtimestamp(ts_ms / 1000.0).strftime("%H:%M:%S"),
                    "temperature": _safe_float(row.get("temperature")),
                    "humidity": _safe_float(row.get("humidity")),
                    "vpd": _safe_float(row.get("vpd")),
                    "predicted_temp_60m": _safe_float(row.get("predicted_temp_60m", row.get("temperature"))),
                    "predicted_vpd_60m": _safe_float(row.get("predicted_vpd_60m", row.get("vpd"))),
                    "ai_state": int(row.get("ai_state", 0) or 0),
                    "ai_state_str": str(row.get("ai_state_str", "OPTIMAL") or "OPTIMAL"),
                    "thermal_shock_risk": int(bool(row.get("thermal_shock_risk", 0))),
                    "dew_risk": int(bool(row.get("dew_risk", 0))),
                })

        has_clim = bool(resolved["has_valid_climate"]) and (conn_state["is_live"] or demo_mode or has_df)
        last_row = out_df.iloc[-1] if (has_df and has_clim) else None
        prev_row = out_df.iloc[-2] if (last_row is not None and len(out_df) > 1) else last_row

        if last_row is not None:
            t_cur = _safe_float(last_row.get("temperature"))
            h_cur = _safe_float(last_row.get("humidity"))
            v_cur = _safe_float(last_row.get("vpd"))
            t_prev = _safe_float(prev_row.get("temperature")) if prev_row is not None else t_cur
            h_prev = _safe_float(prev_row.get("humidity")) if prev_row is not None else h_cur
            t_ts_ms = int(last_row["ts_ms"]) if "ts_ms" in last_row and pd.notna(last_row["ts_ms"]) else int(last_row["timestamp"].timestamp() * 1000)
            latest = {
                "has_valid_climate": True,
                "temperature": round(t_cur, 2) if t_cur is not None else None,
                "humidity": round(h_cur, 2) if h_cur is not None else None,
                "vpd": round(v_cur, 3) if v_cur is not None else None,
                "temp_delta": round(t_cur - t_prev, 2) if (t_cur is not None and t_prev is not None) else 0.0,
                "humi_delta": round(h_cur - h_prev, 2) if (h_cur is not None and h_prev is not None) else 0.0,
                "temp_min": round(float(out_df["temperature"].min()), 2),
                "temp_max": round(float(out_df["temperature"].max()), 2),
                "ai_state": int(last_row.get("ai_state", 0) or 0),
                "ai_state_str": str(last_row.get("ai_state_str", "OPTIMAL") or "OPTIMAL"),
                "predicted_temp_60m": _safe_float(last_row.get("predicted_temp_60m", t_cur)),
                "predicted_vpd_60m": _safe_float(last_row.get("predicted_vpd_60m", v_cur)),
                "thermal_shock_risk": bool(last_row.get("thermal_shock_risk", False)),
                "dew_risk": bool(last_row.get("dew_risk", False)),
                "updated_at_ms": t_ts_ms,
                "updated_at_str": datetime.fromtimestamp(t_ts_ms / 1000.0).strftime("%H:%M:%S"),
            }
        else:
            latest = {
                "has_valid_climate": False,
                "temperature": None,
                "humidity": None,
                "vpd": None,
                "temp_delta": None,
                "humi_delta": None,
                "temp_min": None,
                "temp_max": None,
                "ai_state": 0,
                "ai_state_str": "NO_DATA",
                "predicted_temp_60m": None,
                "predicted_vpd_60m": None,
                "thermal_shock_risk": False,
                "dew_risk": False,
                "updated_at_ms": None,
                "updated_at_str": "--:--:--",
            }

        latest.update({
            "soil_moisture": round(float(resolved["soil_avg"]), 1) if resolved["soil_avg"] is not None else None,
            "soil_source": resolved["soil_source"],
            "lux": _safe_float(resolved.get("lux_avg")),
            "co2": _safe_float(resolved.get("co2_avg")),
            "active_source": resolved["active_source"],
            "all_rs485": [{"host": h, "probe": p} for h, p in resolved.get("all_rs485", [])],
        })

        all_nodes = resolved.get("all_node_summaries", resolved["node_summaries"])
        master_summary = next((n for n in all_nodes if n.get("is_master")), {})
        m_caps = int(sys_status.get("master_caps", 0))
        ser_or_demo = bool(sys_status.get("serial_ready")) or demo_mode
        m_fan = bool(sys_status.get("master_fan_state")) if ser_or_demo else (bool(last_row["fan_state"]) if last_row is not None else False)
        m_fan_spd = int(sys_status.get("master_fan_speed", 100 if m_fan else 0)) if ser_or_demo else (100 if m_fan else 0)
        m_pump = bool(sys_status.get("master_pump_state")) if ser_or_demo else (bool(last_row["pump_state"]) if last_row is not None else False)
        m_lcd = bool(sys_status.get("master_lcd_state", True))
        m_light = bool(sys_status.get("master_light_state", False)) if ser_or_demo else (bool(last_row["light_state"]) if last_row is not None else False)

        master_payload = {
            "node_id": "Master-YoloUNO",
            "device_id": "Master-YoloUNO",
            "zone_id": master_summary.get("zone_id", "ZONE_A"),
            "online": bool(master_summary.get("online", False)),
            "caps_mask": m_caps,
            "caps_list": _caps_to_list(m_caps),
            "temp": master_summary.get("temp"),
            "humi": master_summary.get("humi"),
            "vpd": master_summary.get("vpd"),
            "soil": master_summary.get("soil"),
            "lux": master_summary.get("lux"),
            "co2": master_summary.get("co2"),
            "rs485": master_summary.get("rs485"),
            "fan_state": m_fan,
            "fan_speed": m_fan_spd,
            "pump_state": m_pump,
            "light_state": m_light,
            "lcd_state": m_lcd,
        }

        nz_map = {} if demo_mode else store.get_node_zone_map()
        summary_by_id = {n["node_id"]: n for n in all_nodes}
        slaves_payload = []
        for s in slaves or []:
            mac = s.get("mac", "")
            ns = summary_by_id.get(mac, {})
            s_caps = int(s.get("caps_mask", 0))
            slaves_payload.append({
                "mac": mac,
                "device_id": s.get("device_id") or mac,
                "zone_id": "ZONE_A" if demo_mode else nz_map.get(mac, "ZONE_A"),
                "online": bool(s.get("online")),
                "caps_mask": s_caps,
                "caps_list": _caps_to_list(s_caps),
                "temp": ns.get("temp"),
                "humi": ns.get("humi"),
                "vpd": ns.get("vpd"),
                "soil": ns.get("soil"),
                "lux": ns.get("lux"),
                "co2": ns.get("co2"),
                "rs485": ns.get("rs485"),
                "fan_state": bool(s.get("fan_state", 0)),
                "fan_speed": int(s.get("fan_speed", 100 if s.get("fan_state") else 0)),
                "pump_state": bool(s.get("pump_state", 0)),
                "lcd_state": bool(s.get("lcd_state", 1)),
                "light_state": bool(s.get("light_state", 0)),
                "updated_at_ms": int(s.get("updated_at_ms", 0)),
            })

        zone_slaves = [s for s in slaves_payload if s["zone_id"] == cur_zone] if len(zones) > 1 and not demo_mode else slaves_payload
        fusion_opts = [
            {"value": opt, "label": format_fusion_label_vi(opt, slaves)}
            for opt in build_fusion_options(zone_slaves)
        ]

        events = store.get_events(limit=300)
        alerts_summary = {
            "unack_count": sum(1 for e in events if e.get("acknowledged") == 0),
            "critical_count": sum(1 for e in events if e.get("severity") == "CRITICAL"),
            "warning_count": sum(1 for e in events if e.get("severity") == "WARNING"),
            "offline_slaves_count": sum(1 for s in slaves_payload if not s["online"]),
        }

        crop_profiles_payload = []
        for cname in CROP_PROFILE_OPTIONS:
            _, prof = get_crop_profile(cname)
            spec = CROP_TARGET_SPECS.get(cname, {})
            crop_profiles_payload.append({
                "name": cname,
                "short": spec.get("short", cname),
                "temp_opt": list(prof["temp_opt"]),
                "humi_opt": list(prof["humi_opt"]),
                "vpd_opt": list(prof["vpd_opt"]),
                "description": prof["description"],
            })

        return {
            "server_ts_ms": int(time.time() * 1000),
            "connection": {
                "mode": conn_state["mode"],
                "is_live": conn_state["is_live"],
                "summary": conn_state["summary"],
                "gateway_online": bool(sys_status.get("gateway_online")),
                "serial_connected": bool(sys_status.get("serial_connected")),
                "serial_ready": bool(sys_status.get("serial_ready")),
                "serial_port": sys_status.get("serial_port") or "",
                "mqtt_connected": bool(sys_status.get("mqtt_connected")),
                "coreiot_broker": sys_status.get("coreiot_broker") or cfg.get("coreiot", {}).get("broker", "app.coreiot.io"),
                "offline_buffer_count": store.count_offline_packets(),
                "control_authority": _resolve_display_authority(prefs["control_mode"], sys_status, demo_mode),
            },
            "preferences": prefs,
            "zones": zones,
            "active_zone": {
                **zone_obj,
                "thresholds": thresholds,
            },
            "crop_profiles": crop_profiles_payload,
            "latest": latest,
            "series": series,
            "master": master_payload,
            "slaves": slaves_payload,
            "fusion_options": fusion_opts,
            "commands": store.get_recent_commands(limit=15),
            "alerts_summary": alerts_summary,
            "has_env_gemini_key": bool(os.environ.get("GEMINI_API_KEY", "").strip()),
        }

    @app.post("/api/command")
    def post_command(req: CommandRequest):
        if req.method not in ALLOWED_COMMANDS:
            raise HTTPException(status_code=400, detail=f"Lệnh không hợp lệ: {req.method}")

        demo_mode = store.get_preference("demo_mode", "0") == "1"
        if demo_mode:
            return JSONResponse(
                status_code=400,
                content={"ok": False, "detail": "Chế độ Demo đang bật — không gửi lệnh xuống phần cứng thật."},
            )

        if req.switch_manual or req.method == "EMERGENCY_STOP":
            store.set_preference("control_mode", "MANUAL")

        sys_status = store.get_system_status(stale_ms=10000)
        if not sys_status.get("gateway_online"):
            cmd_id = store.enqueue_command(req.node_id, req.method, req.params)
            store.mark_command_status(cmd_id, "FAILED", "PC Gateway service is not running")
            return JSONResponse(
                status_code=503,
                content={
                    "ok": False,
                    "command_id": cmd_id,
                    "status": "FAILED",
                    "detail": "Dịch vụ PC Gateway (gateway_service.py) đang ngoại tuyến.",
                },
            )

        cmd_id = store.enqueue_command(req.node_id, req.method, req.params)
        return {"ok": True, "command_id": cmd_id, "status": "PENDING"}

    @app.post("/api/control-mode")
    def post_control_mode(req: ControlModeRequest):
        mode = str(req.mode or "").strip().upper()
        if mode not in ("AUTO", "MANUAL"):
            raise HTTPException(status_code=400, detail="Chế độ điều khiển phải là AUTO hoặc MANUAL.")
        store.set_preference("control_mode", mode)
        store.record_event("Gateway", "SYSTEM", "CONTROL_MODE_CHANGE", "INFO", f"Operator switched actuation mode to {mode}.")
        auth = _resolve_display_authority(mode, store.get_system_status(stale_ms=10000), False)
        return {"ok": True, "control_mode": mode, "control_authority": auth}

    @app.post("/api/preferences")
    def post_preferences(req: PreferencesRequest):
        zones = store.get_zones()
        zone_map = {z["zone_id"]: z for z in zones}

        if req.active_zone is not None:
            if req.active_zone not in zone_map:
                raise HTTPException(status_code=404, detail=f"Không tìm thấy vùng {req.active_zone}")
            store.set_preference("active_zone", req.active_zone)
            z_crop = zone_map[req.active_zone].get("crop_profile")
            if z_crop in CROP_PROFILE_OPTIONS and req.crop_profile is None:
                store.set_preference("crop_profile", z_crop)

        if req.crop_profile is not None:
            if req.crop_profile not in CROP_PROFILE_OPTIONS:
                raise HTTPException(status_code=400, detail="Hồ sơ cây trồng không hợp lệ.")
            store.set_preference("crop_profile", req.crop_profile)

        if req.sensor_fusion_mode is not None:
            store.set_preference("sensor_fusion_mode", req.sensor_fusion_mode.strip() or "auto")

        if req.rs485_2reg_role is not None:
            role = req.rs485_2reg_role.strip().lower()
            if role not in ("auto", "air", "soil"):
                raise HTTPException(status_code=400, detail="Vai trò RS485 phải là auto, air hoặc soil.")
            store.set_preference("rs485_2reg_role", role)

        if req.demo_mode is not None:
            store.set_preference("demo_mode", "1" if req.demo_mode else "0")

        if req.refresh_sec is not None:
            val = max(1, min(30, int(req.refresh_sec)))
            store.set_preference("refresh_sec", str(val))

        if req.operator_name is not None:
            store.set_preference("operator_name", req.operator_name.strip() or "Kỹ sư vận hành")

        return {"ok": True, "preferences": _load_preferences(store)}

    @app.post("/api/ai/analyze")
    async def post_ai_analyze(req: AiAnalyzeRequest):
        ctx = _resolve_zone_context(store, zone_id=req.zone_id, hours=6)
        resolved = ctx["resolved"]
        df = resolved["df"]
        if df is None or df.empty or not resolved["has_valid_climate"]:
            raise HTTPException(
                status_code=400,
                detail="Chưa có dữ liệu nhiệt độ/độ ẩm hợp lệ để phân tích. Hãy kết nối cảm biến hoặc bật Demo Mode.",
            )

        last_row = df.iloc[-1]
        crop_name = req.crop_profile or ctx["prefs"]["crop_profile"]
        trend_ctx = {
            "pred_temp_60m": float(last_row.get("predicted_temp_60m", last_row["temperature"])),
            "pred_vpd_60m": float(last_row.get("predicted_vpd_60m", last_row["vpd"])),
            "thermal_shock_risk": bool(last_row.get("thermal_shock_risk", False)),
            "dew_risk": bool(last_row.get("dew_risk", False)),
        }
        api_key = (req.api_key or "").strip() or os.environ.get("GEMINI_API_KEY", "").strip()

        advice = await asyncio.to_thread(
            analyze_greenhouse_state,
            temp=float(last_row["temperature"]),
            humi=float(last_row["humidity"]),
            vpd=float(last_row["vpd"]),
            ai_state_str=str(last_row.get("ai_state_str", "OPTIMAL")),
            crop_name=crop_name,
            api_key=api_key,
            trend_info=trend_ctx,
            user_question=(req.question or "").strip() or None,
        )
        ok = advice.model not in ("None", "Error")
        return {
            "ok": ok,
            "model": advice.model,
            "content": str(advice),
            "recommendations": {
                "fan": advice.fan,
                "pump": advice.pump,
                "light": advice.light,
            },
        }

    # ---------------- Irrigation Rules & History ----------------

    @app.get("/api/irrigation")
    def get_irrigation():
        rules = store.get_irrigation_rules()
        logs = store.get_irrigation_logs(limit=100)
        total_cycles = len(logs)
        total_sec = sum(int(item.get("duration_sec", 0)) for item in logs)
        est_liters = round(sum(float(item.get("water_estimate_ml", 0.0)) for item in logs) / 1000.0, 2)
        enabled_count = sum(1 for r in rules if r.get("enabled"))
        return {
            "rules": rules,
            "logs": logs,
            "summary": {
                "total_cycles": total_cycles,
                "total_sec": total_sec,
                "est_liters": est_liters,
                "enabled_count": enabled_count,
                "total_rules": len(rules),
            },
        }

    @app.post("/api/irrigation/rules")
    def create_irrigation_rule(req: IrrigationRuleRequest):
        sched_time = (req.schedule_time or "07:00").strip()
        if not re.match(r"^\d{2}:\d{2}$", sched_time):
            raise HTTPException(status_code=400, detail="Giờ hẹn phải có định dạng HH:MM (ví dụ 07:00).")
        hh, mm = map(int, sched_time.split(":"))
        if hh > 23 or mm > 59:
            raise HTTPException(status_code=400, detail="Giờ hẹn không hợp lệ (00:00 - 23:59).")

        rid = store.upsert_irrigation_rule(
            name=req.name,
            target_mac=req.target_mac,
            moisture_threshold=req.moisture_threshold,
            duration_sec=req.duration_sec,
            cooldown_min=req.cooldown_min,
            schedule_time=sched_time,
            schedule_enabled=req.schedule_enabled,
            auto_mode=req.auto_mode,
            enabled=req.enabled,
        )
        return {"ok": True, "id": rid}

    @app.post("/api/irrigation/rules/{rule_id}/toggle")
    def toggle_irrigation_rule(rule_id: int, enabled: Optional[bool] = None):
        rules = store.get_irrigation_rules()
        match = next((r for r in rules if int(r["id"]) == rule_id), None)
        if not match:
            raise HTTPException(status_code=404, detail="Không tìm thấy quy tắc tưới.")
        next_state = (not bool(match.get("enabled"))) if enabled is None else bool(enabled)
        store.toggle_irrigation_rule(rule_id, next_state)
        return {"ok": True, "id": rule_id, "enabled": next_state}

    @app.delete("/api/irrigation/rules/{rule_id}")
    def remove_irrigation_rule(rule_id: int):
        store.delete_irrigation_rule(rule_id)
        return {"ok": True, "id": rule_id}

    # ---------------- Alerts & Events ----------------

    @app.get("/api/alerts")
    def get_alerts(
        severity: str = Query(default="ALL"),
        event_type: str = Query(default="ALL"),
        ack: str = Query(default="ALL"),
        limit: int = Query(default=200, ge=1, le=500),
    ):
        all_events = store.get_events(limit=300)
        event_types = sorted({e["event_type"] for e in all_events if e.get("event_type")})
        filtered = store.get_events(severity=severity, event_type=event_type, limit=limit)
        ack_norm = (ack or "ALL").upper()
        if ack_norm == "UNREAD":
            filtered = [e for e in filtered if e.get("acknowledged") == 0]
        elif ack_norm == "ACK":
            filtered = [e for e in filtered if e.get("acknowledged") == 1]

        return {
            "events": filtered,
            "event_types": event_types,
            "unack_count": sum(1 for e in all_events if e.get("acknowledged") == 0),
            "critical_count": sum(1 for e in all_events if e.get("severity") == "CRITICAL"),
            "warning_count": sum(1 for e in all_events if e.get("severity") == "WARNING"),
        }

    @app.post("/api/alerts/ack-all")
    def ack_all_alerts():
        store.acknowledge_all_events()
        return {"ok": True}

    @app.post("/api/alerts/{event_id}/ack")
    def ack_single_alert(event_id: int):
        store.acknowledge_event(event_id)
        return {"ok": True, "id": event_id}

    @app.get("/api/alerts/export.csv")
    def export_alerts_csv(
        severity: str = Query(default="ALL"),
        event_type: str = Query(default="ALL"),
        ack: str = Query(default="ALL"),
    ):
        rows = store.get_events(severity=severity, event_type=event_type, limit=500)
        ack_norm = (ack or "ALL").upper()
        if ack_norm == "UNREAD":
            rows = [e for e in rows if e.get("acknowledged") == 0]
        elif ack_norm == "ACK":
            rows = [e for e in rows if e.get("acknowledged") == 1]

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["ID", "Timestamp", "Node", "Event Type", "Severity", "Description", "Acknowledged"])
        for e in rows:
            writer.writerow([
                e.get("id"),
                e.get("timestamp_str"),
                e.get("node_id"),
                e.get("event_type"),
                e.get("severity"),
                e.get("description"),
                e.get("acknowledged"),
            ])
        csv_bytes = buf.getvalue().encode("utf-8-sig")
        return StreamingResponse(
            io.BytesIO(csv_bytes),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="greenhouse_alerts_audit.csv"'},
        )

    # ---------------- Zones & Nodes ----------------

    @app.get("/api/zones")
    def get_zones():
        return {
            "zones": store.get_zones(),
            "node_zone_map": store.get_node_zone_map(),
        }

    @app.post("/api/zones")
    def upsert_zone(req: ZoneUpsertRequest):
        _, prof = get_crop_profile(req.crop_profile)
        t_lo, t_hi = prof["temp_opt"]
        h_lo, h_hi = prof["humi_opt"]
        v_lo, v_hi = prof["vpd_opt"]
        saved_id = store.upsert_zone(
            zone_id=req.zone_id,
            name=req.name,
            crop_profile=req.crop_profile,
            temp_low=req.temp_low if req.temp_low is not None else t_lo,
            temp_high=req.temp_high if req.temp_high is not None else t_hi,
            humi_low=req.humi_low if req.humi_low is not None else h_lo,
            humi_high=req.humi_high if req.humi_high is not None else h_hi,
            vpd_low=req.vpd_low if req.vpd_low is not None else v_lo,
            vpd_high=req.vpd_high if req.vpd_high is not None else v_hi,
            fusion_mode=req.fusion_mode if req.fusion_mode in ("auto", "average") else "auto",
        )
        return {"ok": True, "zone_id": saved_id, "zones": store.get_zones()}

    @app.delete("/api/zones/{zone_id}")
    def remove_zone(zone_id: str):
        if zone_id == "ZONE_A":
            raise HTTPException(status_code=400, detail="Không thể xóa vùng mặc định ZONE_A.")
        deleted = store.delete_zone(zone_id)
        if not deleted:
            raise HTTPException(status_code=400, detail="Không thể xóa vùng này.")
        if store.get_preference("active_zone", "ZONE_A") == zone_id:
            store.set_preference("active_zone", "ZONE_A")
        return {"ok": True, "zone_id": zone_id, "zones": store.get_zones()}

    @app.post("/api/nodes/zone")
    def assign_node_zone(req: NodeZoneAssignRequest):
        zones = {z["zone_id"] for z in store.get_zones()}
        if req.zone_id not in zones:
            raise HTTPException(status_code=404, detail=f"Vùng {req.zone_id} không tồn tại.")
        store.set_node_zone(req.node_id, req.zone_id)
        return {"ok": True, "node_id": req.node_id, "zone_id": req.zone_id, "node_zone_map": store.get_node_zone_map()}

    @app.delete("/api/nodes/{node_id}")
    def delete_topology_node(node_id: str):
        store.delete_node(node_id)
        store.record_event(node_id, "SYSTEM", "NODE_DELETED", "WARNING", f"Removed topology metadata entry '{node_id}'.")
        return {"ok": True, "node_id": node_id}

    # ---------------- System Settings & Config ----------------

    @app.get("/api/settings")
    def get_settings():
        cfg = load_gateway_config()
        coreiot_cfg = cfg.get("coreiot", {})
        return {
            "config_path": get_active_config_path(),
            "ai": cfg.get("ai", {}),
            "serial": cfg.get("serial", {}),
            "gateway_sync": cfg.get("gateway_sync", {}),
            "coreiot": {
                "broker": coreiot_cfg.get("broker", "app.coreiot.io"),
                "port": int(coreiot_cfg.get("port", 1883)),
                "masked_token": mask_token(str(coreiot_cfg.get("access_token", ""))),
            },
            "preferences": _load_preferences(store),
            "topology": {
                "gateways": store.get_gateways(),
                "masters": store.get_masters(),
                "nodes": store.get_nodes(),
            },
        }

    @app.post("/api/settings")
    def update_settings(req: SettingsUpdateRequest):
        if req.temp_low >= req.temp_high:
            raise HTTPException(status_code=400, detail="Nhiệt độ thấp phải nhỏ hơn nhiệt độ cao.")
        if req.humi_low >= req.humi_high:
            raise HTTPException(status_code=400, detail="Độ ẩm thấp phải nhỏ hơn độ ẩm cao.")
        if req.vpd_low >= req.vpd_high:
            raise HTTPException(status_code=400, detail="Ngưỡng VPD thấp phải nhỏ hơn VPD cao.")
        saved_path = save_settings_to_config(
            temp_high=req.temp_high,
            temp_low=req.temp_low,
            humi_high=req.humi_high,
            humi_low=req.humi_low,
            vpd_high=req.vpd_high,
            vpd_low=req.vpd_low,
            sample_interval_sec=req.sample_interval_sec,
            require_hardware=req.require_hardware,
            gateway_sync_enabled=req.gateway_sync_enabled,
            serial_port=req.serial_port,
            auto_detect=req.auto_detect,
        )
        return {"ok": True, "saved_path": saved_path}

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("GREENHOUSE_WEB_PORT", "8080"))
    uvicorn.run(app, host="0.0.0.0", port=port)
