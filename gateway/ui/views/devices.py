"""
Module 3: Device Control — Master & Auto-Detected ESP-NOW Slave Actuators
with explicit confirmations and verified backend state.
"""

import streamlit as st
from ..tokens import get_theme, CAPABILITY_FLAGS
from ..assets import svg_icon
from ..components import pill_html, enqueue_confirmed_command, render_command_ledger, html_clean


@st.dialog("Confirm Critical Actuation")
def _confirm_critical_dialog(title: str, description: str, on_confirm_args: dict, store, sys_status: dict, demo_mode: bool):
    st.markdown(f"**{title}**")
    st.write(description)
    c1, c2 = st.columns(2)
    if c1.button("Cancel", key="dlg_cancel", width='stretch'):
        st.rerun()
    if c2.button("Confirm Execute", type="primary", key="dlg_confirm", width='stretch'):
        if on_confirm_args.get("switch_manual"):
            store.set_preference("control_mode", "MANUAL")
        ok = enqueue_confirmed_command(
            store,
            on_confirm_args["node_id"],
            on_confirm_args["method"],
            on_confirm_args["params"],
            sys_status,
            demo_mode,
        )
        if ok:
            st.toast(f"Dispatched {on_confirm_args['label']} — awaiting hardware ACK.")
        st.rerun()


def render_devices(store, df, has_rows: bool, health: dict, sys_status: dict, slaves: list, demo_mode: bool, theme_mode: str = "light"):
    t = get_theme(theme_mode)
    gw_ok = bool(sys_status.get("gateway_online"))
    ser_ok = bool(sys_status.get("serial_connected"))
    mqtt_ok = bool(sys_status.get("mqtt_connected"))

    control_mode = str(store.get_preference("control_mode", "MANUAL") or "MANUAL").strip().upper()
    is_auto = control_mode == "AUTO"
    mode_badge = pill_html("optimal", "AUTO · AI & Rules Active") if is_auto else pill_html("warning", "MANUAL · Operator Control")
    auto_note = (
        "AUTO Mode: Gateway automatically adjusts Fan & Pump on HEAT_STRESS / MOLD_RISK / Irrigation Rules."
        if is_auto
        else ("MANUAL Mode: Automation paused — full operator control without conflicts." if mqtt_ok else "MANUAL Mode (Local Only · CoreIOT MQTT Offline)")
    )
    st.markdown(
        html_clean(
            f"""
            <div class="gh-card">
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.75rem;">
                    <div>
                        <div class="gh-eyebrow">Actuation Mode &amp; Link Safety</div>
                        <strong style="font-size:1.02rem; color:{t['text_primary']};">{auto_note}</strong>
                        <div style="font-size:0.82rem; color:{t['text_secondary']}; margin-top:0.2rem;">
                            Commands enter SQLite queue and show <em>Confirmed</em> only after physical node telemetry/heartbeat echoes back.
                        </div>
                    </div>
                    <div style="display:flex; gap:0.45rem; align-items:center; flex-wrap:wrap;">
                        {mode_badge}
                        {pill_html("optimal", "Link Ready") if (gw_ok and (ser_ok or not sys_status.get("require_hardware", True))) else pill_html("critical", "Hardware Disconnected")}
                    </div>
                </div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )

    sw_col1, sw_col2 = st.columns([1.4, 2.6])
    with sw_col1:
        new_auto = st.toggle(
            "Auto Climate & Irrigation Mode (AUTO / MANUAL)",
            value=is_auto,
            disabled=demo_mode,
            key="dev_control_mode_toggle",
            help="ON = AUTO (tự bật/tắt Quạt & Bơm theo TinyML HEAT_STRESS/MOLD_RISK và quy tắc tưới). OFF = MANUAL.",
        )
        if not demo_mode and new_auto != is_auto:
            new_mode = "AUTO" if new_auto else "MANUAL"
            store.set_preference("control_mode", new_mode)
            store.record_event("Gateway", "SYSTEM", "CONTROL_MODE_CHANGE", "INFO", f"Operator switched actuation mode to {new_mode}.")
            st.rerun()
    with sw_col2:
        if is_auto:
            st.info("AUTO mode active — switch to MANUAL above to adjust Fans or Pumps manually.")
        else:
            st.caption("MANUAL mode active — Gateway automation is paused so your manual controls will not be overridden.")

    latest = df.iloc[-1] if (df is not None and not df.empty and (health["is_live"] or demo_mode or has_rows)) else None

    m_caps = int(sys_status.get("master_caps", 0))
    m_has_fan = bool(m_caps & CAPABILITY_FLAGS["fan"])
    m_has_pump = bool(m_caps & CAPABILITY_FLAGS["pump"])
    m_has_lcd = bool(m_caps & CAPABILITY_FLAGS["lcd"])
    has_slaves = len(slaves) > 0

    m_caps_tags = [lbl for key, lbl in [("dht20", "DHT20"), ("lcd", "LCD"), ("fan", "Fan PWM"), ("pump", "Pump"), ("soil", "Soil"), ("light_lux", "Lux"), ("co2", "CO2"), ("rs485", "RS485")] if m_caps & CAPABILITY_FLAGS[key]]
    st.markdown(
        f'<div class="gh-eyebrow">Master YoloUNO (ESP32-S3) · Auto-Detected: {", ".join(m_caps_tags) or "Onboard LED Only"}</div>'
        f'<h3 style="margin-top:0;">Local Master Controls</h3>',
        unsafe_allow_html=True,
    )

    m_fan = bool(sys_status.get("master_fan_state")) if sys_status.get("serial_ready") else (bool(latest["fan_state"]) if latest is not None else False)
    m_fan_spd = int(sys_status.get("master_fan_speed", 100 if m_fan else 0)) if (sys_status.get("serial_ready") or demo_mode) else (100 if m_fan else 0)
    m_pump = bool(sys_status.get("master_pump_state")) if sys_status.get("serial_ready") else (bool(latest["pump_state"]) if latest is not None else False)
    m_lcd = bool(sys_status.get("master_lcd_state", True))
    m_light = bool(sys_status.get("master_light_state", True)) if sys_status.get("serial_ready") else (bool(latest["light_state"]) if latest is not None else True)

    mc1, mc2, mc3 = st.columns(3)
    with mc1:
        with st.container(border=True):
            if m_has_fan or m_caps == 0:
                fan_src = "Local PWM (D3/D4)" if m_has_fan else "Local Master PWM (Standby)"
                st.markdown(
                    f'<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.4rem;">'
                    f'<span style="font-weight:700; display:flex; align-items:center; gap:0.4rem;">{svg_icon("fan", 16, t["accent"])} Ventilation Fan</span>'
                    f'{pill_html("optimal", f"ON · {m_fan_spd}%") if m_fan else pill_html("offline", "OFF · 0%")}</div>'
                    f'<div style="font-size:0.75rem; color:{t["text_secondary"]}; margin-bottom:0.35rem;">{fan_src}</div>',
                    unsafe_allow_html=True,
                )
                spd_pick = st.slider("Master Fan PWM (%)", 0, 100, m_fan_spd, step=10, disabled=demo_mode or is_auto, key="m_fan_pwm")
                if st.button("Apply Fan PWM", key="m_fan_apply", disabled=demo_mode or is_auto, width='stretch'):
                    if enqueue_confirmed_command(store, "Master", "setStateFAN", spd_pick, sys_status, demo_mode):
                        st.toast(f"Master Fan PWM ({spd_pick}%) queued — awaiting ACK")
            else:
                st.markdown(f"**Ventilation Fan**  \n{pill_html('offline', 'Not Equipped')}", unsafe_allow_html=True)
                st.caption("No Fan detected on Master `D3/D4`. Paired Slave fans remain independently controllable below.")

    with mc2:
        with st.container(border=True):
            if m_has_pump or m_caps == 0:
                pump_src = "Local USB Pump (D5/D6)" if m_has_pump else "Local Master Pump (Standby)"
                st.markdown(
                    f'<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.4rem;">'
                    f'<span style="font-weight:700; display:flex; align-items:center; gap:0.4rem;">{svg_icon("droplet", 16, t["chart_humi"])} Irrigation Pump</span>'
                    f'{pill_html("optimal", "ON (1)") if m_pump else pill_html("offline", "OFF (0)")}</div>'
                    f'<div style="font-size:0.75rem; color:{t["text_secondary"]}; margin-bottom:0.55rem;">{pump_src}</div>',
                    unsafe_allow_html=True,
                )
                b1, b2 = st.columns(2)
                if b1.button("Pump ON", key="m_pump_on", disabled=demo_mode or is_auto, width='stretch'):
                    _confirm_critical_dialog(
                        "Activate Master Irrigation Pump",
                        "Turns on Local Master D5/D6 pump only (isolated from paired ESP-NOW Slaves). Verify water reservoir & drainage first.",
                        {"node_id": "Master", "method": "setStatePUMP", "params": True, "label": "Master Pump ON"},
                        store,
                        sys_status,
                        demo_mode,
                    )
                if b2.button("Pump OFF", key="m_pump_off", disabled=demo_mode or is_auto, width='stretch'):
                    if enqueue_confirmed_command(store, "Master", "setStatePUMP", False, sys_status, demo_mode):
                        st.toast("Pump OFF queued — awaiting Master ACK")
            else:
                st.markdown(f"**Irrigation Pump**  \n{pill_html('offline', 'Not Equipped')}", unsafe_allow_html=True)
                st.caption("No Pump detected on Master `D5/D6`. Paired Slave pumps remain independently controllable below.")

    with mc3:
        with st.container(border=True):
            st.markdown(
                f'<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.4rem;">'
                f'<span style="font-weight:700; display:flex; align-items:center; gap:0.4rem;">{svg_icon("lightbulb", 16, t["warn"])} Grow Lighting</span>'
                f'{pill_html("optimal", "ON") if m_light else pill_html("offline", "OFF")}</div>'
                f'<div style="font-size:0.75rem; color:{t["text_secondary"]}; margin-bottom:0.55rem;">D7 · 4-LED Full-Spectrum RGB</div>',
                unsafe_allow_html=True,
            )
            b1, b2 = st.columns(2)
            if b1.button("Light ON", key="m_light_on", disabled=demo_mode, width='stretch'):
                if enqueue_confirmed_command(store, "Master", "setStateLED", True, sys_status, demo_mode):
                    st.toast("Grow Light ON queued")
            if b2.button("Light OFF", key="m_light_off", disabled=demo_mode, width='stretch'):
                if enqueue_confirmed_command(store, "Master", "setStateLED", False, sys_status, demo_mode):
                    st.toast("Grow Light OFF queued")

            if m_has_lcd:
                st.divider()
                st.markdown(f"**Master LCD Backlight (I2C)**  \n{pill_html('optimal', 'ON (1)') if m_lcd else pill_html('offline', 'OFF (0)')}", unsafe_allow_html=True)
                lb1, lb2 = st.columns(2)
                if lb1.button("LCD ON", key="m_lcd_on", disabled=demo_mode, width='stretch'):
                    if enqueue_confirmed_command(store, "Master", "setStateLCD", True, sys_status, demo_mode):
                        st.toast("Master LCD ON queued")
                if lb2.button("LCD OFF", key="m_lcd_off", disabled=demo_mode, width='stretch'):
                    if enqueue_confirmed_command(store, "Master", "setStateLCD", False, sys_status, demo_mode):
                        st.toast("Master LCD OFF queued")

    st.divider()

    st.markdown('<div class="gh-eyebrow">Wireless Zone Nodes (ESP-NOW)</div><h3 style="margin-top:0;">Paired Slave Devices</h3>', unsafe_allow_html=True)
    if not slaves:
        st.info("No paired ESP-NOW Slaves detected. Open `192.168.4.1` via SmartGreenhouse-AP to pair a Slave node.")
    else:
        for s in slaves:
            mac = s["mac"]
            caps = int(s.get("caps_mask", 0))
            online = bool(s.get("online", 0))
            has_fan = bool(caps & CAPABILITY_FLAGS["fan"])
            has_pump = bool(caps & CAPABILITY_FLAGS["pump"])
            has_lcd = bool(caps & CAPABILITY_FLAGS["lcd"])

            with st.container(border=True):
                top_l, top_r = st.columns([3, 1])
                top_l.markdown(
                    f'<div style="display:flex; align-items:center; gap:0.5rem;">'
                    f'<span class="gh-dot {"gh-dot-online" if online else "gh-dot-off"}"></span>'
                    f'<strong>{s["device_id"]}</strong> <span class="gh-mono" style="color:{t["text_secondary"]};">{mac}</span></div>',
                    unsafe_allow_html=True,
                )
                top_r.markdown(pill_html("optimal", "Online") if online else pill_html("critical", "Disconnected"), unsafe_allow_html=True)

                if not (has_fan or has_pump or has_lcd):
                    st.caption("No controllable actuators detected on this Slave node.")
                    continue

                c_fan, c_pump, c_lcd = st.columns(3)
                with c_fan:
                    if has_fan:
                        cur_spd = int(s.get("fan_speed", 100 if s.get("fan_state") else 0))
                        st.markdown(f"**Fan PWM (`D3/D4`):** `{cur_spd}%`")
                        target_spd = st.slider("PWM Speed (%)", 0, 100, cur_spd, step=10, disabled=demo_mode or is_auto or (not online), key=f"dev_fan_{mac}")
                        if st.button("Apply Fan Speed", key=f"dev_fan_apply_{mac}", disabled=demo_mode or is_auto or (not online), width='stretch'):
                            if enqueue_confirmed_command(store, mac, "SLAVE_CMD", {"mac": mac, "target": "fan", "state": target_spd}, sys_status, demo_mode):
                                st.toast(f"Dispatched {s['device_id']} Fan PWM -> {target_spd}%")
                    else:
                        st.markdown(f"**Fan PWM**  \n{pill_html('offline', 'Not Equipped')}", unsafe_allow_html=True)

                with c_pump:
                    if has_pump:
                        p_on = bool(s.get("pump_state", 0))
                        st.markdown(f"**Water Pump (`D5/D6`):** {pill_html('optimal', 'ON (1)') if p_on else pill_html('offline', 'OFF (0)')}", unsafe_allow_html=True)
                        pb1, pb2 = st.columns(2)
                        if pb1.button("Pump ON", key=f"dev_pump_on_{mac}", disabled=demo_mode or is_auto or (not online), width='stretch'):
                            _confirm_critical_dialog(
                                f"Activate Pump on {s['device_id']}",
                                f"Confirm activating USB Water Pump (`{mac}`). Pump will remain ON until stopped or failsafe triggers.",
                                {"node_id": mac, "method": "SLAVE_CMD", "params": {"mac": mac, "target": "pump", "state": 1}, "label": f"{s['device_id']} Pump ON"},
                                store,
                                sys_status,
                                demo_mode,
                            )
                        if pb2.button("Pump OFF", key=f"dev_pump_off_{mac}", disabled=demo_mode or is_auto or (not online), width='stretch'):
                            if enqueue_confirmed_command(store, mac, "SLAVE_CMD", {"mac": mac, "target": "pump", "state": 0}, sys_status, demo_mode):
                                st.toast(f"Pump OFF sent to {s['device_id']}")
                    else:
                        st.markdown(f"**Water Pump**  \n{pill_html('offline', 'Not Equipped')}", unsafe_allow_html=True)

                with c_lcd:
                    if has_lcd:
                        l_on = bool(s.get("lcd_state", 1))
                        st.markdown(f"**LCD Backlight (`I2C`):** {pill_html('optimal', 'ON (1)') if l_on else pill_html('offline', 'OFF (0)')}", unsafe_allow_html=True)
                        lb1, lb2 = st.columns(2)
                        if lb1.button("LCD ON", key=f"dev_lcd_on_{mac}", disabled=not online, width='stretch'):
                            if enqueue_confirmed_command(store, mac, "SLAVE_CMD", {"mac": mac, "target": "lcd", "state": 1}, sys_status, demo_mode):
                                st.toast("LCD ON sent")
                        if lb2.button("LCD OFF", key=f"dev_lcd_off_{mac}", disabled=not online, width='stretch'):
                            if enqueue_confirmed_command(store, mac, "SLAVE_CMD", {"mac": mac, "target": "lcd", "state": 0}, sys_status, demo_mode):
                                st.toast("LCD OFF sent")
                    else:
                        st.markdown(f"**LCD Display**  \n{pill_html('offline', 'Not Equipped')}", unsafe_allow_html=True)

    if has_slaves:
        st.write("")
        with st.container(border=True):
            st.markdown('<div class="gh-eyebrow">Explicit Mesh Broadcast</div><h4 style="margin:0 0 0.35rem 0;">All Paired Slaves (ESP-NOW Group Command)</h4>', unsafe_allow_html=True)
            st.caption("Sends an encrypted unicast command to all currently paired Slave nodes without affecting Master's own local relays.")
            mb1, mb2 = st.columns(2)
            with mb1:
                mesh_fan_spd = st.slider("All-Slaves Fan PWM (%)", 0, 100, 50, step=10, disabled=demo_mode or is_auto, key="mesh_fan_spd")
                if st.button("Broadcast Fan PWM to Slaves", key="mesh_fan_apply", disabled=demo_mode or is_auto, width='stretch'):
                    if enqueue_confirmed_command(store, "MESH", "MESH_CMD", {"target": "fan", "state": mesh_fan_spd}, sys_status, demo_mode):
                        st.toast(f"Mesh Fan PWM ({mesh_fan_spd}%) queued for all Slaves")
            with mb2:
                st.markdown("**All-Slaves Irrigation Pump**")
                mp1, mp2 = st.columns(2)
                if mp1.button("All Slaves Pump ON", key="mesh_pump_on", disabled=demo_mode or is_auto, width='stretch'):
                    _confirm_critical_dialog(
                        "Broadcast Pump ON to All Slaves",
                        "Turns on water pumps across ALL paired ESP-NOW Slave nodes simultaneously.",
                        {"node_id": "MESH", "method": "MESH_CMD", "params": {"target": "pump", "state": 1}, "label": "All-Slaves Pump ON"},
                        store,
                        sys_status,
                        demo_mode,
                    )
                if mp2.button("All Slaves Pump OFF", key="mesh_pump_off", disabled=demo_mode or is_auto, width='stretch'):
                    if enqueue_confirmed_command(store, "MESH", "MESH_CMD", {"target": "pump", "state": 0}, sys_status, demo_mode):
                        st.toast("Mesh Pump OFF queued for all Slaves")

    st.divider()
    v_col, ledger_col = st.columns([1, 1.8])
    with v_col:
        with st.container(border=True):
            st.markdown('<div class="gh-eyebrow">Zone Valves</div><h4 style="margin:0 0 0.4rem 0;">Irrigation Solenoid Valves</h4>', unsafe_allow_html=True)
            st.markdown(pill_html("offline", "Not Installed"), unsafe_allow_html=True)
            st.caption("No dedicated solenoid valve relay channel configured. Submersible pumps are driven directly via Slave `D5/D6` USB switch.")
            st.markdown("---")
            if st.button("Emergency All-Actuators OFF", type="primary", key="dev_estop", disabled=demo_mode, width='stretch'):
                _confirm_critical_dialog(
                    "Emergency Shutoff — All Actuators OFF",
                    "Stops Fan, Pump, and Grow Light on Master AND ALL paired Slaves immediately and switches control mode to MANUAL.",
                    {"node_id": "ALL_NODES", "method": "EMERGENCY_STOP", "params": {"all_off": True}, "label": "Emergency All-Actuators OFF", "switch_manual": True},
                    store,
                    sys_status,
                    demo_mode,
                )

    with ledger_col:
        with st.container(border=True):
            st.markdown('<div class="gh-eyebrow">Backend Confirmation Ledger</div><h4 style="margin:0 0 0.4rem 0;">Recent Control Commands</h4>', unsafe_allow_html=True)
            render_command_ledger(store, limit=8, theme_mode=theme_mode)
