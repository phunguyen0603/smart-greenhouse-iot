"""
GREENHOUSE OS — Smart Agriculture Monitoring & Control Platform
Architecture: Organic Farming + Scandinavian Minimalism (Streamlit 1.65 + SQLite WAL + Altair)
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
from ui.tokens import COLORS, MODULES, CROP_PROFILE_OPTIONS  # noqa: E402
from ui.assets import BRAND_MARK_SVG  # noqa: E402
from ui.styles import get_global_css  # noqa: E402
from ui.config_manager import load_gateway_config  # noqa: E402
from ui.demo_data import generate_demo_telemetry, generate_demo_slaves  # noqa: E402
from ui.components import evaluate_connection_health, render_page_header, html_clean  # noqa: E402
from ui.views.overview import render_overview  # noqa: E402
from ui.views.sensors import render_sensors  # noqa: E402
from ui.views.devices import render_devices  # noqa: E402
from ui.views.irrigation import render_irrigation  # noqa: E402
from ui.views.analytics import render_analytics  # noqa: E402
from ui.views.alerts import render_alerts  # noqa: E402
from ui.views.settings import render_settings  # noqa: E402


st.set_page_config(
    page_title="GREENHOUSE OS",
    page_icon="🌿",
    layout="wide",
    initial_sidebar_state="auto",
)

st.markdown(get_global_css(), unsafe_allow_html=True)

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

if "active_module" not in st.session_state:
    st.session_state["active_module"] = "overview"
if "crop_profile" not in st.session_state:
    st.session_state["crop_profile"] = saved_crop if saved_crop in CROP_PROFILE_OPTIONS else CROP_PROFILE_OPTIONS[0]


def load_operational_snapshot():
    sys_status = store.get_system_status(stale_ms=10000)
    if demo_mode:
        df = generate_demo_telemetry(hours=6)
        slaves = generate_demo_slaves()
        sys_status = {
            **sys_status,
            "master_caps": 1 | 2 | 4 | 8 | 16,
            "master_soil": 58.0,
            "master_fan_state": True,
            "master_fan_speed": 60,
            "master_pump_state": False,
            "master_lcd_state": True,
            "master_light_state": True,
        }
        has_rows = True
    else:
        rows = store.get_recent_telemetry(limit=360)
        if rows:
            df = pd.DataFrame(rows)
            df["timestamp"] = pd.to_datetime(df["ts_ms"], unit="ms")
            has_rows = True
        else:
            df = pd.DataFrame()
            has_rows = False
        slaves = store.get_espnow_slaves()

    events = store.get_events(limit=300)
    health = evaluate_connection_health(df, has_rows, sys_status, demo_mode)
    return df, has_rows, sys_status, slaves, events, health


# ================= SIDEBAR NAVIGATION (DESKTOP + COLLAPSIBLE TABLET) =================
with st.sidebar:
    st.markdown(
        html_clean(
            f"""
            <div style="display:flex; align-items:center; gap:0.65rem; padding:0.25rem 0 0.85rem 0; border-bottom:1px solid {COLORS['border_subtle']}; margin-bottom:0.85rem;">
                {BRAND_MARK_SVG}
                <div>
                    <div style="font-family:'DM Sans',sans-serif; font-weight:700; font-size:1rem; letter-spacing:0.04em; color:{COLORS['forest_green']}; line-height:1.15;">GREENHOUSE OS</div>
                    <div style="font-size:0.75rem; color:{COLORS['muted_slate']};">Zone A · {operator_name}</div>
                </div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )

    st.markdown('<div class="gh-kpi-label" style="margin-bottom:0.4rem;">Workspace Modules</div>', unsafe_allow_html=True)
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
    crop_profile = st.selectbox(
        "Active Crop Profile",
        CROP_PROFILE_OPTIONS,
        index=CROP_PROFILE_OPTIONS.index(st.session_state["crop_profile"]),
        key="sb_crop_select",
    )
    if crop_profile != st.session_state["crop_profile"]:
        st.session_state["crop_profile"] = crop_profile
        store.set_preference("crop_profile", crop_profile)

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
            <div style="display:flex; align-items:center; gap:0.55rem; padding:0.15rem 0 0.25rem 0;">
                {BRAND_MARK_SVG}
                <span style="font-family:'DM Sans',sans-serif; font-weight:700; font-size:0.96rem; letter-spacing:0.03em; color:{COLORS['forest_green']}; line-height:1.2;">GREENHOUSE OS</span>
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
    render_page_header(
        eyebrow="GREENHOUSE OS · SCANDINAVIAN AGRI-TELEMETRY",
        title=mod_title,
        subtitle=mod_desc,
        health=health,
        crop_profile=st.session_state["crop_profile"],
    )

    if active_mod == "overview":
        render_overview(store, df, has_rows, health, sys_status, slaves, events, cfg, st.session_state["crop_profile"], demo_mode)
    elif active_mod == "sensors":
        render_sensors(store, df, has_rows, health, sys_status, slaves, cfg, demo_mode)
    elif active_mod == "devices":
        render_devices(store, df, has_rows, health, sys_status, slaves, demo_mode)
    elif active_mod == "irrigation":
        render_irrigation(store, slaves, sys_status, demo_mode)
    elif active_mod == "analytics":
        render_analytics(store, df, has_rows, health, sys_status, events, st.session_state["crop_profile"], demo_mode)
    elif active_mod == "alerts":
        render_alerts(store, sys_status, slaves, events)
    elif active_mod == "settings":
        render_settings(store, cfg, sys_status, slaves)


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
