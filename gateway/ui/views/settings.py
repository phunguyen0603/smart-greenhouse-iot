"""
Module 7: System Settings — Thresholds, hardware configuration, theme mode,
ESP-NOW pairing reference, and user/environment preferences.
"""

import pandas as pd
import streamlit as st
from ..tokens import CROP_PROFILE_OPTIONS, CROP_TARGET_SPECS
from ..config_manager import mask_token, save_settings_to_config, get_active_config_path
from ..components import pill_html, render_themed_table, build_fusion_options, format_fusion_label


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


def render_settings(store, config: dict, sys_status: dict, slaves: list, theme_mode: str = "light"):
    ai_cfg = config.get("ai", {})
    ser_cfg = config.get("serial", {})
    gw_cfg = config.get("gateway_sync", {})
    coreiot_cfg = config.get("coreiot", {})

    c_left, c_right = st.columns([1.15, 1.0])

    with c_left:
        with st.container(border=True):
            st.markdown('<div class="gh-eyebrow">Agronomic &amp; Gateway Config</div><h4 style="margin-top:0;">Alert Thresholds &amp; Hardware Rules</h4>', unsafe_allow_html=True)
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

    with c_right:
        with st.container(border=True):
            st.markdown('<div class="gh-eyebrow">Dashboard Preferences</div><h4 style="margin-top:0;">Appearance, Crop &amp; Display</h4>', unsafe_allow_html=True)

            cur_demo = store.get_preference("demo_mode", "0") == "1"
            cur_refresh = int(store.get_preference("refresh_sec", "3") or "3")
            cur_crop = store.get_preference("crop_profile", "General Greenhouse")
            cur_operator = store.get_preference("operator_name", "Greenhouse Operator")
            cur_theme = store.get_preference("theme_mode", theme_mode)
            cur_fusion = store.get_preference("sensor_fusion_mode", "auto")
            cur_rs_role = store.get_preference("rs485_2reg_role", "auto")
            if cur_rs_role not in ("auto", "air", "soil"):
                cur_rs_role = "auto"
            fusion_opts = build_fusion_options(slaves)
            if cur_fusion not in fusion_opts:
                cur_fusion = "auto"

            theme_labels = {"light": "Botanical Light Bento", "dark": "GroCloud Dark Pro"}
            rs_role_labels = {
                "auto": "Auto Detect (Heuristic)",
                "air": "Force Air Temp & Humidity (PR-300BYH-WS)",
                "soil": "Force Soil Temp & Moisture (2-Reg Probe)",
            }
            with st.form("sys_pref_form"):
                op_name = st.text_input("Operator Name", value=cur_operator)
                picked_theme = st.selectbox(
                    "Visual Theme",
                    ["light", "dark"],
                    index=0 if cur_theme != "dark" else 1,
                    format_func=lambda k: theme_labels[k],
                )
                default_crop = st.selectbox(
                    "Default Crop Profile",
                    CROP_PROFILE_OPTIONS,
                    index=CROP_PROFILE_OPTIONS.index(cur_crop) if cur_crop in CROP_PROFILE_OPTIONS else 0,
                )
                picked_fusion = st.selectbox(
                    "Multi-Node Sensor Fusion Mode",
                    fusion_opts,
                    index=fusion_opts.index(cur_fusion),
                    format_func=lambda m: format_fusion_label(m, slaves),
                    help="Auto prioritizes Master sensors with Slave fallback; Zone Average blends all active sensors; Node Only isolates one board.",
                )
                picked_rs_role = st.selectbox(
                    "2-Register RS485 Probe Mode",
                    ["auto", "air", "soil"],
                    index=["auto", "air", "soil"].index(cur_rs_role),
                    format_func=lambda k: rs_role_labels[k],
                    help="Override if a 2-register RS485 Soil probe shares Modbus signatures with an Air Temp/RH probe.",
                )
                refresh_sec = st.select_slider("Live Auto-Refresh Cadence (sec)", options=[2, 3, 5, 10, 15], value=cur_refresh if cur_refresh in (2, 3, 5, 10, 15) else 3)
                demo_toggle = st.toggle(
                    "Enable Explicit Demo Preview Mode (Development / UI Testing Only)",
                    value=cur_demo,
                    help="Displays clearly labeled synthetic sensor trajectories when physical hardware is absent.",
                )

                if st.form_submit_button("Apply Preferences", type="primary", width='stretch'):
                    store.set_preference("operator_name", op_name.strip() or "Greenhouse Operator")
                    store.set_preference("theme_mode", picked_theme)
                    store.set_preference("crop_profile", default_crop)
                    store.set_preference("sensor_fusion_mode", picked_fusion)
                    store.set_preference("rs485_2reg_role", picked_rs_role)
                    store.set_preference("refresh_sec", str(refresh_sec))
                    store.set_preference("demo_mode", "1" if demo_toggle else "0")
                    st.session_state["crop_profile"] = default_crop
                    st.session_state["theme_mode"] = picked_theme
                    st.session_state["sensor_fusion_mode"] = picked_fusion
                    st.success("Dashboard preferences updated.")
                    st.rerun()

        with st.container(border=True):
            st.markdown('<div class="gh-eyebrow">CoreIOT &amp; ESP-NOW Endpoints</div><h4 style="margin-top:0;">Connectivity Summary</h4>', unsafe_allow_html=True)
            tok_masked = mask_token(str(coreiot_cfg.get("access_token", "")))
            active_src_lbl = sys_status.get("active_source") or "Not Resolved"
            st.markdown(
                f"""
                - **CoreIOT Broker:** `{coreiot_cfg.get('broker', 'app.coreiot.io')}:{coreiot_cfg.get('port', 1883)}`
                - **Device Token:** `{tok_masked}`
                - **Active Sensor Source:** `{active_src_lbl}`
                - **ESP-NOW Master AP Pairing:** Connect phone/PC to Wi-Fi **`SmartGreenhouse-AP`** and open **`http://192.168.4.1`** $\\to$ *Cài đặt & Quản lý Node*.
                - **Active Paired Slaves:** `{len(slaves)}` node(s) synchronized from Master.
                """,
            )
            st.markdown(
                f"Gateway Heartbeat: {pill_html('optimal', 'Active') if sys_status.get('gateway_online') else pill_html('offline', 'Offline')}",
                unsafe_allow_html=True,
            )

    st.divider()
    with st.container(border=True):
        st.markdown('<div class="gh-eyebrow">Multi-Zone Architecture</div><h4 style="margin-top:0;">Greenhouse Zones &amp; Node Assignment</h4>', unsafe_allow_html=True)
        zones = store.get_zones()
        nz_map = store.get_node_zone_map()
        z_rows = [
            {
                "Zone ID": z["zone_id"],
                "Name": z["name"],
                "Crop": z["crop_profile"],
                "Temp (°C)": f"{z['temp_low']:.0f}-{z['temp_high']:.0f}",
                "Humi (%)": f"{z['humi_low']:.0f}-{z['humi_high']:.0f}",
                "Fusion": z["fusion_mode"],
            }
            for z in zones
        ]
        if z_rows:
            render_themed_table(pd.DataFrame(z_rows), theme_mode=theme_mode)

        zc1, zc2 = st.columns(2)
        with zc1:
            with st.form("zone_upsert_form"):
                st.markdown("**Create or Update Greenhouse Zone**")
                z_id_in = st.text_input("Zone ID (e.g. ZONE_B)", value="ZONE_B")
                z_name_in = st.text_input("Zone Display Name", value="Zone B · Propagation Bay")
                z_crop_in = st.selectbox("Zone Crop Profile", CROP_PROFILE_OPTIONS, key="z_crop_sel")
                z_fus_in = st.selectbox("Zone Default Fusion", ["auto", "average"], key="z_fus_sel")
                if st.form_submit_button("Save Zone", width='stretch'):
                    spec = CROP_TARGET_SPECS.get(z_crop_in, {})
                    t_lo, t_hi = spec.get("temp_opt", (18.0, 33.0))
                    h_lo, h_hi = spec.get("humi_opt", (45.0, 88.0))
                    v_lo, v_hi = spec.get("vpd_opt", (0.45, 1.80))
                    saved_zid = store.upsert_zone(
                        zone_id=z_id_in,
                        name=z_name_in,
                        crop_profile=z_crop_in,
                        temp_high=t_hi,
                        temp_low=t_lo,
                        humi_high=h_hi,
                        humi_low=h_lo,
                        vpd_high=v_hi,
                        vpd_low=v_lo,
                        fusion_mode=z_fus_in,
                    )
                    st.success(f"Saved zone `{saved_zid}`.")
                    st.rerun()

            rem_zones = [z["zone_id"] for z in zones if z["zone_id"] != "ZONE_A"]
            if rem_zones:
                del_zid = st.selectbox("Delete Custom Zone", rem_zones, key="del_zone_sel")
                if st.button("Delete Selected Zone", key="del_zone_btn", width='stretch'):
                    store.delete_zone(del_zid)
                    if st.session_state.get("active_zone") == del_zid:
                        st.session_state["active_zone"] = "ZONE_A"
                        store.set_preference("active_zone", "ZONE_A")
                    st.success(f"Deleted `{del_zid}` (nodes reassigned to ZONE_A).")
                    st.rerun()

        with zc2:
            with st.form("node_zone_assign_form"):
                st.markdown("**Assign Physical Node to Zone**")
                node_choices = ["Master-YoloUNO"] + [s["mac"] for s in slaves if s.get("mac")]
                node_labels = {"Master-YoloUNO": "Master-YoloUNO"}
                for s in slaves:
                    if s.get("mac"):
                        node_labels[s["mac"]] = f"{s.get('device_id') or s['mac']} ({s['mac']})"
                picked_node = st.selectbox("Physical Node", node_choices, format_func=lambda k: node_labels.get(k, k))
                z_ids = [z["zone_id"] for z in zones] or ["ZONE_A"]
                cur_assigned = nz_map.get(picked_node, "ZONE_A")
                if cur_assigned not in z_ids:
                    cur_assigned = z_ids[0]
                picked_z = st.selectbox("Target Zone", z_ids, index=z_ids.index(cur_assigned))
                if st.form_submit_button("Assign Node Zone", type="primary", width='stretch'):
                    store.set_node_zone(picked_node, picked_z)
                    st.success(f"Assigned `{node_labels.get(picked_node, picked_node)}` -> `{picked_z}`.")
                    st.rerun()

    with st.expander("Topology Metadata Registry (Advanced / Local Reference)", expanded=False):
        t1, t2 = st.columns(2)
        with t1:
            st.markdown("**Gateways & MasterNodes**")
            render_themed_table(pd.DataFrame(store.get_gateways()), theme_mode=theme_mode)
            render_themed_table(pd.DataFrame(store.get_masters()), theme_mode=theme_mode)
        with t2:
            st.markdown("**Registered Logical Nodes**")
            all_nodes = store.get_nodes()
            if all_nodes:
                nd_df = pd.DataFrame(all_nodes)[["node_id", "name", "master_id", "protocol", "mac_addr", "status"]]
                render_themed_table(nd_df, theme_mode=theme_mode)
                del_id = st.selectbox("Select metadata entry to delete", [n["node_id"] for n in all_nodes], key="set_del_nid")
                if st.button("Delete Metadata Node", key="set_btn_del"):
                    _confirm_delete_node(store, del_id)
