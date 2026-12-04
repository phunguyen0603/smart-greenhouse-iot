"""
Module 2: Sensor Monitoring — Dual-Theme Bento Telemetry, Slave Nodes & Hardware Diagnostics.
"""

import pandas as pd
import streamlit as st
from ..tokens import get_theme, CAPABILITY_FLAGS
from ..assets import svg_icon
from ..charts import render_metric_chart, render_vpd_chart
from ..components import (
    pill_html,
    build_sparkline_svg,
    html_clean,
    resolve_ui_zone_state,
    calc_vpd_kpa,
    rs485_is_soil,
    render_themed_table,
)


def render_sensors(
    store,
    df,
    has_rows: bool,
    health: dict,
    sys_status: dict,
    slaves: list,
    config: dict,
    demo_mode: bool,
    theme_mode: str = "light",
):
    t = get_theme(theme_mode)
    ai_cfg = config.get("ai", {})
    t_low, t_high = float(ai_cfg.get("temp_low_threshold", 18.0)), float(ai_cfg.get("temp_high_threshold", 33.0))
    h_low, h_high = float(ai_cfg.get("humi_low_threshold", 45.0)), float(ai_cfg.get("humi_high_threshold", 88.0))
    vpd_low, vpd_high = float(ai_cfg.get("vpd_low_threshold", 0.45)), float(ai_cfg.get("vpd_high_threshold", 1.80))

    fusion_mode = st.session_state.get("sensor_fusion_mode", store.get_preference("sensor_fusion_mode", "auto"))
    cur_zone_id = sys_status.get("active_zone", "ZONE_A")
    cur_zone_name = sys_status.get("active_zone_name") or "Zone A"
    role_pref = store.get_preference("rs485_2reg_role", "auto")
    base_zone = sys_status.get("_zone") or resolve_ui_zone_state(
        store, df, has_rows, sys_status, slaves, demo_mode, fusion_mode=fusion_mode, config=config, zone_id=cur_zone_id
    )

    nz_map = store.get_node_zone_map()
    zone_slaves = [s for s in (slaves or []) if nz_map.get(s.get("mac"), "ZONE_A") == cur_zone_id]
    scope_opts = ["__zone__", "Master-YoloUNO"] + [s["mac"] for s in (slaves or []) if s.get("mac")]
    scope_labels = {"__zone__": f"{cur_zone_name} Stream ({base_zone['active_source']})", "Master-YoloUNO": "Master-YoloUNO Only"}
    for s in (slaves or []):
        if s.get("mac"):
            scope_labels[s["mac"]] = f"{s.get('device_id') or s['mac']} Only"

    c_win, c_scope = st.columns([1.45, 1.0])
    with c_win:
        window_choice = st.radio(
            "Historical Chart Window",
            ["Last 15 min", "Last 1 hour", "Last 6 hours", "All Buffered Points"],
            horizontal=True,
            key="sensors_window",
        )
    with c_scope:
        picked_scope = st.selectbox(
            "Inspect Node / Zone",
            scope_opts,
            format_func=lambda k: scope_labels.get(k, k),
            key="sensors_node_scope",
        )

    zone = (
        base_zone
        if picked_scope == "__zone__"
        else resolve_ui_zone_state(store, df, has_rows, sys_status, slaves, demo_mode, fusion_mode=f"node:{picked_scope}", config=config, zone_id=cur_zone_id)
    )
    scoped_df = zone["df"]
    has_clim = bool(zone["has_valid_climate"]) and (health["is_live"] or demo_mode or not scoped_df.empty)
    has_data = scoped_df is not None and not scoped_df.empty and has_clim

    filtered_df = scoped_df
    if has_data and window_choice != "All Buffered Points":
        mins = 15 if window_choice == "Last 15 min" else (60 if window_choice == "Last 1 hour" else 360)
        cutoff = scoped_df["timestamp"].max() - pd.Timedelta(minutes=mins)
        sub = scoped_df[scoped_df["timestamp"] >= cutoff]
        if not sub.empty:
            filtered_df = sub

    latest = filtered_df.iloc[-1] if has_data else None
    soil_val_num = zone["soil_avg"]
    has_soil = soil_val_num is not None

    st.markdown(
        f'<div class="gh-eyebrow">Active Telemetry &middot; Source: {zone["active_source"]}</div>'
        '<h3 style="margin-top:0;">Climate &amp; Transpiration Sensors</h3>',
        unsafe_allow_html=True,
    )

    t_series = filtered_df["temperature"].tolist() if (latest is not None) else []
    h_series = filtered_df["humidity"].tolist() if (latest is not None) else []
    v_series = filtered_df["vpd"].tolist() if (latest is not None) else []

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        val = f"{float(latest['temperature']):.2f}" if (latest is not None) else "N/A"
        unit = "°C" if val != "N/A" else ""
        st.markdown(
            html_clean(
                f"""
                <div class="gh-kpi-bento">
                    <div class="gh-kpi-head">
                        <div class="gh-kpi-title-wrap">{svg_icon('thermometer', 16, t['chart_temp'])} Air Temp</div>
                    </div>
                    <div class="gh-kpi-val">{val}<span class="gh-kpi-unit">{unit}</span></div>
                    <div style="margin:0.3rem 0;">{build_sparkline_svg(t_series, t['chart_temp'], t['chart_temp'])}</div>
                    <div class="gh-kpi-meta">Target band: {t_low:.0f}–{t_high:.0f} °C</div>
                </div>
                """
            ),
            unsafe_allow_html=True,
        )
    with c2:
        val = f"{float(latest['humidity']):.1f}" if (latest is not None) else "N/A"
        unit = "%" if val != "N/A" else ""
        st.markdown(
            html_clean(
                f"""
                <div class="gh-kpi-bento">
                    <div class="gh-kpi-head">
                        <div class="gh-kpi-title-wrap">{svg_icon('droplet', 16, t['chart_humi'])} Humidity</div>
                    </div>
                    <div class="gh-kpi-val">{val}<span class="gh-kpi-unit">{unit}</span></div>
                    <div style="margin:0.3rem 0;">{build_sparkline_svg(h_series, t['chart_humi'], t['chart_humi'])}</div>
                    <div class="gh-kpi-meta">Target band: {h_low:.0f}–{h_high:.0f} %</div>
                </div>
                """
            ),
            unsafe_allow_html=True,
        )
    with c3:
        val = f"{float(latest['vpd']):.3f}" if (latest is not None) else "N/A"
        unit = "kPa" if val != "N/A" else ""
        st.markdown(
            html_clean(
                f"""
                <div class="gh-kpi-bento">
                    <div class="gh-kpi-head">
                        <div class="gh-kpi-title-wrap">{svg_icon('wind', 16, t['chart_vpd'])} VPD Index</div>
                    </div>
                    <div class="gh-kpi-val">{val}<span class="gh-kpi-unit">{unit}</span></div>
                    <div style="margin:0.3rem 0;">{build_sparkline_svg(v_series, t['chart_vpd'], t['chart_vpd'])}</div>
                    <div class="gh-kpi-meta">Envelope: {vpd_low:.2f}–{vpd_high:.2f} kPa</div>
                </div>
                """
            ),
            unsafe_allow_html=True,
        )
    with c4:
        s_val = f"{float(soil_val_num):.1f}" if has_soil else "N/A"
        unit = "%" if has_soil else ""
        card_cls = "gh-kpi-hero-green" if has_soil else "gh-kpi-bento"
        txt_col = "#FFFFFF" if has_soil else t["text_primary"]
        sub_col = "rgba(255,255,255,0.86)" if has_soil else t["text_secondary"]
        st.markdown(
            html_clean(
                f"""
                <div class="{card_cls}">
                    <div class="gh-kpi-head">
                        <div style="display:flex; align-items:center; gap:0.4rem; font-size:0.82rem; font-weight:700; color:{txt_col};">
                            {svg_icon('soil', 16, txt_col)} Soil Moisture
                        </div>
                    </div>
                    <div style="font-family:'Plus Jakarta Sans',sans-serif; font-size:1.75rem; font-weight:800; color:{txt_col}; font-variant-numeric:tabular-nums;">
                        {s_val}<span style="font-size:0.88rem; opacity:0.85; margin-left:3px;">{unit}</span>
                    </div>
                    <div style="font-size:0.78rem; color:{sub_col}; margin-top:0.45rem;">
                        {f"Source: {zone['soil_source']}" if has_soil else "No analog or RS485 soil probe detected."}
                    </div>
                </div>
                """
            ),
            unsafe_allow_html=True,
        )

    st.write("")
    if has_data and not filtered_df.empty:
        g1, g2, g3 = st.columns(3)
        with g1:
            with st.container(border=True):
                ch = render_metric_chart(filtered_df, "temperature", "Temperature (°C)", min_opt=t_low, max_opt=t_high, theme_mode=theme_mode)
                if ch:
                    st.altair_chart(ch, width='stretch')
        with g2:
            with st.container(border=True):
                ch = render_metric_chart(filtered_df, "humidity", "Humidity (%)", min_opt=h_low, max_opt=h_high, theme_mode=theme_mode)
                if ch:
                    st.altair_chart(ch, width='stretch')
        with g3:
            with st.container(border=True):
                ch = render_vpd_chart(filtered_df, vpd_low=vpd_low, vpd_high=vpd_high, height=230, theme_mode=theme_mode)
                if ch:
                    st.altair_chart(ch, width='stretch')
    else:
        st.info("Historical sensor charts will appear once telemetry packets arrive or Demo Mode is enabled.")

    all_nodes_cmp = base_zone.get("all_node_summaries", base_zone["node_summaries"])
    sensor_active_nodes = [
        n for n in all_nodes_cmp
        if n["online"] and (n["temp"] is not None or n["soil"] is not None or n["rs485"] is not None or n.get("lux") is not None or n.get("co2") is not None)
    ]
    if len(sensor_active_nodes) > 1:
        st.write("")
        st.markdown(
            '<div class="gh-eyebrow">Multi-Node Comparison</div>'
            '<h3 style="margin-top:0;">Master &amp; Slave Live Matrix</h3>',
            unsafe_allow_html=True,
        )
        cmp_rows = []
        for n in all_nodes_cmp:
            rs = n.get("rs485")
            rs_lbl = (rs.get("name") or rs.get("type_name") or "RS485") if isinstance(rs, dict) else "-"
            cmp_rows.append({
                "Node": n["device_id"],
                "Zone": nz_map.get(n["node_id"], "ZONE_A"),
                "Status": "Online" if n["online"] else "Offline",
                "Temp (°C)": f"{n['temp']:.1f}" if n.get("temp") is not None else "-",
                "Humidity (%)": f"{n['humi']:.1f}" if n.get("humi") is not None else "-",
                "VPD (kPa)": f"{n['vpd']:.2f}" if n.get("vpd") is not None else "-",
                "Soil (%)": f"{n['soil']:.1f}" if n.get("soil") is not None else "-",
                "Lux": f"{n['lux']:.0f}" if n.get("lux") is not None else "-",
                "CO2 (ppm)": f"{n['co2']:.0f}" if n.get("co2") is not None else "-",
                "RS485": rs_lbl,
            })
        render_themed_table(pd.DataFrame(cmp_rows), theme_mode=theme_mode)

    st.divider()

    st.markdown(
        '<div class="gh-eyebrow">Zone Telemetry · Auto-Detected Hardware</div>'
        '<h3 style="margin-top:0;">ESP-NOW Slave Node Sensors</h3>',
        unsafe_allow_html=True,
    )

    if not slaves:
        st.caption("No ESP-NOW Slaves connected. Pair Slave nodes at `192.168.4.1` via SmartGreenhouse-AP.")
    else:
        for s in slaves:
            caps = int(s.get("caps_mask", 0))
            has_dht = bool(caps & CAPABILITY_FLAGS["dht20"])
            has_analog_soil = bool(caps & CAPABILITY_FLAGS["soil"])
            has_lux = bool(caps & CAPABILITY_FLAGS["light_lux"])
            has_co2 = bool(caps & CAPABILITY_FLAGS["co2"])
            rs_obj = s.get("rs485")
            has_rs485 = bool(caps & CAPABILITY_FLAGS["rs485"]) or isinstance(rs_obj, dict)
            online = bool(s.get("online", 0))
            s_zone = nz_map.get(s.get("mac", ""), "ZONE_A")

            with st.container(border=True):
                h1, h2 = st.columns([3, 1])
                h1.markdown(
                    f'<div style="display:flex; align-items:center; gap:0.5rem;">'
                    f'<span class="gh-dot {"gh-dot-online" if online else "gh-dot-off"}"></span>'
                    f'<strong>{s["device_id"]}</strong> <span class="gh-mono" style="color:{t["text_secondary"]};">{s["mac"]} &middot; {s_zone}</span></div>',
                    unsafe_allow_html=True,
                )
                h2.markdown(pill_html("optimal", "Online") if online else pill_html("offline", "Disconnected"), unsafe_allow_html=True)

                if not (has_dht or has_analog_soil or has_rs485 or has_lux or has_co2):
                    st.caption("No sensors detected on this Slave node.")
                else:
                    if has_dht or has_analog_soil:
                        cols = st.columns(4)
                        t_s = float(s.get("temperature", 0.0))
                        h_s = float(s.get("humidity", 0.0))
                        dht_ok = has_dht and online and t_s >= 5.0 and h_s >= 5.0
                        cols[0].metric("Air Temp (DHT20)", f"{t_s:.1f} °C" if dht_ok else ("Waiting" if (has_dht and online) else "Not Connected"))
                        cols[1].metric("Humidity (DHT20)", f"{h_s:.1f} %" if dht_ok else ("Waiting" if (has_dht and online) else "Not Connected"))
                        cols[2].metric("Zone VPD", f"{calc_vpd_kpa(t_s, h_s):.2f} kPa" if dht_ok else "-")
                        cols[3].metric("Soil Analog (A0)", f"{float(s.get('soil_moisture', 0.0)):.1f} %" if (has_analog_soil and online) else "Not Connected")
                    if has_lux or has_co2:
                        lcol, ccol = st.columns(2)
                        lcol.metric("Light (BH1750)", f"{float(s.get('lux', 0.0)):.0f} lux" if (has_lux and online and float(s.get("lux", -1.0)) >= 0) else ("Waiting" if has_lux else "Not Connected"))
                        ccol.metric("CO2 (SCD4x)", f"{float(s.get('co2', 0.0)):.0f} ppm" if (has_co2 and online and float(s.get("co2", 0.0)) > 0) else ("Waiting" if has_co2 else "Not Connected"))
                    if has_rs485 and online and isinstance(rs_obj, dict):
                        rs_label = rs_obj.get("name") or rs_obj.get("type_name") or "RS485 Modbus"
                        st.caption(f"RS485 Probe: **{rs_label}**")
                        if rs485_is_soil(rs_obj, role_pref=role_pref):
                            r1, r2, r3, r4, r5 = st.columns(5)
                            r1.metric("Soil Temp", f"{float(rs_obj.get('temp', 0.0)):.1f} °C")
                            r2.metric("Soil Moist", f"{float(rs_obj.get('moist', 0.0)):.1f} %")
                            r3.metric("EC", f"{float(rs_obj.get('ec', 0.0)):.0f} uS/cm")
                            r4.metric("pH", f"{float(rs_obj.get('ph', 0.0)):.1f}")
                            r5.metric("NPK (mg/kg)", f"{int(rs_obj.get('n', 0))}-{int(rs_obj.get('p', 0))}-{int(rs_obj.get('k', 0))}")
                        else:
                            r1, r2 = st.columns(2)
                            r1.metric("RS485 Temp", f"{float(rs_obj.get('temp', 0.0)):.1f} °C")
                            r2.metric("RS485 Humi", f"{float(rs_obj.get('moist', 0.0)):.1f} %")
                    elif has_rs485:
                        st.caption("RS485 capability bit set — waiting for Slave packet.")

    st.divider()

    st.markdown(
        '<div class="gh-eyebrow">Hardware Inventory</div>'
        '<h3 style="margin-top:0;">Extended Greenhouse Sensors</h3>',
        unsafe_allow_html=True,
    )
    st.caption(f"Showing auto-detected I2C/RS485 expansion probes for **{cur_zone_name}** ({cur_zone_id}).")

    e1, e2, e3 = st.columns(3)
    with e1:
        if base_zone["all_rs485"]:
            rs_host, rs_probe = base_zone["all_rs485"][0]
            p_name = rs_probe.get("name") or rs_probe.get("type_name") or "RS485 Sensor"
            if rs485_is_soil(rs_probe, role_pref=role_pref):
                p_val = f"{float(rs_probe.get('temp', 0.0)):.1f}°C · {float(rs_probe.get('moist', 0.0)):.1f}%"
                p_desc = (
                    f"{p_name} on {rs_host}. "
                    f"EC {float(rs_probe.get('ec', 0.0)):.0f} uS/cm, pH {float(rs_probe.get('ph', 0.0)):.1f}, "
                    f"NPK {int(rs_probe.get('n', 0))}-{int(rs_probe.get('p', 0))}-{int(rs_probe.get('k', 0))}."
                )
            else:
                p_val = f"{float(rs_probe.get('temp', 0.0)):.1f}°C · {float(rs_probe.get('moist', 0.0)):.1f}%"
                p_desc = f"{p_name} mounted on {rs_host}."
            st.markdown(
                html_clean(
                    f"""
                    <div class="gh-card">
                        <div class="gh-kpi-label">RS485 Probe ({rs_host})</div>
                        <div class="gh-kpi-val" style="font-size:1.35rem; color:{t['accent']};">{p_val}</div>
                        <div style="margin:0.45rem 0;">{pill_html("optimal", "Live Connected")}</div>
                        <div style="font-size:0.78rem; color:{t['text_secondary']};">{p_desc}</div>
                    </div>
                    """
                ),
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                html_clean(
                    f"""
                    <div class="gh-card-muted">
                        <div class="gh-kpi-label">RS485 Modbus Expansion</div>
                        <div class="gh-kpi-val" style="color:{t['text_muted']};">N/A</div>
                        <div style="margin:0.45rem 0;">{pill_html("offline", "No UART / Modbus")}</div>
                        <div style="font-size:0.78rem; color:{t['text_secondary']};">No UART / Modbus probe detected on Master or Slaves in {cur_zone_name}.</div>
                    </div>
                    """
                ),
                unsafe_allow_html=True,
            )

    with e2:
        co2_avg = base_zone.get("co2_avg")
        if co2_avg is not None:
            st.markdown(
                html_clean(
                    f"""
                    <div class="gh-card">
                        <div class="gh-kpi-label">CO2 Concentration (SCD4x)</div>
                        <div class="gh-kpi-val" style="font-size:1.35rem; color:{t['accent']};">{co2_avg:.0f} ppm</div>
                        <div style="margin:0.45rem 0;">{pill_html("optimal", "Live Connected")}</div>
                        <div style="font-size:0.78rem; color:{t['text_secondary']};">I2C SCD40/SCD41 active in {cur_zone_name}.</div>
                    </div>
                    """
                ),
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                html_clean(
                    f"""
                    <div class="gh-card-muted">
                        <div class="gh-kpi-label">CO2 Concentration</div>
                        <div class="gh-kpi-val" style="color:{t['text_muted']};">N/A</div>
                        <div style="margin:0.45rem 0;">{pill_html("offline", "Not Equipped")}</div>
                        <div style="font-size:0.78rem; color:{t['text_secondary']};">No I2C SCD40/SCD41 detected on Master or Slaves.</div>
                    </div>
                    """
                ),
                unsafe_allow_html=True,
            )

    with e3:
        lux_avg = base_zone.get("lux_avg")
        if lux_avg is not None:
            st.markdown(
                html_clean(
                    f"""
                    <div class="gh-card">
                        <div class="gh-kpi-label">Light Intensity (BH1750)</div>
                        <div class="gh-kpi-val" style="font-size:1.35rem; color:{t['accent']};">{lux_avg:.0f} lux</div>
                        <div style="margin:0.45rem 0;">{pill_html("optimal", "Live Connected")}</div>
                        <div style="font-size:0.78rem; color:{t['text_secondary']};">I2C BH1750 ambient lux active in {cur_zone_name}.</div>
                    </div>
                    """
                ),
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                html_clean(
                    f"""
                    <div class="gh-card-muted">
                        <div class="gh-kpi-label">Light Intensity (Lux)</div>
                        <div class="gh-kpi-val" style="color:{t['text_muted']};">N/A</div>
                        <div style="margin:0.45rem 0;">{pill_html("offline", "Not Equipped")}</div>
                        <div style="font-size:0.78rem; color:{t['text_secondary']};">No I2C BH1750 detected on Master or Slave bus.</div>
                    </div>
                    """
                ),
                unsafe_allow_html=True,
            )
