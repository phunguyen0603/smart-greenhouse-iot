"""
GREENHOUSE OS — Smart Agriculture Monitoring & Control Platform
Dual-Theme Architecture: Light Botanical Bento (default) & Dark GroCloud Pro.
Run with: streamlit run gateway/dashboard_app.py
"""

import os
import sys
import pandas as pd
import streamlit as st

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.append(BASE_DIR)

from greenhouse_db import GreenhouseStore  # noqa: E402
from ui.tokens import get_theme, MODULES, CROP_PROFILE_OPTIONS  # noqa: E402
from ui.assets import get_brand_mark_svg  # noqa: E402
from ui.styles import get_global_css  # noqa: E402
from ui.config_manager import load_gateway_config  # noqa: E402
from ui.demo_data import generate_demo_telemetry, generate_demo_slaves  # noqa: E402
from ui.components import (  # noqa: E402
    evaluate_connection_health,
    render_page_header,
    html_clean,
    build_fusion_options,
    format_fusion_label,
    resolve_ui_zone_state,
)
from ui.views.overview import render_overview  # noqa: E402
from ui.views.sensors import render_sensors  # noqa: E402
from ui.views.devices import render_devices  # noqa: E402
from ui.views.irrigation import render_irrigation  # noqa: E402
from ui.views.analytics import render_analytics  # noqa: E402
from ui.views.alerts import render_alerts  # noqa: E402
from ui.views.settings import render_settings  # noqa: E402


st.set_page_config(
    page_title="GREENHOUSE OS",
    layout="wide",
    initial_sidebar_state="auto",
)

CONFIG = load_gateway_config()
DB_NAME = CONFIG.get("gateway_sync", {}).get("offline_buffer_db", "gateway_buffer.db")
DB_PATH = os.path.join(BASE_DIR, DB_NAME)


@st.cache_resource
def get_store() -> GreenhouseStore:
    return GreenhouseStore(DB_PATH)


store = get_store()

# Sync persisted preferences on first load
demo_mode = store.get_preference("demo_mode", "0") == "1"
refresh_sec = int(store.get_preference("refresh_sec", "3") or "3")
saved_crop = store.get_preference("crop_profile", "General Greenhouse")
operator_name = store.get_preference("operator_name", "Greenhouse Operator")
saved_theme = store.get_preference("theme_mode", "light")
saved_fusion = store.get_preference("sensor_fusion_mode", "auto")
saved_zone = store.get_preference("active_zone", "ZONE_A")

_all_zones = store.get_zones()
_zone_ids = [z["zone_id"] for z in _all_zones] or ["ZONE_A"]
_zone_map = {z["zone_id"]: z for z in _all_zones}

if "active_module" not in st.session_state:
    st.session_state["active_module"] = "overview"
if "active_zone" not in st.session_state or st.session_state["active_zone"] not in _zone_ids:
    st.session_state["active_zone"] = saved_zone if saved_zone in _zone_ids else _zone_ids[0]
if "crop_profile" not in st.session_state:
    st.session_state["crop_profile"] = saved_crop if saved_crop in CROP_PROFILE_OPTIONS else CROP_PROFILE_OPTIONS[0]
if "theme_mode" not in st.session_state:
    st.session_state["theme_mode"] = saved_theme if saved_theme in ("light", "dark") else "light"
if "sensor_fusion_mode" not in st.session_state:
    st.session_state["sensor_fusion_mode"] = saved_fusion or "auto"

active_zone = st.session_state["active_zone"]
active_zone_obj = _zone_map.get(active_zone, {})
active_zone_name = active_zone_obj.get("name", "Zone A")
theme_mode = st.session_state["theme_mode"]
theme = get_theme(theme_mode)
st.markdown(get_global_css(theme_mode), unsafe_allow_html=True)


def load_operational_snapshot():
    sys_status = store.get_system_status(stale_ms=10000)
    fusion_mode = st.session_state.get("sensor_fusion_mode", store.get_preference("sensor_fusion_mode", "auto"))
    cur_zone = st.session_state.get("active_zone", "ZONE_A")
    cur_zone_obj = store.get_zone(cur_zone) or {}
    cur_zone_name = cur_zone_obj.get("name", "Zone A")
    if demo_mode:
        df = generate_demo_telemetry(hours=6)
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
        rows = store.get_recent_telemetry(limit=360, zone_id=cur_zone)
        if rows:
            df = pd.DataFrame(rows)
            df["timestamp"] = pd.to_datetime(df["ts_ms"], unit="ms")
            has_rows = True
        else:
            df = pd.DataFrame()
            has_rows = False
        slaves = store.get_espnow_slaves()

    cfg = load_gateway_config()
    zone = resolve_ui_zone_state(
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
    df = zone["df"]
    has_rows = bool(df is not None and not df.empty)
    sys_status = {
        **sys_status,
        "active_source": zone["active_source"],
        "active_zone": cur_zone,
        "active_zone_name": cur_zone_name,
        "_zone": zone,
    }

    events = store.get_events(limit=300)
    health = evaluate_connection_health(df, has_rows, sys_status, demo_mode)
    return df, has_rows, sys_status, slaves, events, health


# ================= SIDEBAR NAVIGATION (DESKTOP + COLLAPSIBLE TABLET) =================
with st.sidebar:
    brand_svg = get_brand_mark_svg(theme_mode)
    st.markdown(
        html_clean(
            f"""
            <div style="display:flex; align-items:center; gap:0.7rem; padding:0.2rem 0 0.85rem 0; border-bottom:1px solid {theme['border']}; margin-bottom:0.85rem;">
                {brand_svg}
                <div>
                    <div style="font-family:'Plus Jakarta Sans',sans-serif; font-weight:800; font-size:0.98rem; letter-spacing:0.02em; color:{theme['text_primary']}; line-height:1.15;">GREENHOUSE OS</div>
                    <div style="font-size:0.74rem; color:{theme['text_secondary']};">{active_zone_name} · {operator_name}</div>
                </div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )

    st.markdown('<div class="gh-kpi-label" style="margin-bottom:0.45rem;">Workspace</div>', unsafe_allow_html=True)
    for mod_key, mod_title, _mod_desc in MODULES:
        is_active = st.session_state["active_module"] == mod_key
        if st.button(
            mod_title,
            key=f"nav_sb_{mod_key}",
            type="primary" if is_active else "secondary",
            width='stretch',
        ):
            st.session_state["active_module"] = mod_key
            st.rerun()

    st.divider()

    dark_on = st.toggle(
        "GroCloud Dark Theme",
        value=(theme_mode == "dark"),
        key="sb_theme_toggle",
        help="Switch between Botanical Light Bento and GroCloud Dark Pro.",
    )
    new_theme = "dark" if dark_on else "light"
    if new_theme != theme_mode:
        st.session_state["theme_mode"] = new_theme
        store.set_preference("theme_mode", new_theme)
        st.rerun()

    if len(_zone_ids) > 1:
        picked_zone = st.selectbox(
            "Active Greenhouse Zone",
            _zone_ids,
            index=_zone_ids.index(active_zone),
            format_func=lambda zid: f"{_zone_map.get(zid, {}).get('name', zid)} ({zid})",
            key="sb_zone_select",
            help="Switch active greenhouse zone to isolate telemetry, alerts, and node assignments.",
        )
        if picked_zone != st.session_state["active_zone"]:
            st.session_state["active_zone"] = picked_zone
            store.set_preference("active_zone", picked_zone)
            z_crop = _zone_map.get(picked_zone, {}).get("crop_profile")
            if z_crop in CROP_PROFILE_OPTIONS:
                st.session_state["crop_profile"] = z_crop
                store.set_preference("crop_profile", z_crop)
            st.rerun()

    crop_profile = st.selectbox(
        "Active Crop Profile",
        CROP_PROFILE_OPTIONS,
        index=CROP_PROFILE_OPTIONS.index(st.session_state["crop_profile"]),
        key="sb_crop_select",
    )
    if crop_profile != st.session_state["crop_profile"]:
        st.session_state["crop_profile"] = crop_profile
        store.set_preference("crop_profile", crop_profile)

    sb_slaves = store.get_espnow_slaves()
    nz_map = store.get_node_zone_map()
    zone_slaves = [s for s in sb_slaves if nz_map.get(s.get("mac"), "ZONE_A") == active_zone] if len(_zone_ids) > 1 else sb_slaves
    fusion_opts = build_fusion_options(zone_slaves)
    cur_fusion = st.session_state.get("sensor_fusion_mode", "auto")
    if cur_fusion not in fusion_opts:
        cur_fusion = "auto"
    picked_fusion = st.selectbox(
        "Sensor Source / Fusion",
        fusion_opts,
        index=fusion_opts.index(cur_fusion),
        format_func=lambda m: format_fusion_label(m, sb_slaves),
        key="sb_fusion_select",
        help="Choose Auto fallback (Master -> Slave), Zone Average (when both Master & Slave have sensors), or inspect a single node.",
    )
    if picked_fusion != st.session_state.get("sensor_fusion_mode"):
        st.session_state["sensor_fusion_mode"] = picked_fusion
        store.set_preference("sensor_fusion_mode", picked_fusion)
        st.rerun()

    auto_refresh = st.toggle(f"Live Stream Refresh ({refresh_sec}s)", value=True, key="sb_auto_refresh")
    buffered_cnt = store.count_offline_packets()
    st.caption(f"Offline MQTT Buffer: **{buffered_cnt}** packet(s)")


def _on_compact_pick():
    st.session_state["active_module"] = st.session_state["compact_mod_picker"]


# ================= COMPACT TABLET & MOBILE NAVIGATION (< 1024px) =================
st.session_state["compact_mod_picker"] = st.session_state["active_module"]
with st.container(key="compact_nav_box"):
    mod_labels = {k: title for k, title, _ in MODULES}
    st.markdown(
        html_clean(
            f"""
            <div style="display:flex; align-items:center; justify-content:space-between; gap:0.55rem; padding:0.1rem 0 0.35rem 0;">
                <div style="display:flex; align-items:center; gap:0.55rem;">
                    {brand_svg}
                    <span style="font-family:'Plus Jakarta Sans',sans-serif; font-weight:800; font-size:0.96rem; color:{theme['text_primary']};">GREENHOUSE OS</span>
                </div>
                <span class="gh-pill gh-pill-optimal">{theme['label']}</span>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )
    st.selectbox(
        "Workspace Module",
        [k for k, _, _ in MODULES],
        format_func=lambda k: mod_labels[k],
        key="compact_mod_picker",
        on_change=_on_compact_pick,
    )


# ================= ACTIVE MODULE RENDERER =================
active_mod = st.session_state["active_module"]
meta_map = {k: (title, desc) for k, title, desc in MODULES}
mod_title, mod_desc = meta_map.get(active_mod, ("Overview", "Greenhouse telemetry"))

# Live-streaming read views refresh cleanly via fragment; form/dialog modules keep input focus safe
LIVE_FRAGMENT_MODULES = {"overview", "sensors", "alerts"}


def render_current_view():
    cfg = load_gateway_config()
    df, has_rows, sys_status, slaves, events, health = load_operational_snapshot()
    unread_alerts = sum(1 for e in events if e.get("acknowledged") == 0)

    render_page_header(
        eyebrow=f"GREENHOUSE OS · {theme['label'].upper()}",
        title=mod_title,
        subtitle=mod_desc,
        health=health,
        crop_profile=st.session_state["crop_profile"],
        unread_alerts=unread_alerts,
        theme_mode=theme_mode,
    )

    if active_mod == "overview":
        render_overview(store, df, has_rows, health, sys_status, slaves, events, cfg, st.session_state["crop_profile"], demo_mode, theme_mode=theme_mode)
    elif active_mod == "sensors":
        render_sensors(store, df, has_rows, health, sys_status, slaves, cfg, demo_mode, theme_mode=theme_mode)
    elif active_mod == "devices":
        render_devices(store, df, has_rows, health, sys_status, slaves, demo_mode, theme_mode=theme_mode)
    elif active_mod == "irrigation":
        render_irrigation(store, slaves, sys_status, demo_mode, theme_mode=theme_mode)
    elif active_mod == "analytics":
        render_analytics(store, df, has_rows, health, sys_status, events, st.session_state["crop_profile"], demo_mode, theme_mode=theme_mode)
    elif active_mod == "alerts":
        render_alerts(store, sys_status, slaves, events, theme_mode=theme_mode)
    elif active_mod == "settings":
        render_settings(store, cfg, sys_status, slaves, theme_mode=theme_mode)


if auto_refresh and active_mod in LIVE_FRAGMENT_MODULES:
    @st.fragment(run_every=refresh_sec)
    def _live_view_fragment():
        render_current_view()

    _live_view_fragment()
else:
    if active_mod not in LIVE_FRAGMENT_MODULES:
        _, r_btn_col = st.columns([4.2, 1])
        if r_btn_col.button("Refresh Hardware State", key=f"manual_ref_{active_mod}", width='stretch'):
            st.rerun()
    render_current_view()
