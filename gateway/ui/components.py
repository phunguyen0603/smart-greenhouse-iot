"""
Reusable Scandinavian UI Components & State Evaluation Helpers for GREENHOUSE OS.
"""

import time
import streamlit as st
from .tokens import COLORS


def html_clean(markup: str) -> str:
    """Flatten multi-line HTML so Streamlit's Markdown parser never triggers <pre><code> blocks."""
    return " ".join(line.strip() for line in markup.splitlines() if line.strip())


def pill_html(kind: str, label: str) -> str:
    kind_norm = kind if kind in ("optimal", "warning", "critical", "offline", "pending") else "offline"
    return f'<span class="gh-pill gh-pill-{kind_norm}"><span class="gh-pill-dot"></span>{label}</span>'


def evaluate_connection_health(df, has_rows: bool, sys_status: dict, demo_mode: bool) -> dict:
    """Truthfully determine whether telemetry is LIVE, STALE, DISCONNECTED, or DEMO."""
    if demo_mode:
        return {
            "mode": "DEMO",
            "pill": pill_html("warning", "Demo Preview"),
            "summary": "Explicit synthetic demonstration dataset active (no real hardware altered).",
            "is_live": False,
        }

    gw_online = bool(sys_status.get("gateway_online"))
    serial_ready = bool(sys_status.get("serial_ready"))
    serial_conn = bool(sys_status.get("serial_connected"))

    if gw_online and (serial_ready or not sys_status.get("require_hardware", True)):
        return {
            "mode": "LIVE",
            "pill": pill_html("optimal", "Live Connected"),
            "summary": "Gateway service active and streaming telemetry.",
            "is_live": True,
        }

    if gw_online and not serial_ready:
        msg = (
            "Gateway running, waiting for Master USB Serial telemetry."
            if serial_conn
            else "Gateway running — Master ESP32 USB cable disconnected."
        )
        return {
            "mode": "WAIT_SERIAL",
            "pill": pill_html("warning", "Awaiting Hardware"),
            "summary": msg,
            "is_live": False,
        }

    if has_rows and df is not None and not df.empty:
        latest_ts = df["timestamp"].iloc[-1]
        age_s = max(0, int(time.time() - latest_ts.timestamp()))
        return {
            "mode": "DISCONNECTED",
            "pill": pill_html("offline", "Gateway Offline"),
            "summary": f"Gateway service disconnected. Showing last recorded snapshot ({age_s}s ago).",
            "is_live": False,
        }

    return {
        "mode": "DISCONNECTED",
        "pill": pill_html("offline", "Disconnected"),
        "summary": "No live telemetry yet. Start gateway_service.py or enable Demo Preview in System Settings.",
        "is_live": False,
    }


def render_page_header(eyebrow: str, title: str, subtitle: str, health: dict, crop_profile: str):
    c1, c2 = st.columns([3, 1.4])
    with c1:
        st.markdown(
            html_clean(f"""
            <div class="gh-eyebrow">{eyebrow}</div>
            <h1 class="gh-page-title">{title}</h1>
            <p class="gh-page-sub">{subtitle}</p>
            """),
            unsafe_allow_html=True,
        )
    with c2:
        st.markdown(
            html_clean(f"""
            <div style="text-align: right; padding-top: 0.45rem;">
                {health['pill']}
                <div style="font-size: 0.78rem; color: {COLORS['muted_slate']}; margin-top: 0.4rem;">
                    Crop Profile: <strong style="color: {COLORS['charcoal']};">{crop_profile}</strong>
                </div>
            </div>
            """),
            unsafe_allow_html=True,
        )
    if health["mode"] == "DEMO":
        st.markdown(
            html_clean("""
            <div class="gh-demo-banner">
                <strong>DEMO / DEVELOPMENT ENVIRONMENT:</strong> Displaying synthetic preview telemetry.
                No real greenhouse hardware is being actuated in Demo Mode. Switch back to <strong>Live Mode</strong> inside System Settings for physical deployment.
            </div>
            """),
            unsafe_allow_html=True,
        )
    elif health["mode"] in ("DISCONNECTED", "WAIT_SERIAL"):
        st.info(health["summary"])


def render_connection_strip(sys_status: dict, slaves: list, demo_mode: bool):
    gw_ok = bool(sys_status.get("gateway_online"))
    ser_ok = bool(sys_status.get("serial_connected"))
    mqtt_ok = bool(sys_status.get("mqtt_connected"))
    online_slaves = sum(1 for s in slaves if s.get("online"))
    total_slaves = len(slaves)

    with st.container(key="conn_strip"):
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            p = pill_html("warning", "Demo") if demo_mode else (pill_html("optimal", "Online") if gw_ok else pill_html("offline", "Offline"))
            st.markdown(
                f'<div class="gh-card-muted"><div class="gh-kpi-label">PC Gateway</div>{p}</div>',
                unsafe_allow_html=True,
            )
        with c2:
            p = pill_html("optimal", sys_status.get("serial_port") or "Connected") if ser_ok else pill_html("offline", "Disconnected")
            st.markdown(
                f'<div class="gh-card-muted"><div class="gh-kpi-label">Master USB Serial</div>{p}</div>',
                unsafe_allow_html=True,
            )
        with c3:
            mode_lbl = "CoreIOT" if mqtt_ok else "Local Buffer"
            p = pill_html("optimal", mode_lbl) if mqtt_ok else pill_html("warning" if gw_ok else "offline", mode_lbl)
            st.markdown(
                f'<div class="gh-card-muted"><div class="gh-kpi-label">Cloud MQTT</div>{p}</div>',
                unsafe_allow_html=True,
            )
        with c4:
            if total_slaves == 0:
                p = pill_html("offline", "0 Paired")
            elif online_slaves == total_slaves:
                p = pill_html("optimal", f"{online_slaves}/{total_slaves} Online")
            elif online_slaves > 0:
                p = pill_html("warning", f"{online_slaves}/{total_slaves} Online")
            else:
                p = pill_html("critical", f"0/{total_slaves} Online")
            st.markdown(
                f'<div class="gh-card-muted"><div class="gh-kpi-label">ESP-NOW Mesh</div>{p}</div>',
                unsafe_allow_html=True,
            )


def render_command_status_pill(status: str) -> str:
    st_u = (status or "PENDING").upper()
    if st_u == "CONFIRMED":
        return pill_html("optimal", "Confirmed")
    if st_u == "SENT":
        return pill_html("pending", "Dispatched")
    if st_u == "PENDING":
        return pill_html("pending", "Queued")
    if st_u in ("FAILED", "TIMEOUT"):
        return pill_html("critical", st_u.title())
    return pill_html("offline", st_u.title())


def render_command_ledger(store, limit: int = 10):
    cmds = store.get_recent_commands(limit=limit)
    if not cmds:
        st.caption("No device control commands dispatched yet.")
        return

    for cmd in cmds:
        badge = render_command_status_pill(cmd.get("status", "PENDING"))
        err = f" — {cmd['error_msg']}" if cmd.get("error_msg") else ""
        st.markdown(
            html_clean(f"""
            <div style="display:flex; justify-content:space-between; align-items:center; padding:0.55rem 0.75rem; border-bottom:1px solid {COLORS['border_subtle']}; gap:0.5rem; flex-wrap:wrap;">
                <div>
                    <strong style="font-size:0.85rem;">{cmd['node_id']}</strong>
                    <span style="font-size:0.82rem; color:{COLORS['muted_slate']};"> · {cmd['method']} {cmd['params_json']}{err}</span>
                </div>
                <div>{badge}</div>
            </div>
            """),
            unsafe_allow_html=True,
        )


def enqueue_confirmed_command(store, node_id: str, method: str, params, sys_status: dict, demo_mode: bool):
    """Queue command honestly without fabricating backend hardware success."""
    if demo_mode:
        st.warning("Demo Mode active: control signals are not sent to physical greenhouse hardware.")
        return False
    if not sys_status.get("gateway_online"):
        cmd_id = store.enqueue_command(node_id, method, params)
        store.mark_command_status(cmd_id, "FAILED", "PC Gateway service is not running")
        st.error("Command blocked: PC Gateway (`gateway_service.py`) is offline.")
        return False
    store.enqueue_command(node_id, method, params)
    return True
