"""
Module 4: Irrigation Management — Scheduling, automated soil-moisture watering rules,
thresholds, water runtime estimates, and irrigation execution history.
"""

import pandas as pd
import streamlit as st
from ..tokens import COLORS, CAPABILITY_FLAGS
from ..components import pill_html, html_clean


def render_irrigation(store, slaves: list, sys_status: dict, demo_mode: bool):
    soil_pump_slaves = [
        s for s in slaves
        if (int(s.get("caps_mask", 0)) & CAPABILITY_FLAGS["pump"]) or (int(s.get("caps_mask", 0)) & CAPABILITY_FLAGS["soil"])
    ]
    logs = store.get_irrigation_logs(limit=100)
    rules = store.get_irrigation_rules()

    total_cycles = len(logs)
    total_sec = sum(int(l.get("duration_sec", 0)) for l in logs)
    est_liters = sum(float(l.get("water_estimate_ml", 0.0)) for l in logs) / 1000.0

    # Summary strip (supports both Master 1-node setup and ESP-NOW Slaves)
    m_caps = int(sys_status.get("master_caps", 0))
    m_has_soil = bool(m_caps & CAPABILITY_FLAGS["soil"]) and (bool(sys_status.get("serial_ready")) or demo_mode)
    m_has_pump = bool(m_caps & CAPABILITY_FLAGS["pump"])

    m1, m2, m3, m4 = st.columns(4)
    online_soil = [s for s in slaves if s.get("online") and (int(s.get("caps_mask", 0)) & CAPABILITY_FLAGS["soil"])]
    if m_has_soil:
        cur_soil = f"{float(sys_status.get('master_soil', 0.0)):.1f} %"
    elif online_soil:
        cur_soil = f"{online_soil[0]['soil_moisture']:.1f} %"
    else:
        cur_soil = "N/A"
    m1.metric("Active Soil Probe", cur_soil, help="Latest reading from Master A0 or ESP-NOW soil probe")
    m2.metric("Active Rules", sum(1 for r in rules if r.get("enabled")))
    m3.metric("Logged Cycles", total_cycles)
    m4.metric("Est. Water Used", f"{est_liters:.2f} L", help="Estimated from pump runtime (~18 mL/s); no physical flow meter connected")

    if not sys_status.get("gateway_online") and not demo_mode:
        st.warning("Automatic irrigation rules require `gateway_service.py` to be running.")

    left, right = st.columns([1.05, 1.25])

    with left:
        with st.container(border=True):
            st.markdown('<div class="gh-eyebrow">Rule Designer</div><h4 style="margin-top:0;">Create Watering Rule & Schedule</h4>', unsafe_allow_html=True)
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
        with st.container(border=True):
            st.markdown('<div class="gh-eyebrow">Configured Rules</div><h4 style="margin-top:0;">Active Automation & Schedules</h4>', unsafe_allow_html=True)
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
                        html_clean(f"""
                        <div style="display:flex; justify-content:space-between; align-items:center; padding-top:0.5rem; gap:0.5rem;">
                            <div>
                                <strong>{r['name']}</strong>
                                <div style="font-size:0.8rem; color:{COLORS['muted_slate']};">
                                    Target: <code>{r['target_mac']}</code> · {' · '.join(tags) or 'Manual Only'} · {r['duration_sec']}s / cooldown {r['cooldown_min']}m
                                </div>
                            </div>
                            <div>{pill_html('optimal', 'Enabled') if r_on else pill_html('offline', 'Paused')}</div>
                        </div>
                        """),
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
        st.dataframe(ldf, width='stretch', hide_index=True)
    else:
        st.caption("No automated irrigation cycles recorded yet.")
