"""
Module 1: Overview — Greenhouse status, environmental summary, key metrics, charts, device status, and alerts.
Asymmetrical Scandinavian editorial layout with clear visual hierarchy.
"""

import streamlit as st
from ..tokens import COLORS, CAPABILITY_FLAGS
from ..assets import BOTANICAL_HERO_ACCENT_SVG
from ..charts import render_climate_chart, render_vpd_chart
from ..components import pill_html, render_connection_strip, enqueue_confirmed_command, html_clean


def _ai_pill(ai_state: int, ai_str: str) -> str:
    if ai_state == 0:
        return pill_html("optimal", f"Edge TinyML: {ai_str}")
    if ai_state == 1:
        return pill_html("warning", f"Edge TinyML: {ai_str}")
    return pill_html("critical", f"Edge TinyML: {ai_str}")


def render_overview(store, df, has_rows: bool, health: dict, sys_status: dict, slaves: list, events: list, config: dict, crop_profile: str, demo_mode: bool):
    render_connection_strip(sys_status, slaves, demo_mode)

    ai_cfg = config.get("ai", {})
    t_high = float(ai_cfg.get("temp_high_threshold", 33.0))
    t_low = float(ai_cfg.get("temp_low_threshold", 18.0))
    h_high = float(ai_cfg.get("humi_high_threshold", 88.0))
    h_low = float(ai_cfg.get("humi_low_threshold", 45.0))
    vpd_high = float(ai_cfg.get("vpd_high_threshold", 1.80))
    vpd_low = float(ai_cfg.get("vpd_low_threshold", 0.45))

    has_display_data = (df is not None and not df.empty) and (health["is_live"] or demo_mode or has_rows)
    latest = df.iloc[-1] if has_display_data else None
    prev = df.iloc[-2] if (has_display_data and len(df) > 1) else latest

    # Soil summary from auto-detected Master (A0) and ESP-NOW Slaves
    m_caps = int(sys_status.get("master_caps", 0))
    m_has_soil = bool(m_caps & CAPABILITY_FLAGS["soil"]) and (bool(sys_status.get("serial_ready")) or demo_mode)
    soil_readings = [float(s.get("soil_moisture", 0.0)) for s in slaves if s.get("online") and (int(s.get("caps_mask", 0)) & CAPABILITY_FLAGS["soil"])]
    if m_has_soil:
        soil_readings.append(float(sys_status.get("master_soil", 0.0)))
    soil_avg = (sum(soil_readings) / len(soil_readings)) if soil_readings else None

    # ---------- Asymmetrical Top Band (62% Microclimate Hero | 38% Alerts & Summary) ----------
    hero_col, side_col = st.columns([1.6, 1.0])

    with hero_col:
        if latest is not None:
            temp_val = float(latest["temperature"])
            humi_val = float(latest["humidity"])
            vpd_val = float(latest["vpd"])
            ai_state = int(latest.get("ai_state", 0))
            ai_str = str(latest.get("ai_state_str", "OPTIMAL"))
            dt_delta = temp_val - float(prev["temperature"])
            dh_delta = humi_val - float(prev["humidity"])

            temp_badge = pill_html("critical" if temp_val > t_high else ("warning" if temp_val < t_low else "optimal"),
                                   "Overheat" if temp_val > t_high else ("Too Cold" if temp_val < t_low else "In Range"))
            vpd_badge = pill_html("warning" if (vpd_val < vpd_low or vpd_val > vpd_high) else "optimal",
                                  "Out of Band" if (vpd_val < vpd_low or vpd_val > vpd_high) else "Balanced")

            st.markdown(
                html_clean(f"""
                <div class="gh-card-accent">
                    <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:1rem;">
                        <div>
                            <div class="gh-eyebrow">Microclimate Summary</div>
                            <div style="margin-bottom:0.7rem;">{_ai_pill(ai_state, ai_str)}</div>
                        </div>
                        <div style="flex-shrink:0;">{BOTANICAL_HERO_ACCENT_SVG}</div>
                    </div>
                    <div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap:1.25rem; margin-top:0.25rem;">
                        <div>
                            <div class="gh-kpi-label">Air Temperature</div>
                            <div class="gh-kpi-hero-val">{temp_val:.1f}<span class="gh-kpi-unit">°C</span></div>
                            <div class="gh-kpi-meta">{temp_badge} &nbsp; {dt_delta:+.2f} °C</div>
                        </div>
                        <div>
                            <div class="gh-kpi-label">Vapor Pressure Deficit</div>
                            <div class="gh-kpi-hero-val">{vpd_val:.2f}<span class="gh-kpi-unit">kPa</span></div>
                            <div class="gh-kpi-meta">{vpd_badge} &nbsp; Target {vpd_low:.2f}–{vpd_high:.2f}</div>
                        </div>
                    </div>
                </div>
                """),
                unsafe_allow_html=True,
            )

            sub_c1, sub_c2, sub_c3 = st.columns(3)
            with sub_c1:
                st.metric("Air Humidity", f"{humi_val:.1f} %", delta=f"{dh_delta:+.1f} %", help=f"Optimal: {h_low:.0f}–{h_high:.0f}%")
            with sub_c2:
                st.metric(
                    "Soil Moisture",
                    f"{soil_avg:.1f} %" if soil_avg is not None else "N/A",
                    help="Average from online ESP-NOW soil probes",
                )
            with sub_c3:
                st.metric("Forecast (+60m)", f"{float(latest.get('predicted_temp_60m', temp_val)):.1f} °C")
        else:
            st.markdown(
                html_clean(f"""
                <div class="gh-card-accent">
                    <div class="gh-eyebrow">Microclimate Summary</div>
                    <h3 style="margin:0.2rem 0 0.5rem 0;">No Active Telemetry Stream</h3>
                    <p style="font-size:0.9rem; color:{COLORS['muted_slate']}; margin:0;">
                        Waiting for Gateway telemetry or hardware connection. Sensor readings are never fabricated when offline.
                    </p>
                </div>
                """),
                unsafe_allow_html=True,
            )

    with side_col:
        unack_events = [e for e in events if e.get("acknowledged") == 0]
        crit_events = [e for e in unack_events if e.get("severity") == "CRITICAL"]
        att_rows_html = ""
        if unack_events[:4]:
            for ev in unack_events[:4]:
                sev = ev.get("severity", "INFO")
                p_kind = "critical" if sev == "CRITICAL" else ("warning" if sev == "WARNING" else "optimal")
                att_rows_html += (
                    f"<div style=\"padding:0.5rem 0; border-top:1px solid {COLORS['border_subtle']};\">"
                    f"<div style=\"display:flex; justify-content:space-between; align-items:center; gap:0.4rem;\">"
                    f"<strong style=\"font-size:0.83rem;\">{ev['event_type']}</strong>"
                    f"{pill_html(p_kind, sev)}</div>"
                    f"<div style=\"font-size:0.8rem; color:{COLORS['muted_slate']}; margin-top:0.2rem;\">{ev['description']}</div>"
                    f"</div>"
                )
        else:
            att_rows_html = f"<p style=\"font-size:0.85rem; color:{COLORS['muted_slate']}; margin:0.4rem 0 0 0;\">No unacknowledged warnings across Zone A nodes.</p>"

        st.markdown(
            html_clean(f"""
            <div class="gh-card">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.65rem;">
                    <div class="gh-eyebrow" style="margin:0;">Active Attention</div>
                    {pill_html("critical" if crit_events else ("warning" if unack_events else "optimal"),
                               f"{len(unack_events)} Open" if unack_events else "All Clear")}
                </div>
                {att_rows_html}
            </div>
            """),
            unsafe_allow_html=True,
        )

        # Quick Device Summary & Navigation Shortcuts
        with st.container(border=True):
            st.markdown('<div class="gh-eyebrow">Connected Hardware</div>', unsafe_allow_html=True)
            m_tags = [name for key, name in [("dht20", "DHT20"), ("soil", "Soil"), ("fan", "Fan"), ("pump", "Pump"), ("lcd", "LCD")] if m_caps & CAPABILITY_FLAGS[key]]
            if m_tags or sys_status.get("serial_ready"):
                m_p = pill_html("optimal", "Online") if (sys_status.get("serial_ready") or demo_mode) else pill_html("offline", "Offline")
                st.markdown(
                    f'<div style="display:flex; justify-content:space-between; align-items:center; padding:0.3rem 0;">'
                    f'<span style="font-size:0.85rem;"><strong>Master-YoloUNO</strong> <span style="color:{COLORS["muted_slate"]};">({", ".join(m_tags) or "Onboard LED"})</span></span>'
                    f'{m_p}</div>',
                    unsafe_allow_html=True,
                )
            if slaves:
                for s in slaves[:3]:
                    caps = int(s.get("caps_mask", 0))
                    tags = [name for key, name in [("dht20", "DHT20"), ("soil", "Soil"), ("fan", "Fan"), ("pump", "Pump"), ("lcd", "LCD")] if caps & CAPABILITY_FLAGS[key]]
                    p = pill_html("optimal", "Online") if s.get("online") else pill_html("offline", "Offline")
                    st.markdown(
                        f'<div style="display:flex; justify-content:space-between; align-items:center; padding:0.3rem 0;">'
                        f'<span style="font-size:0.85rem;"><strong>{s["device_id"]}</strong> <span style="color:{COLORS["muted_slate"]};">({", ".join(tags) or "No peripherals"})</span></span>'
                        f'{p}</div>',
                        unsafe_allow_html=True,
                    )
            else:
                st.caption("No ESP-NOW Slaves paired yet. Pair via Master WebServer (`192.168.4.1`).")

            m_fan_now = bool(latest["fan_state"]) if latest is not None else False
            qc1, qc2 = st.columns(2)
            if qc1.button(
                "Fan OFF" if m_fan_now else "Quick Fan ON",
                key="ov_quick_fan",
                disabled=demo_mode,
                width='stretch',
            ):
                if enqueue_confirmed_command(store, "Master", "setStateFAN", not m_fan_now, sys_status, demo_mode):
                    st.toast("Fan command queued — awaiting Master ACK")
            if qc2.button("All Controls", key="ov_goto_devices", width='stretch'):
                st.session_state["active_module"] = "devices"
                st.rerun()

    # ---------- Environmental Charts ----------
    if has_display_data and df is not None and not df.empty:
        ch1, ch2 = st.columns([1.3, 1.0])
        with ch1:
            with st.container(border=True):
                st.markdown('<div class="gh-eyebrow">Recent Trajectory</div><h4 style="margin:0 0 0.5rem 0;">Temperature & Relative Humidity</h4>', unsafe_allow_html=True)
                chart = render_climate_chart(df, height=270)
                if chart:
                    st.altair_chart(chart, width='stretch')
        with ch2:
            with st.container(border=True):
                st.markdown('<div class="gh-eyebrow">Plant Transpiration Balance</div><h4 style="margin:0 0 0.5rem 0;">VPD with Optimal Envelope</h4>', unsafe_allow_html=True)
                vpd_chart = render_vpd_chart(df, vpd_low=vpd_low, vpd_high=vpd_high, height=270)
                if vpd_chart:
                    st.altair_chart(vpd_chart, width='stretch')
