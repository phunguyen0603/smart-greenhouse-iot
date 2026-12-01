"""
Module 2: Sensor Monitoring — Temperature, Humidity, Soil Moisture,
plus explicit hardware diagnostics for Soil Temp, CO2, and Light Intensity.
"""

import pandas as pd
import streamlit as st
from ..tokens import COLORS, CAPABILITY_FLAGS
from ..charts import render_metric_chart, render_vpd_chart
from ..components import pill_html, html_clean


def render_sensors(store, df, has_rows: bool, health: dict, sys_status: dict, slaves: list, config: dict, demo_mode: bool):
    ai_cfg = config.get("ai", {})
    t_low, t_high = float(ai_cfg.get("temp_low_threshold", 18.0)), float(ai_cfg.get("temp_high_threshold", 33.0))
    h_low, h_high = float(ai_cfg.get("humi_low_threshold", 45.0)), float(ai_cfg.get("humi_high_threshold", 88.0))
    vpd_low, vpd_high = float(ai_cfg.get("vpd_low_threshold", 0.45)), float(ai_cfg.get("vpd_high_threshold", 1.80))

    m_caps = int(sys_status.get("master_caps", 0))
    m_has_dht = bool(m_caps & CAPABILITY_FLAGS["dht20"]) or (not m_caps and has_rows) or demo_mode
    m_has_soil = bool(m_caps & CAPABILITY_FLAGS["soil"]) and (bool(sys_status.get("serial_ready")) or demo_mode)

    # Time range filter on historical telemetry
    has_data = df is not None and not df.empty and (health["is_live"] or demo_mode or has_rows)
    window_choice = st.radio(
        "Historical Chart Window",
        ["Last 15 min", "Last 1 hour", "Last 6 hours", "All Buffered Points"],
        horizontal=True,
        key="sensors_window",
    )

    filtered_df = df
    if has_data and window_choice != "All Buffered Points":
        mins = 15 if window_choice == "Last 15 min" else (60 if window_choice == "Last 1 hour" else 360)
        cutoff = df["timestamp"].max() - pd.Timedelta(minutes=mins)
        sub = df[df["timestamp"] >= cutoff]
        if not sub.empty:
            filtered_df = sub

    latest = filtered_df.iloc[-1] if has_data else None

    # ---------- Section 1: Master Node Climate Sensors ----------
    st.markdown('<div class="gh-eyebrow">Primary Telemetry · Master ESP32-S3</div><h3 style="margin-top:0;">Climate & Transpiration Sensors</h3>', unsafe_allow_html=True)

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        val = f"{latest['temperature']:.2f} °C" if (latest is not None and m_has_dht) else "Not Connected"
        st.metric("Air Temperature (DHT20)", val, help=f"Normal range: {t_low:.0f}–{t_high:.0f} °C")
    with c2:
        val = f"{latest['humidity']:.1f} %" if (latest is not None and m_has_dht) else "Not Connected"
        st.metric("Relative Humidity (DHT20)", val, help=f"Normal range: {h_low:.0f}–{h_high:.0f} %")
    with c3:
        val = f"{latest['vpd']:.3f} kPa" if (latest is not None and m_has_dht) else "Not Connected"
        st.metric("Vapor Pressure Deficit", val, help=f"Optimal envelope: {vpd_low:.2f}–{vpd_high:.2f} kPa")
    with c4:
        s_val = f"{float(sys_status.get('master_soil', 0.0)):.1f} %" if m_has_soil else "Not Installed"
        st.metric("Master Soil Moisture (A0)", s_val, help="Auto-detected analog soil probe on Master GPIO 1")

    if has_data and not filtered_df.empty:
        g1, g2, g3 = st.columns(3)
        with g1:
            with st.container(border=True):
                ch = render_metric_chart(filtered_df, "temperature", "Temperature (°C)", min_opt=t_low, max_opt=t_high)
                if ch:
                    st.altair_chart(ch, width='stretch')
        with g2:
            with st.container(border=True):
                ch = render_metric_chart(filtered_df, "humidity", "Humidity (%)", min_opt=h_low, max_opt=h_high)
                if ch:
                    st.altair_chart(ch, width='stretch')
        with g3:
            with st.container(border=True):
                ch = render_vpd_chart(filtered_df, vpd_low=vpd_low, vpd_high=vpd_high, height=230)
                if ch:
                    st.altair_chart(ch, width='stretch')
    else:
        st.info("Historical sensor charts will appear once telemetry packets arrive or Demo Mode is enabled.")

    st.divider()

    # ---------- Section 2: ESP-NOW Auto-Detected Slave Sensors ----------
    st.markdown('<div class="gh-eyebrow">Zone Telemetry · Auto-Detected Hardware</div><h3 style="margin-top:0;">ESP-NOW Slave Node Sensors</h3>', unsafe_allow_html=True)

    if not slaves:
        st.caption("No ESP-NOW Slaves connected. Pair Slave nodes at `192.168.4.1` via SmartGreenhouse-AP.")
    else:
        for s in slaves:
            caps = int(s.get("caps_mask", 0))
            has_dht = bool(caps & CAPABILITY_FLAGS["dht20"])
            has_soil = bool(caps & CAPABILITY_FLAGS["soil"])
            online = bool(s.get("online", 0))

            with st.container(border=True):
                h1, h2 = st.columns([3, 1])
                h1.markdown(f"**{s['device_id']}** · `{s['mac']}`")
                h2.markdown(pill_html("optimal", "Online") if online else pill_html("offline", "Disconnected"), unsafe_allow_html=True)

                if not (has_dht or has_soil):
                    st.caption("No sensors detected on this Slave node.")
                else:
                    cols = st.columns(3)
                    with cols[0]:
                        st.metric("Zone Air Temp", f"{s['temperature']:.1f} °C" if (has_dht and online) else "Not Connected")
                    with cols[1]:
                        st.metric("Zone Humidity", f"{s['humidity']:.1f} %" if (has_dht and online) else "Not Connected")
                    with cols[2]:
                        st.metric("Soil Moisture", f"{s['soil_moisture']:.1f} %" if (has_soil and online) else "Not Connected")

    st.divider()

    # ---------- Section 3: Extended Environmental Sensor Matrix ----------
    st.markdown('<div class="gh-eyebrow">Hardware Inventory</div><h3 style="margin-top:0;">Extended Greenhouse Sensors</h3>', unsafe_allow_html=True)
    st.caption("Only physically connected sensors report numerical telemetry. Uninstalled probes are explicitly flagged.")

    e1, e2, e3 = st.columns(3)
    unavailable_specs = [
        ("Soil Temperature", "No DS18B20 / RS485 probe detected", "Requires 1-Wire (DS18B20) or Modbus RS485 soil probe."),
        ("CO2 Concentration", "No NDIR / SCD4x sensor detected", "Requires I2C SCD40/SCD41 or MH-Z19 UART sensor."),
        ("Light Intensity (PAR/Lux)", "No BH1750 / VEML7700 detected", "Requires I2C BH1750 lux probe on Master or Slave bus."),
    ]
    for col, (title, badge_txt, note) in zip((e1, e2, e3), unavailable_specs):
        with col:
            st.markdown(
                html_clean(f"""
                <div class="gh-card-muted">
                    <div class="gh-kpi-label">{title}</div>
                    <div class="gh-kpi-val" style="color:{COLORS['muted_slate']};">N/A</div>
                    <div style="margin:0.45rem 0;">{pill_html("offline", "Not Installed")}</div>
                    <div style="font-size:0.78rem; color:{COLORS['muted_slate']};">{badge_txt}. {note}</div>
                </div>
                """),
                unsafe_allow_html=True,
            )
