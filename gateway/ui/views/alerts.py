"""
Module 6: Alerts & Events — Warning center, critical alerts, device disconnections, and audit trail.
"""

import pandas as pd
import streamlit as st
from ..tokens import get_theme
from ..components import pill_html, render_themed_table, html_clean


@st.dialog("Acknowledge All Unread Alerts")
def _confirm_ack_all(store, unack_cnt: int):
    st.write(f"Mark all **{unack_cnt}** unacknowledged events as reviewed?")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", key="ack_cancel", width='stretch'):
        st.rerun()
    if c2.button("Acknowledge All", type="primary", key="ack_confirm", width='stretch'):
        store.acknowledge_all_events()
        st.rerun()


def render_alerts(store, sys_status: dict, slaves: list, events: list, theme_mode: str = "light"):
    t = get_theme(theme_mode)
    unack_cnt = sum(1 for e in events if e.get("acknowledged") == 0)
    crit_cnt = sum(1 for e in events if e.get("severity") == "CRITICAL")
    warn_cnt = sum(1 for e in events if e.get("severity") == "WARNING")
    offline_slaves = [s for s in slaves if not s.get("online")]
    disc_events = [e for e in events if e.get("event_type") in ("NETWORK_OFFLINE", "COMMAND_FAILED")]

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Unacknowledged", unack_cnt)
    k2.metric("Critical Alerts", crit_cnt)
    k3.metric("Warnings", warn_cnt)
    k4.metric("Disconnected Slaves", len(offline_slaves))

    with st.container(border=True):
        st.markdown('<div class="gh-eyebrow">Link &amp; Hardware Watchdog</div><h4 style="margin-top:0;">Disconnection Status</h4>', unsafe_allow_html=True)
        dc1, dc2, dc3 = st.columns(3)
        gw_ok = bool(sys_status.get("gateway_online"))
        ser_ok = bool(sys_status.get("serial_connected"))
        mqtt_ok = bool(sys_status.get("mqtt_connected"))

        for col, title, ok, ok_lbl, bad_lbl, bad_kind in [
            (dc1, "PC Gateway Process", gw_ok, "Healthy", "Disconnected", "critical"),
            (dc2, "Master USB Serial", ser_ok, "Connected", "Disconnected", "warning"),
            (dc3, "CoreIOT Cloud Link", mqtt_ok, "Connected", "Offline Buffer Active", "warning"),
        ]:
            with col:
                dot = "gh-dot-online" if ok else ("gh-dot-warn" if bad_kind == "warning" else "gh-dot-off")
                st.markdown(
                    html_clean(
                        f"""
                        <div class="gh-device-row">
                            <div style="display:flex; align-items:center; justify-content:space-between; gap:0.5rem;">
                                <div style="display:flex; align-items:center; gap:0.5rem;">
                                    <span class="gh-dot {dot}"></span>
                                    <strong style="font-size:0.85rem; color:{t['text_primary']};">{title}</strong>
                                </div>
                                {pill_html('optimal', ok_lbl) if ok else pill_html(bad_kind, bad_lbl)}
                            </div>
                        </div>
                        """
                    ),
                    unsafe_allow_html=True,
                )

        if offline_slaves:
            names = ", ".join(f"{s['device_id']} ({s['mac']})" for s in offline_slaves)
            st.warning(f"Unreachable ESP-NOW Slave(s): {names}")
        elif disc_events and not mqtt_ok:
            st.caption(f"Latest disconnect log: {disc_events[0]['timestamp_str']} — {disc_events[0]['description']}")

    st.divider()

    f1, f2, f3, a1 = st.columns([1.2, 1.4, 1.2, 1.2])
    sev_filter = f1.selectbox("Severity", ["ALL", "CRITICAL", "WARNING", "INFO"], key="al_sev")
    type_options = ["ALL"] + sorted(list({e["event_type"] for e in events}))
    type_filter = f2.selectbox("Event Type", type_options, key="al_type")
    ack_filter = f3.selectbox("Review Status", ["ALL", "Unread Only", "Acknowledged"], key="al_ack")

    with a1:
        st.write("")
        if st.button("Acknowledge All", type="primary", disabled=(unack_cnt == 0), key="al_ack_all", width='stretch'):
            _confirm_ack_all(store, unack_cnt)

    filtered = store.get_events(severity=sev_filter, event_type=type_filter, limit=300)
    if ack_filter == "Unread Only":
        filtered = [e for e in filtered if e.get("acknowledged") == 0]
    elif ack_filter == "Acknowledged":
        filtered = [e for e in filtered if e.get("acknowledged") == 1]

    if filtered:
        ev_df = pd.DataFrame(filtered)[["id", "timestamp_str", "node_id", "event_type", "severity", "description", "acknowledged"]]
        ev_df.columns = ["ID", "Timestamp", "Node", "Event Type", "Severity", "Description", "Ack"]
        render_themed_table(ev_df, theme_mode=theme_mode, max_rows=150)

        st.download_button(
            "Export Filtered Audit Log (.CSV)",
            data=ev_df.to_csv(index=False).encode("utf-8-sig"),
            file_name="greenhouse_alerts_audit.csv",
            mime="text/csv",
        )
    else:
        st.info("No alerts or events match the selected filters.")
