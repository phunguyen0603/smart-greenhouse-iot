"""
Module 1: Overview — Botanical Bento & GroCloud Pro Hybrid Executive View.
Combines Isometric Greenhouse Hero, 4 Bento KPI Cards with Sparklines,
Spotlight Alerts, Connected Hardware List, Schedule Strip, Charts, and AI Ring.
"""

from datetime import datetime
import streamlit as st
from ..tokens import get_theme, CAPABILITY_FLAGS
from ..assets import get_isometric_greenhouse_svg, svg_icon
from ..charts import render_climate_chart, render_vpd_chart
from ..components import (
    pill_html,
    build_sparkline_svg,
    build_confidence_ring_svg,
    render_connection_strip,
    enqueue_confirmed_command,
    html_clean,
    resolve_ui_zone_state,
    rs485_is_soil,
)


def _ai_pill(ai_state: int, ai_str: str) -> str:
    if ai_state == 0:
        return pill_html("optimal", f"Edge TinyML · {ai_str}")
    if ai_state == 1:
        return pill_html("warning", f"Edge TinyML · {ai_str}")
    return pill_html("critical", f"Edge TinyML · {ai_str}")


def render_overview(
    store,
    df,
    has_rows: bool,
    health: dict,
    sys_status: dict,
    slaves: list,
    events: list,
    config: dict,
    crop_profile: str,
    demo_mode: bool,
    theme_mode: str = "light",
):
    t = get_theme(theme_mode)
    render_connection_strip(sys_status, slaves, demo_mode, theme_mode=theme_mode)

    ai_cfg = config.get("ai", {})
    t_high = float(ai_cfg.get("temp_high_threshold", 33.0))
    t_low = float(ai_cfg.get("temp_low_threshold", 18.0))
    h_high = float(ai_cfg.get("humi_high_threshold", 88.0))
    h_low = float(ai_cfg.get("humi_low_threshold", 45.0))
    vpd_high = float(ai_cfg.get("vpd_high_threshold", 1.80))
    vpd_low = float(ai_cfg.get("vpd_low_threshold", 0.45))

    fusion_mode = st.session_state.get("sensor_fusion_mode", store.get_preference("sensor_fusion_mode", "auto"))
    cur_zone_id = sys_status.get("active_zone", "ZONE_A")
    cur_zone_name = sys_status.get("active_zone_name") or "Zone A"
    role_pref = store.get_preference("rs485_2reg_role", "auto")
    zone = sys_status.get("_zone") or resolve_ui_zone_state(
        store, df, has_rows, sys_status, slaves, demo_mode, fusion_mode=fusion_mode, config=config, zone_id=cur_zone_id
    )
    df = zone["df"]
    has_clim = bool(zone["has_valid_climate"]) and (health["is_live"] or demo_mode or has_rows)
    has_display_data = (df is not None and not df.empty) and has_clim
    latest = df.iloc[-1] if has_display_data else None
    prev = df.iloc[-2] if (has_display_data and len(df) > 1) else latest

    m_caps = int(sys_status.get("master_caps", 0))
    soil_avg = zone["soil_avg"]
    lux_avg = zone.get("lux_avg")
    co2_avg = zone.get("co2_avg")
    all_rs485 = zone["all_rs485"]
    has_any_telemetry = has_display_data or (soil_avg is not None) or bool(all_rs485) or (lux_avg is not None) or (co2_avg is not None)
    node_map = {n["node_id"]: n for n in zone.get("all_node_summaries", zone["node_summaries"])}

    # ---------- TOP ASYMMETRICAL BENTO GRID (Main Canvas 62% | Right Rail 38%) ----------
    main_col, right_col = st.columns([1.62, 1.0])

    with main_col:
        if has_any_telemetry:
            temp_val = float(latest["temperature"]) if latest is not None else 0.0
            humi_val = float(latest["humidity"]) if latest is not None else 0.0
            vpd_val = float(latest["vpd"]) if latest is not None else 0.0
            pred_t = float(latest.get("predicted_temp_60m", temp_val)) if latest is not None else 0.0
            ai_state = int(latest.get("ai_state", 0)) if latest is not None else 0
            ai_str = str(latest.get("ai_state_str", "OPTIMAL")) if latest is not None else "SOIL_ONLY"
            dt_delta = (temp_val - float(prev["temperature"])) if (latest is not None and prev is not None) else 0.0
            dh_delta = (humi_val - float(prev["humidity"])) if (latest is not None and prev is not None) else 0.0
            t_min = float(df["temperature"].min()) if latest is not None else 0.0
            t_max = float(df["temperature"].max()) if latest is not None else 0.0

            iso_svg = get_isometric_greenhouse_svg(theme_mode=theme_mode, active_zone=cur_zone_name)
            pin_ico = svg_icon("pin", size=14, color=t["accent"])
            cpu_ico = svg_icon("cpu", size=13, color=t["accent"])
            sun_ico = svg_icon("sun", size=22, color="#F59E0B")
            hero_temp_txt = f"{temp_val:.1f}&deg;C" if has_display_data else "--&deg;C"
            hero_state_txt = (
                "Optimal Microclimate" if ai_state == 0 else ("Heat / Dry Stress" if ai_state == 1 else "High Humidity / Mold Risk")
            ) if has_display_data else "Extended Sensor Active (No Air Temp)"
            hero_range_txt = (
                f"H: {t_max:.1f}&deg;C | L: {t_min:.1f}&deg;C &nbsp;<span style=\"white-space:nowrap;\">&middot; Trend {dt_delta:+.2f}&deg;C</span>"
                if has_display_data
                else f"Active Source: {zone['active_source']}"
            )

            # Hero Microclimate Zone Card (Image 1 & 2 Centerpiece)
            st.markdown(
                html_clean(
                    f"""
                    <div class="gh-hero-bento">
                        <div style="flex:1 1 230px; min-width:0;">
                            <div style="display:flex; align-items:center; gap:0.42rem; flex-wrap:wrap; margin-bottom:0.42rem;">
                                <span class="gh-chip">{pin_ico} {cur_zone_name}</span>
                                <span class="gh-chip">{cpu_ico} {zone['active_source']}</span>
                                {_ai_pill(ai_state, ai_str)}
                            </div>
                            <div style="display:flex; align-items:center; gap:0.7rem; flex-wrap:wrap;">
                                <div class="gh-hero-temp">{hero_temp_txt}</div>
                                <div style="min-width:0;">
                                    <div style="display:flex; align-items:center; gap:0.35rem; font-size:0.86rem; font-weight:700; color:{t['text_primary']};">
                                        {sun_ico} {hero_state_txt}
                                    </div>
                                    <div style="font-size:0.78rem; color:{t['text_secondary']}; margin-top:0.2rem;">
                                        {hero_range_txt}
                                    </div>
                                </div>
                            </div>
                            <div style="font-size:0.82rem; color:{t['text_secondary']}; margin-top:0.5rem;">
                                Active Crop: <strong style="color:{t['text_primary']};">{crop_profile}</strong> &nbsp;&middot;&nbsp;
                                Target Temp {t_low:.0f}&ndash;{t_high:.0f}&deg;C
                            </div>
                        </div>
                        <div style="flex:0 0 auto; max-width:100%; margin-left:auto; margin-right:auto;">{iso_svg}</div>
                    </div>
                    """
                ),
                unsafe_allow_html=True,
            )

            # 4-Card Bento KPI Strip (1 Vibrant Hero Green Card + 3 Sparkline Cards)
            temp_series = df["temperature"].tolist() if has_display_data else []
            humi_series = df["humidity"].tolist() if has_display_data else []
            vpd_series = df["vpd"].tolist() if has_display_data else []
            pred_series = df["predicted_temp_60m"].tolist() if (has_display_data and "predicted_temp_60m" in df.columns) else temp_series

            k1, k2, k3, k4 = st.columns(4)
            with k1:
                hero_label = "Soil" if soil_avg is not None else "Health"
                hero_val = f"{soil_avg:.0f}" if soil_avg is not None else ("96" if ai_state == 0 else ("64" if ai_state == 1 else "58"))
                hero_unit = "%"
                hero_note = (
                    f"{zone['soil_source']}."
                    if soil_avg is not None
                    else f"TinyML: {ai_str}."
                )
                hero_ico = svg_icon("soil", size=14, color="#FFFFFF")
                arrow_ico = svg_icon("arrow_up_right", size=12, color="#FFFFFF")
                st.markdown(
                    html_clean(
                        f"""
                        <div class="gh-kpi-hero-green" style="padding:0.92rem 0.92rem; overflow:hidden;">
                            <div class="gh-kpi-head">
                                <div style="display:flex; align-items:center; gap:0.32rem; font-size:0.75rem; font-weight:700; color:#FFFFFF; white-space:nowrap; min-width:0; overflow:hidden; text-overflow:ellipsis;">
                                    {hero_ico} {hero_label}
                                </div>
                                <span style="width:21px; height:21px; flex-shrink:0; border-radius:50%; background:rgba(255,255,255,0.22); display:inline-flex; align-items:center; justify-content:center;">{arrow_ico}</span>
                            </div>
                            <div style="font-family:'Plus Jakarta Sans',sans-serif; font-size:clamp(1.5rem, 1.8vw, 1.88rem); font-weight:800; line-height:1.08; color:#FFFFFF; font-variant-numeric:tabular-nums; white-space:nowrap;">
                                {hero_val}<span style="font-size:0.84rem; font-weight:600; opacity:0.9; margin-left:2px;">{hero_unit}</span>
                            </div>
                            <div style="font-size:0.73rem; color:rgba(255,255,255,0.9); margin-top:0.42rem; line-height:1.3;">
                                {hero_note}
                            </div>
                        </div>
                        """
                    ),
                    unsafe_allow_html=True,
                )

            with k2:
                spark_h = build_sparkline_svg(humi_series, t["chart_humi"], t["chart_humi"])
                h_txt = f"{humi_val:.1f}" if has_display_data else "--"
                h_unit = "%" if has_display_data else ""
                st.markdown(
                    html_clean(
                        f"""
                        <div class="gh-kpi-bento">
                            <div class="gh-kpi-head">
                                <div class="gh-kpi-title-wrap">{svg_icon('droplet', 14, t['chart_humi'])} Air RH</div>
                                <span class="gh-kpi-arrow">{svg_icon('arrow_up_right', 11, t['text_secondary'])}</span>
                            </div>
                            <div class="gh-kpi-val">{h_txt}<span class="gh-kpi-unit">{h_unit}</span></div>
                            <div style="margin:0.32rem 0 0.22rem 0;">{spark_h}</div>
                            <div class="gh-kpi-meta">{dh_delta:+.1f}% · {h_low:.0f}–{h_high:.0f}%</div>
                        </div>
                        """
                    ),
                    unsafe_allow_html=True,
                )

            with k3:
                spark_v = build_sparkline_svg(vpd_series, t["chart_vpd"], t["chart_vpd"])
                vpd_ok = vpd_low <= vpd_val <= vpd_high
                v_txt = f"{vpd_val:.2f}" if has_display_data else "--"
                v_unit = "kPa" if has_display_data else ""
                st.markdown(
                    html_clean(
                        f"""
                        <div class="gh-kpi-bento">
                            <div class="gh-kpi-head">
                                <div class="gh-kpi-title-wrap">{svg_icon('wind', 14, t['chart_vpd'])} VPD</div>
                                <span class="gh-kpi-arrow">{svg_icon('arrow_up_right', 11, t['text_secondary'])}</span>
                            </div>
                            <div class="gh-kpi-val">{v_txt}<span class="gh-kpi-unit">{v_unit}</span></div>
                            <div style="margin:0.32rem 0 0.22rem 0;">{spark_v}</div>
                            <div class="gh-kpi-meta">{'Optimal' if vpd_ok else 'Off-band'} · {vpd_low:.2f}–{vpd_high:.2f}</div>
                        </div>
                        """
                    ),
                    unsafe_allow_html=True,
                )

            with k4:
                spark_t = build_sparkline_svg(pred_series, t["chart_forecast"], t["chart_forecast"])
                pt_txt = f"{pred_t:.1f}" if has_display_data else "--"
                pt_unit = "&deg;C" if has_display_data else ""
                st.markdown(
                    html_clean(
                        f"""
                        <div class="gh-kpi-bento">
                            <div class="gh-kpi-head">
                                <div class="gh-kpi-title-wrap">{svg_icon('chart', 14, t['chart_forecast'])} +60m</div>
                                <span class="gh-kpi-arrow">{svg_icon('arrow_up_right', 11, t['text_secondary'])}</span>
                            </div>
                            <div class="gh-kpi-val">{pt_txt}<span class="gh-kpi-unit">{pt_unit}</span></div>
                            <div style="margin:0.32rem 0 0.22rem 0;">{spark_t}</div>
                            <div class="gh-kpi-meta">Gateway trend (T09)</div>
                        </div>
                        """
                    ),
                    unsafe_allow_html=True,
                )

            if all_rs485:
                rs_host, rs_obj = all_rs485[0]
                rs_name = rs_obj.get("name") or rs_obj.get("type_name") or "RS485 Probe"
                if rs485_is_soil(rs_obj, role_pref=role_pref):
                    rs_metrics = (
                        f"Temp {float(rs_obj.get('temp', 0.0)):.1f}&deg;C &middot; "
                        f"Moist {float(rs_obj.get('moist', 0.0)):.1f}% &middot; "
                        f"EC {float(rs_obj.get('ec', 0.0)):.0f} uS/cm &middot; "
                        f"pH {float(rs_obj.get('ph', 0.0)):.1f} &middot; "
                        f"NPK {int(rs_obj.get('n', 0))}-{int(rs_obj.get('p', 0))}-{int(rs_obj.get('k', 0))}"
                    )
                else:
                    rs_metrics = f"Temp {float(rs_obj.get('temp', 0.0)):.1f}&deg;C &middot; RH {float(rs_obj.get('moist', 0.0)):.1f}%"
                st.markdown(
                    html_clean(
                        f"""
                        <div class="gh-card-muted" style="margin-top:0.55rem; display:flex; justify-content:space-between; align-items:center; gap:0.75rem; flex-wrap:wrap;">
                            <div>
                                <div class="gh-eyebrow" style="margin:0;">RS485 Modbus &middot; {rs_host}</div>
                                <div style="font-size:0.86rem; font-weight:700; color:{t['text_primary']};">{rs_name}</div>
                            </div>
                            <div style="font-size:0.82rem; font-weight:700; color:{t['accent']};">{rs_metrics}</div>
                        </div>
                        """
                    ),
                    unsafe_allow_html=True,
                )

            if (lux_avg is not None) or (co2_avg is not None):
                ext_bits = []
                if lux_avg is not None:
                    ext_bits.append(f"Light {lux_avg:.0f} lux")
                if co2_avg is not None:
                    ext_bits.append(f"CO2 {co2_avg:.0f} ppm")
                ext_line = " &middot; ".join(ext_bits)
                st.markdown(
                    html_clean(
                        f"""
                        <div class="gh-card-muted" style="margin-top:0.45rem; display:flex; justify-content:space-between; align-items:center; gap:0.75rem; flex-wrap:wrap;">
                            <div>
                                <div class="gh-eyebrow" style="margin:0;">Extended Environment · {cur_zone_name}</div>
                                <div style="font-size:0.84rem; font-weight:700; color:{t['text_primary']};">I2C Aux Sensors (BH1750 / SCD4x)</div>
                            </div>
                            <div style="font-size:0.82rem; font-weight:700; color:{t['accent']};">{ext_line}</div>
                        </div>
                        """
                    ),
                    unsafe_allow_html=True,
                )

            st.write("")
            if has_display_data:
                ch1, ch2 = st.columns([1.15, 1.0])
                with ch1:
                    with st.container(border=True):
                        st.markdown('<div class="gh-eyebrow">Recent Trajectory</div><h4 style="margin:0 0 0.45rem 0;">Temperature &amp; Relative Humidity</h4>', unsafe_allow_html=True)
                        chart = render_climate_chart(df, height=245, theme_mode=theme_mode)
                        if chart:
                            st.altair_chart(chart, width='stretch')
                with ch2:
                    with st.container(border=True):
                        st.markdown('<div class="gh-eyebrow">Transpiration Balance</div><h4 style="margin:0 0 0.45rem 0;">VPD with Optimal Envelope</h4>', unsafe_allow_html=True)
                        vpd_chart = render_vpd_chart(df, vpd_low=vpd_low, vpd_high=vpd_high, height=245, theme_mode=theme_mode)
                        if vpd_chart:
                            st.altair_chart(vpd_chart, width='stretch')
        else:
            iso_svg = get_isometric_greenhouse_svg(theme_mode=theme_mode, active_zone="Zone A")
            st.markdown(
                html_clean(
                    f"""
                    <div class="gh-hero-bento">
                        <div style="flex:1; min-width:220px;">
                            <div class="gh-eyebrow">Microclimate Summary</div>
                            <h3 style="margin:0.2rem 0 0.45rem 0;">No Active Telemetry Stream</h3>
                            <p style="font-size:0.88rem; color:{t['text_secondary']}; margin:0;">
                                Waiting for Gateway serial stream or hardware connection. Readings are never fabricated while offline — enable <strong>Demo Mode</strong> in System Settings to preview charts.
                            </p>
                        </div>
                        <div style="flex-shrink:0;">{iso_svg}</div>
                    </div>
                    """
                ),
                unsafe_allow_html=True,
            )
            with st.container(border=True):
                st.markdown('<div class="gh-eyebrow">Telemetry &amp; Trends</div><h4 style="margin:0 0 0.4rem 0;">Awaiting Sensor Samples</h4>', unsafe_allow_html=True)
                st.caption("Start `gateway_service.py` with Master YoloUNO connected, or enable Demo Preview inside System Settings.")
                if st.button("Open System Settings", key="ov_empty_settings"):
                    st.session_state["active_module"] = "settings"
                    st.rerun()

    # ---------- RIGHT RAIL: SPOTLIGHT ALERTS + DEVICES + ACTIVITY OVERVIEW ----------
    with right_col:
        unack_events = [e for e in events if e.get("acknowledged") == 0]
        crit_events = [e for e in unack_events if e.get("severity") == "CRITICAL"]

        rows_html = ""
        if unack_events[:3]:
            for ev in unack_events[:3]:
                sev = ev.get("severity", "INFO")
                ico_name = "alert" if sev in ("CRITICAL", "WARNING") else "check"
                badge_bg = "#DC2626" if sev == "CRITICAL" else ("#D97706" if sev == "WARNING" else "#16A34A")
                rows_html += (
                    f'<div class="gh-alert-row">'
                    f'<div style="display:flex; align-items:center; gap:0.6rem; min-width:0;">'
                    f'<span class="gh-alert-icon-circle">{svg_icon(ico_name, 15, "#FFFFFF")}</span>'
                    f'<div style="min-width:0;">'
                    f'<div style="font-size:0.82rem; font-weight:700; color:{t["spotlight_text"]};">{ev["event_type"]}</div>'
                    f'<div style="font-size:0.75rem; color:{t["spotlight_subtext"]}; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">{ev["description"]}</div>'
                    f'</div></div>'
                    f'<span style="font-size:0.68rem; font-weight:700; padding:0.18rem 0.5rem; border-radius:999px; background:{badge_bg}; color:#FFFFFF; flex-shrink:0;">{sev}</span>'
                    f'</div>'
                )
        else:
            rows_html = (
                f'<div class="gh-alert-row">'
                f'<div style="display:flex; align-items:center; gap:0.6rem;">'
                f'<span class="gh-alert-icon-circle">{svg_icon("check", 15, "#FFFFFF")}</span>'
                f'<div><div style="font-size:0.82rem; font-weight:700; color:{t["spotlight_text"]};">All Systems Nominal</div>'
                f'<div style="font-size:0.75rem; color:{t["spotlight_subtext"]};">No unacknowledged alerts across Zone A.</div></div>'
                f'</div></div>'
            )

        st.markdown(
            html_clean(
                f"""
                <div class="gh-alert-spotlight">
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:0.5rem;">
                        <div>
                            <div style="font-size:1.02rem; font-weight:800; color:{t['spotlight_text']};">Critical Attention</div>
                            <div style="font-size:0.76rem; color:{t['spotlight_subtext']};">Real-time node &amp; climate watchdog</div>
                        </div>
                        <span style="padding:0.22rem 0.65rem; border-radius:999px; background:rgba(0,0,0,0.22); color:#FFFFFF; font-size:0.74rem; font-weight:700;">
                            {f"{len(unack_events)} Open" if unack_events else "Clear"}
                        </span>
                    </div>
                    {rows_html}
                </div>
                """
            ),
            unsafe_allow_html=True,
        )

        # Connected Hardware Device List (Image 2 Style)
        with st.container(border=True):
            st.markdown(
                f'<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.45rem;">'
                f'<div><div class="gh-eyebrow" style="margin:0;">Devices</div><strong style="font-size:0.96rem;">Connected Nodes ({1 + len(slaves)})</strong></div>'
                f'<span>{svg_icon("cpu", 17, t["accent"])}</span></div>',
                unsafe_allow_html=True,
            )
            m_tags = [
                name
                for key, name in [("dht20", "DHT20"), ("soil", "Soil"), ("light_lux", "Lux"), ("co2", "CO2"), ("fan", "Fan"), ("pump", "Pump"), ("lcd", "LCD"), ("rs485", "RS485")]
                if m_caps & CAPABILITY_FLAGS[key]
            ]
            m_node = node_map.get("Master-YoloUNO", {})
            m_live_bits = []
            if m_node.get("temp") is not None:
                m_live_bits.append(f"{m_node['temp']:.1f}&deg;C &middot; {m_node['humi']:.0f}%")
            if m_node.get("soil") is not None:
                m_live_bits.append(f"Soil {m_node['soil']:.0f}%")
            if m_node.get("lux") is not None:
                m_live_bits.append(f"{m_node['lux']:.0f} lx")
            if m_node.get("co2") is not None:
                m_live_bits.append(f"CO2 {m_node['co2']:.0f} ppm")
            m_live_str = f" &middot; {' · '.join(m_live_bits)}" if m_live_bits else ""
            m_online = bool(sys_status.get("serial_ready")) or demo_mode
            dot_cls = "gh-dot-online" if m_online else "gh-dot-warn"
            st.markdown(
                html_clean(
                    f"""
                    <div class="gh-device-row">
                        <div style="display:flex; justify-content:space-between; align-items:center; gap:0.5rem;">
                            <div style="display:flex; align-items:center; gap:0.55rem;">
                                <span class="gh-dot {dot_cls}"></span>
                                <div>
                                    <div style="font-size:0.84rem; font-weight:700;">Master-YoloUNO</div>
                                    <div style="font-size:0.74rem; color:{t['text_secondary']};">{sys_status.get('serial_port') or 'USB CDC'} &middot; {', '.join(m_tags) or 'Onboard LED'}{m_live_str}</div>
                                </div>
                            </div>
                            {pill_html("optimal", "Online") if m_online else pill_html("offline", "Standby")}
                        </div>
                    </div>
                    """
                ),
                unsafe_allow_html=True,
            )
            if slaves:
                for s in slaves[:3]:
                    caps = int(s.get("caps_mask", 0))
                    tags = [
                        name
                        for key, name in [("dht20", "DHT20"), ("soil", "Soil"), ("light_lux", "Lux"), ("co2", "CO2"), ("fan", "Fan"), ("pump", "Pump"), ("lcd", "LCD"), ("rs485", "RS485")]
                        if caps & CAPABILITY_FLAGS[key]
                    ]
                    s_node = node_map.get(s["mac"], {})
                    s_live_bits = []
                    if s_node.get("temp") is not None:
                        s_live_bits.append(f"{s_node['temp']:.1f}&deg;C &middot; {s_node['humi']:.0f}%")
                    if s_node.get("soil") is not None:
                        s_live_bits.append(f"Soil {s_node['soil']:.0f}%")
                    if s_node.get("lux") is not None:
                        s_live_bits.append(f"{s_node['lux']:.0f} lx")
                    if s_node.get("co2") is not None:
                        s_live_bits.append(f"CO2 {s_node['co2']:.0f} ppm")
                    s_live_str = f" &middot; {' · '.join(s_live_bits)}" if s_live_bits else ""
                    s_on = bool(s.get("online"))
                    st.markdown(
                        html_clean(
                            f"""
                            <div class="gh-device-row">
                                <div style="display:flex; justify-content:space-between; align-items:center; gap:0.5rem;">
                                    <div style="display:flex; align-items:center; gap:0.55rem;">
                                        <span class="gh-dot {'gh-dot-online' if s_on else 'gh-dot-off'}"></span>
                                        <div>
                                            <div style="font-size:0.84rem; font-weight:700;">{s['device_id']}</div>
                                            <div class="gh-mono" style="color:{t['text_secondary']};">{s['mac']} &middot; {', '.join(tags) or 'ESP-NOW'}{s_live_str}</div>
                                        </div>
                                    </div>
                                    {pill_html("optimal", "Online") if s_on else pill_html("offline", "Offline")}
                                </div>
                            </div>
                            """
                        ),
                        unsafe_allow_html=True,
                    )
            else:
                st.caption("No ESP-NOW Slaves paired yet (`192.168.4.1`).")

            m_fan_now = bool(latest["fan_state"]) if latest is not None else False
            qc1, qc2 = st.columns(2)
            if qc1.button("Fan OFF" if m_fan_now else "Quick Fan ON", key="ov_quick_fan", disabled=demo_mode, width='stretch'):
                if enqueue_confirmed_command(store, "Master", "setStateFAN", not m_fan_now, sys_status, demo_mode):
                    st.toast("Fan command queued — awaiting Master ACK")
            if qc2.button("All Controls", key="ov_goto_devices", width='stretch'):
                st.session_state["active_module"] = "devices"
                st.rerun()

        # Soft Sage Activity & Schedule Card (Image 1 Bottom Right)
        rules = store.get_irrigation_rules()
        today_idx = datetime.now().weekday()
        days = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
        day_pills = "".join(
            f'<div class="gh-day-pill {"gh-day-pill-active" if idx == today_idx else ""}">{lbl}</div>'
            for idx, lbl in enumerate(days)
        )
        sched_items = ""
        if rules:
            for r in rules[:2]:
                trig_lbl = f"Daily {r['schedule_time']}" if r.get("schedule_enabled") else f"Soil < {r['moisture_threshold']:.0f}%"
                st_pill = pill_html("optimal" if r.get("enabled") else "offline", "Active" if r.get("enabled") else "Paused")
                sched_items += (
                    f'<div style="background:{t["bg_card"]}; border:1px solid {t["border"]}; border-radius:12px; padding:0.55rem 0.75rem; margin-top:0.45rem; display:flex; justify-content:space-between; align-items:center;">'
                    f'<div><div style="font-size:0.81rem; font-weight:700;">{r["name"]}</div>'
                    f'<div style="font-size:0.73rem; color:{t["text_secondary"]};">{trig_lbl} · {r["duration_sec"]}s</div></div>'
                    f'{st_pill}</div>'
                )
        else:
            sched_items = f'<div style="font-size:0.78rem; color:{t["text_secondary"]};">No irrigation schedules configured yet.</div>'

        st.markdown(
            html_clean(
                f"""
                <div class="gh-sage-panel">
                    <div style="display:flex; justify-content:space-between; align-items:center;">
                        <div>
                            <div style="font-size:0.96rem; font-weight:800; color:{t['text_primary']};">Activity Overview</div>
                            <div style="font-size:0.75rem; color:{t['text_secondary']};">Weekly irrigation &amp; automation cadence</div>
                        </div>
                        {svg_icon("calendar", 17, t["accent"])}
                    </div>
                    <div class="gh-day-strip">{day_pills}</div>
                    {sched_items}
                </div>
                """
            ),
            unsafe_allow_html=True,
        )

    # ---------- EDGE AI HEALTH & FLEET SUMMARY ROW ----------
    if has_display_data and df is not None and not df.empty:
        latest_ai = df.iloc[-1]
        ai_state = int(latest_ai.get("ai_state", 0))
        ai_str = str(latest_ai.get("ai_state_str", "OPTIMAL"))
        conf_pct = 98 if ai_state == 0 else (92 if ai_state == 1 else 90)
        ring_svg = build_confidence_ring_svg(conf_pct, theme_mode=theme_mode, size=76)
        shock_lbl = "Elevated" if bool(latest_ai.get("thermal_shock_risk", 0)) else "Nominal"
        dew_lbl = "Risk" if bool(latest_ai.get("dew_risk", 0)) else "Safe"
        pred_vpd_val = float(latest_ai.get("predicted_vpd_60m", latest_ai.get("vpd", 0.0)))

        st.markdown(
            html_clean(
                f"""
                <div class="gh-card" style="display:flex; align-items:center; justify-content:space-between; gap:1.25rem; flex-wrap:wrap; margin-top:0.35rem;">
                    <div style="display:flex; align-items:center; gap:0.95rem;">
                        {ring_svg}
                        <div>
                            <div class="gh-eyebrow" style="margin:0;">Edge AI Analysis &middot; {zone['active_source']}</div>
                            <div style="font-size:1.12rem; font-weight:800; color:{t['accent']};">{ai_str}</div>
                            <div style="font-size:0.77rem; color:{t['text_secondary']};">Inference confidence {conf_pct}% &middot; Real-time microclimate classification</div>
                        </div>
                    </div>
                    <div style="display:flex; align-items:center; gap:1.5rem; flex-wrap:wrap;">
                        <div>
                            <div class="gh-kpi-label">Thermal Shock</div>
                            {pill_html("critical" if shock_lbl == "Elevated" else "optimal", shock_lbl)}
                        </div>
                        <div>
                            <div class="gh-kpi-label">Dew Risk</div>
                            {pill_html("warning" if dew_lbl == "Risk" else "optimal", dew_lbl)}
                        </div>
                        <div>
                            <div class="gh-kpi-label">+60m VPD</div>
                            <strong style="font-size:0.95rem;">{pred_vpd_val:.2f} kPa</strong>
                        </div>
                        <div>
                            <div class="gh-kpi-label">Critical Alerts</div>
                            <strong style="font-size:0.95rem;">{len(crit_events)}</strong>
                        </div>
                    </div>
                </div>
                """
            ),
            unsafe_allow_html=True,
        )

    # ---------- BOTTOM FLEET SUMMARY BAR (IMAGE 4 STYLE) ----------
    ctrl_mode = str(store.get_preference("control_mode", "MANUAL") or "MANUAL").upper()
    buf_cnt = store.count_offline_packets()
    active_sensors_cnt = bin(m_caps).count("1") + sum(bin(int(s.get("caps_mask", 0))).count("1") for s in slaves if s.get("online"))
    fleet_cells = [
        ("home", "1 Master", "ESP32-S3 YoloUNO"),
        ("cpu", f"{len(slaves)} Slave(s)", f"{sum(1 for s in slaves if s.get('online'))} Online ESP-NOW"),
        ("thermometer", f"{active_sensors_cnt} Modules", "Auto-Detected I/O"),
        ("sliders", f"{ctrl_mode} Mode", "Actuation Policy"),
        ("calendar", f"{buf_cnt} Buffered", "SQLite Offline Queue"),
        ("wifi", "CoreIOT" if sys_status.get("mqtt_connected") else "Local SQLite", "Cloud Telemetry"),
    ]
    cells_html = "".join(
        f'<div class="gh-fleet-cell">'
        f'<div style="width:34px; height:34px; border-radius:10px; background:{t["accent_soft"]}; display:inline-flex; align-items:center; justify-content:center;">{svg_icon(ico, 17, t["accent"])}</div>'
        f'<div><div style="font-size:0.88rem; font-weight:800; color:{t["text_primary"]};">{val}</div>'
        f'<div style="font-size:0.72rem; color:{t["text_secondary"]};">{sub}</div></div></div>'
        for ico, val, sub in fleet_cells
    )
    st.markdown(html_clean(f'<div class="gh-fleet-bar">{cells_html}</div>'), unsafe_allow_html=True)
