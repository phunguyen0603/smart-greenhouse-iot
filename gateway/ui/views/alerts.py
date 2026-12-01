"""
Module 6: Alerts & Events — Warning center, critical alerts, device disconnections, and audit trail.
"""

import pandas as pd
import streamlit as st
from ..tokens import COLORS
from ..components import pill_html


@st.dialog("Acknowledge All Unread Alerts")
def _confirm_ack_all(store, unack_cnt: int):
    st.write(f"Mark all **{unack_cnt}** unacknowledged events as reviewed?")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", key="ack_cancel", width='stretch'):
        st.rerun()
    if c2.button("Acknowledge All", type="primary", key="ack_confirm", width='stretch'):
        store.acknowledge_all_events()
        st.rerun()


def render_alerts(store, sys_status: dict, slaves: list, events: list):
    unack_cnt = sum(1 for e in events if e.get("acknowledged") == 0)
    crit_cnt = sum(1 for e in events if e.get("severity") == "CRITICAL")
    warn_cnt = sum(1 for e in events if e.get("severity") == "WARNING")
    offline_slaves = [s for s in slaves if not s.get("online")]
    disc_events = [e for e in events if e.get("event_type") in ("NETWORK_OFFLINE", "COMMAND_FAILED")]

    # Summary Metrics
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Unacknowledged", unack_cnt)
    k2.metric("Critical Alerts", crit_cnt)
    k3.metric("Warnings", warn_cnt)
    k4.metric("Disconnected Slaves", len(offline_slaves))

    # Active Disconnection Diagnostics Panel
    with st.container(border=True):
        st.markdown('<div class="gh-eyebrow">Link & Hardware Watchdog</div><h4 style="margin-top:0;">Disconnection Status</h4>', unsafe_allow_html=True)
        dc1, dc2, dc3 = st.columns(3)
        with dc1:
            gw_ok = bool(sys_status.get("gateway_online"))
            st.markdown(f"**PC Gateway Process**  \n{pill_html('optimal', 'Healthy') if gw_ok else pill_html('critical', 'Disconnected')}", unsafe_allow_html=True)
        with dc2:
            ser_ok = bool(sys_status.get("serial_connected"))
            st.markdown(f"**Master USB Serial**  \n{pill_html('optimal', 'Connected') if ser_ok else pill_html('warning', 'Disconnected')}", unsafe_allow_html=True)
        with dc3:
            mqtt_ok = bool(sys_status.get("mqtt_connected"))
            st.markdown(f"**CoreIOT Cloud Link**  \n{pill_html('optimal', 'Connected') if mqtt_ok else pill_html('warning', 'Offline Buffer Active')}", unsafe_allow_html=True)

        if offline_slaves:
            names = ", ".join(f"{s['device_id']} ({s['mac']})" for s in offline_slaves)
            st.warning(f"Unreachable ESP-NOW Slave(s): {names}")
        elif disc_events and not sys_status.get("mqtt_connected"):
            st.caption(f"Latest disconnect log: {disc_events[0]['timestamp_str']} — {disc_events[0]['description']}")

    st.divider()

    # Filter Bar & Audit Table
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
        st.dataframe(ev_df, width='stretch', hide_index=True)

        st.download_button(
            "Export Filtered Audit Log (.CSV)",
            data=ev_df.to_csv(index=False).encode("utf-8-sig"),
            file_name="greenhouse_alerts_audit.csv",
            mime="text/csv",
        )
    else:
        st.info("No alerts or events match the selected filters.")
