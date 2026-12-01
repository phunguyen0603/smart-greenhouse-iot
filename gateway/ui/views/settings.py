"""
Module 7: System Settings — Thresholds, hardware configuration, ESP-NOW pairing reference,
and user/environment preferences (Live Production vs Explicit Demo Mode).
"""

import pandas as pd
import streamlit as st
from ..tokens import COLORS, CROP_PROFILE_OPTIONS
from ..config_manager import mask_token, save_settings_to_config, get_active_config_path
from ..components import pill_html


@st.dialog("Confirm Deleting Topology Entry")
def _confirm_delete_node(store, node_id: str):
    st.write(f"Remove topology record **`{node_id}`** from SQLite? (Note: physical ESP-NOW Slave unpairing is managed on Master WebServer `192.168.4.1`.)")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", key="topo_del_cancel", width='stretch'):
        st.rerun()
    if c2.button("Confirm Delete", type="primary", key="topo_del_ok", width='stretch'):
        store.delete_node(node_id)
        store.record_event(node_id, "SYSTEM", "NODE_DELETED", "WARNING", f"Removed topology metadata entry '{node_id}'.")
        st.rerun()


def render_settings(store, config: dict, sys_status: dict, slaves: list):
    ai_cfg = config.get("ai", {})
    ser_cfg = config.get("serial", {})
    gw_cfg = config.get("gateway_sync", {})
    coreiot_cfg = config.get("coreiot", {})

    c_left, c_right = st.columns([1.15, 1.0])

    # ---------- Left Column: Thresholds & Hardware Config (config.yaml) ----------
    with c_left:
        with st.container(border=True):
            st.markdown('<div class="gh-eyebrow">Agronomic & Gateway Config</div><h4 style="margin-top:0;">Alert Thresholds & Hardware Rules</h4>', unsafe_allow_html=True)
            st.caption(f"Reads and writes operational settings cleanly to `{get_active_config_path()}` while keeping CoreIOT secret tokens protected.")

            with st.form("sys_config_form"):
                t_col1, t_col2 = st.columns(2)
                temp_high = t_col1.number_input("Temp High Alert (°C)", 20.0, 50.0, float(ai_cfg.get("temp_high_threshold", 33.0)), step=0.5)
                temp_low = t_col2.number_input("Temp Low Alert (°C)", 5.0, 28.0, float(ai_cfg.get("temp_low_threshold", 18.0)), step=0.5)

                h_col1, h_col2 = st.columns(2)
                humi_high = h_col1.number_input("Humidity High Alert (%)", 50.0, 100.0, float(ai_cfg.get("humi_high_threshold", 88.0)), step=1.0)
                humi_low = h_col2.number_input("Humidity Low Alert (%)", 15.0, 75.0, float(ai_cfg.get("humi_low_threshold", 45.0)), step=1.0)

                v_col1, v_col2 = st.columns(2)
                vpd_high = v_col1.number_input("VPD High Alert (kPa)", 0.8, 4.0, float(ai_cfg.get("vpd_high_threshold", 1.8)), step=0.05)
                vpd_low = v_col2.number_input("VPD Low Alert (kPa)", 0.1, 1.2, float(ai_cfg.get("vpd_low_threshold", 0.45)), step=0.05)

                s_col1, s_col2 = st.columns(2)
                sample_sec = s_col1.number_input("Gateway Poll Interval (sec)", 1, 60, int(ai_cfg.get("sample_interval_sec", 2)), step=1)
                serial_port = s_col2.text_input("Fallback COM Port", value=str(ser_cfg.get("port", "COM3")))

                req_hw = st.toggle("Require Physical Hardware (Disable Gateway Synthetic Loop)", value=bool(ser_cfg.get("require_hardware", True)))
                auto_det = st.toggle("Auto-Detect ESP32 USB Serial Port", value=bool(ser_cfg.get("auto_detect", True)))
                gw_sync = st.toggle("Enable CoreIOT Gateway Sync Mode (T15: v1/gateway/*)", value=bool(gw_cfg.get("enabled", False)))

                if st.form_submit_button("Save Gateway Configuration", type="primary", width='stretch'):
                    saved_path = save_settings_to_config(
                        temp_high=temp_high,
                        temp_low=temp_low,
                        humi_high=humi_high,
                        humi_low=humi_low,
                        vpd_high=vpd_high,
                        vpd_low=vpd_low,
                        sample_interval_sec=sample_sec,
                        require_hardware=req_hw,
                        gateway_sync_enabled=gw_sync,
                        serial_port=serial_port,
                        auto_detect=auto_det,
                    )
                    st.success(f"Saved settings to `{saved_path}`. Restart `gateway_service.py` if polling/MQTT mode changed.")

    # ---------- Right Column: User & Environment Preferences + Pairing Reference ----------
    with c_right:
        with st.container(border=True):
            st.markdown('<div class="gh-eyebrow">Dashboard Preferences</div><h4 style="margin-top:0;">Environment & Display Settings</h4>', unsafe_allow_html=True)

            cur_demo = store.get_preference("demo_mode", "0") == "1"
            cur_refresh = int(store.get_preference("refresh_sec", "3") or "3")
            cur_crop = store.get_preference("crop_profile", "General Greenhouse")
            cur_operator = store.get_preference("operator_name", "Greenhouse Operator")

            with st.form("sys_pref_form"):
                op_name = st.text_input("Operator Name", value=cur_operator)
                default_crop = st.selectbox(
                    "Default Crop Profile",
                    CROP_PROFILE_OPTIONS,
                    index=CROP_PROFILE_OPTIONS.index(cur_crop) if cur_crop in CROP_PROFILE_OPTIONS else 0,
                )
                refresh_sec = st.select_slider("Live Auto-Refresh Cadence (sec)", options=[2, 3, 5, 10, 15], value=cur_refresh if cur_refresh in (2, 3, 5, 10, 15) else 3)
                demo_toggle = st.toggle(
                    "Enable Explicit Demo Preview Mode (Development / UI Testing Only)",
                    value=cur_demo,
                    help="Displays clearly labeled synthetic sensor trajectories when physical hardware is absent.",
                )

                if st.form_submit_button("Apply Preferences", type="primary", width='stretch'):
                    store.set_preference("operator_name", op_name.strip() or "Greenhouse Operator")
                    store.set_preference("crop_profile", default_crop)
                    store.set_preference("refresh_sec", str(refresh_sec))
                    store.set_preference("demo_mode", "1" if demo_toggle else "0")
                    st.session_state["crop_profile"] = default_crop
                    st.success("Dashboard preferences updated.")
                    st.rerun()

        with st.container(border=True):
            st.markdown('<div class="gh-eyebrow">CoreIOT & ESP-NOW Endpoints</div><h4 style="margin-top:0;">Connectivity Summary</h4>', unsafe_allow_html=True)
            tok_masked = mask_token(str(coreiot_cfg.get("access_token", "")))
            st.markdown(
                f"""
                - **CoreIOT Broker:** `{coreiot_cfg.get('broker', 'app.coreiot.io')}:{coreiot_cfg.get('port', 1883)}`
                - **Device Token:** `{tok_masked}`
                - **ESP-NOW Master AP Pairing:** Connect phone/PC to Wi-Fi **`SmartGreenhouse-AP`** and open **`http://192.168.4.1`** $\\to$ *Cài đặt & Quản lý Node*.
                - **Active Paired Slaves:** `{len(slaves)}` node(s) synchronized from Master.
                """,
            )
            st.markdown(
                f"Gateway Heartbeat: {pill_html('optimal', 'Active') if sys_status.get('gateway_online') else pill_html('offline', 'Offline')}",
                unsafe_allow_html=True,
            )

    # ---------- Advanced Metadata Topology Expander ----------
    with st.expander("Topology Metadata Registry (Advanced / Local Reference)", expanded=False):
        t1, t2 = st.columns(2)
        with t1:
            st.markdown("**Gateways & MasterNodes**")
            st.dataframe(pd.DataFrame(store.get_gateways()), width='stretch', hide_index=True)
            st.dataframe(pd.DataFrame(store.get_masters()), width='stretch', hide_index=True)
        with t2:
            st.markdown("**Registered Logical Nodes**")
            all_nodes = store.get_nodes()
            if all_nodes:
                nd_df = pd.DataFrame(all_nodes)[["node_id", "name", "master_id", "protocol", "mac_addr", "status"]]
                st.dataframe(nd_df, width='stretch', hide_index=True)
                del_id = st.selectbox("Select metadata entry to delete", [n["node_id"] for n in all_nodes], key="set_del_nid")
                if st.button("Delete Metadata Node", key="set_btn_del"):
                    _confirm_delete_node(store, del_id)
