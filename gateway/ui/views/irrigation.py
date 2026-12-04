"""
Module 4: Irrigation Management — Weekly Schedule Strip, Rule Designer & Watering History.
"""

from datetime import datetime
import pandas as pd
import streamlit as st
from ..tokens import get_theme, CAPABILITY_FLAGS
from ..assets import svg_icon
from ..components import pill_html, render_themed_table, html_clean, rs485_is_soil, resolve_ui_zone_state


def render_irrigation(store, slaves: list, sys_status: dict, demo_mode: bool, theme_mode: str = "light"):
    t = get_theme(theme_mode)
    role_pref = store.get_preference("rs485_2reg_role", "auto")
    cur_zone_id = sys_status.get("active_zone", "ZONE_A")
    zone = sys_status.get("_zone") or resolve_ui_zone_state(
        store, None, False, sys_status, slaves, demo_mode, fusion_mode="auto", zone_id=cur_zone_id
    )
    soil_pump_slaves = [
        s for s in slaves
        if (int(s.get("caps_mask", 0)) & CAPABILITY_FLAGS["pump"])
        or (int(s.get("caps_mask", 0)) & CAPABILITY_FLAGS["soil"])
        or rs485_is_soil(s.get("rs485"), role_pref=role_pref)
    ]
    logs = store.get_irrigation_logs(limit=100)
    rules = store.get_irrigation_rules()

    total_cycles = len(logs)
    total_sec = sum(int(l.get("duration_sec", 0)) for l in logs)
    est_liters = sum(float(l.get("water_estimate_ml", 0.0)) for l in logs) / 1000.0
    enabled_cnt = sum(1 for r in rules if r.get("enabled"))

    m_caps = int(sys_status.get("master_caps", 0))
    m_has_soil = (
        bool(m_caps & CAPABILITY_FLAGS["soil"])
        or rs485_is_soil(sys_status.get("master_rs485"), role_pref=role_pref)
    ) and (bool(sys_status.get("serial_ready")) or demo_mode)
    m_has_pump = bool(m_caps & CAPABILITY_FLAGS["pump"])

    soil_val = zone.get("soil_avg")
    cur_soil = f"{float(soil_val):.1f}" if soil_val is not None else "N/A"
    soil_src_lbl = zone.get("soil_source") or "Master A0, Slave A0, or RS485 Soil"

    m1, m2, m3, m4 = st.columns(4)
    with m1:
        st.markdown(
            html_clean(
                f"""
                <div class="gh-kpi-hero-green">
                    <div class="gh-kpi-head">
                        <div style="display:flex; align-items:center; gap:0.4rem; font-size:0.82rem; font-weight:700; color:#FFFFFF;">
                            {svg_icon('soil', 16, '#FFFFFF')} Active Soil Probe
                        </div>
                    </div>
                    <div style="font-family:'Plus Jakarta Sans',sans-serif; font-size:1.95rem; font-weight:800; color:#FFFFFF; font-variant-numeric:tabular-nums;">
                        {cur_soil}<span style="font-size:0.9rem; margin-left:3px;">{'%' if cur_soil != 'N/A' else ''}</span>
                    </div>
                    <div style="font-size:0.76rem; color:rgba(255,255,255,0.88); margin-top:0.35rem;">{soil_src_lbl}</div>
                </div>
                """
            ),
            unsafe_allow_html=True,
        )
    with m2:
        st.metric("Active Rules", f"{enabled_cnt} / {len(rules)}")
    with m3:
        st.metric("Logged Cycles", total_cycles)
    with m4:
        st.metric("Est. Water Used", f"{est_liters:.2f} L", help="Estimated from pump runtime (~18 mL/s)")

    if not sys_status.get("gateway_online") and not demo_mode:
        st.warning("Automatic irrigation rules require `gateway_service.py` to be running.")

    st.write("")
    left, right = st.columns([1.05, 1.25])

    with left:
        with st.container(border=True):
            st.markdown('<div class="gh-eyebrow">Rule Designer</div><h4 style="margin-top:0;">Create Watering Rule &amp; Schedule</h4>', unsafe_allow_html=True)
            mac_options = []
            if m_has_pump or m_has_soil or not slaves:
                mac_options.append("MASTER")
            for s in soil_pump_slaves:
                if s["mac"] not in mac_options:
                    mac_options.append(s["mac"])
            for s in slaves:
                if s["mac"] not in mac_options:
                    mac_options.append(s["mac"])

            with st.form("irr_rule_form"):
                rule_name = st.text_input("Rule Name", placeholder="Zone A Dry Root Protection")
                target_mac = st.selectbox("Target Node (MASTER or Slave MAC)", mac_options)
                moisture_th = st.slider("Trigger Below Soil Moisture (%)", 10, 80, 38, step=2)
                dur_sec = st.number_input("Pump Duration (seconds)", min_value=2, max_value=120, value=8, step=2)
                cooldown_min = st.number_input("Cooldown Between Cycles (minutes)", min_value=1, max_value=240, value=15, step=5)
                auto_mode = st.toggle("Enable Soil-Threshold Trigger", value=True)
                sched_enabled = st.toggle("Enable Daily Scheduled Watering", value=False)
                sched_time = st.text_input("Daily Schedule (HH:MM 24h)", value="07:00")

                submitted = st.form_submit_button("Save Irrigation Rule", type="primary", width='stretch')
                if submitted:
                    if target_mac == "No Paired Slave":
                        st.error("Cannot save rule without a paired Slave MAC address.")
                    elif not rule_name.strip():
                        st.error("Please provide a rule name.")
                    else:
                        store.upsert_irrigation_rule(
                            name=rule_name,
                            target_mac=target_mac,
                            moisture_threshold=moisture_th,
                            duration_sec=dur_sec,
                            cooldown_min=cooldown_min,
                            schedule_time=sched_time,
                            schedule_enabled=sched_enabled,
                            auto_mode=auto_mode,
                            enabled=True,
                        )
                        st.success(f"Saved irrigation rule '{rule_name}'.")
                        st.rerun()

    with right:
        today_idx = datetime.now().weekday()
        days = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
        day_pills = "".join(
            f'<div class="gh-day-pill {"gh-day-pill-active" if idx == today_idx else ""}">{lbl}</div>'
            for idx, lbl in enumerate(days)
        )
        pct = int((enabled_cnt / len(rules)) * 100) if rules else 0
        st.markdown(
            html_clean(
                f"""
                <div class="gh-sage-panel">
                    <div style="display:flex; justify-content:space-between; align-items:center;">
                        <div>
                            <div class="gh-eyebrow" style="margin:0;">Weekly Automation Cadence</div>
                            <strong style="font-size:1rem;">Active Rules &amp; Tasks ({enabled_cnt}/{len(rules)})</strong>
                        </div>
                        <span class="gh-pill gh-pill-optimal">{pct}% Enabled</span>
                    </div>
                    <div class="gh-day-strip">{day_pills}</div>
                </div>
                """
            ),
            unsafe_allow_html=True,
        )

        with st.container(border=True):
            if not rules:
                st.caption("No irrigation rules defined yet. Automatic irrigation defaults to OFF for safety.")
            else:
                for r in rules:
                    rid = r["id"]
                    r_on = bool(r.get("enabled"))
                    tags = []
                    if r.get("auto_mode"):
                        tags.append(f"Soil < {r['moisture_threshold']:.0f}%")
                    if r.get("schedule_enabled"):
                        tags.append(f"Daily @ {r['schedule_time']}")

                    st.markdown(
                        html_clean(
                            f"""
                            <div style="display:flex; justify-content:space-between; align-items:center; padding-top:0.4rem; gap:0.5rem;">
                                <div>
                                    <strong>{r['name']}</strong>
                                    <div style="font-size:0.8rem; color:{t['text_secondary']};">
                                        Target: <code>{r['target_mac']}</code> · {' · '.join(tags) or 'Manual Only'} · {r['duration_sec']}s / cooldown {r['cooldown_min']}m
                                    </div>
                                </div>
                                <div>{pill_html('optimal', 'Enabled') if r_on else pill_html('offline', 'Paused')}</div>
                            </div>
                            """
                        ),
                        unsafe_allow_html=True,
                    )
                    rc1, rc2 = st.columns(2)
                    if rc1.button("Pause" if r_on else "Enable", key=f"irr_tog_{rid}", width='stretch'):
                        store.toggle_irrigation_rule(rid, not r_on)
                        st.rerun()
                    if rc2.button("Delete Rule", key=f"irr_del_{rid}", width='stretch'):
                        store.delete_irrigation_rule(rid)
                        st.rerun()
                    st.divider()

    st.markdown('<div class="gh-eyebrow">Audit History</div><h4 style="margin-top:0;">Irrigation Execution Log</h4>', unsafe_allow_html=True)
    st.caption(f"Total accumulated pump runtime: {total_sec}s across {total_cycles} cycles.")
    if logs:
        ldf = pd.DataFrame(logs)[["timestamp_str", "rule_name", "target_mac", "trigger_reason", "moisture_pct", "duration_sec", "water_estimate_ml", "status"]]
        ldf.columns = ["Timestamp", "Rule", "Node MAC", "Trigger Reason", "Soil (%)", "Duration (s)", "Est. Volume (mL)", "Status"]
        render_themed_table(ldf, theme_mode=theme_mode)
    else:
        st.caption("No automated irrigation cycles recorded yet.")
