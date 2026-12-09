"""
Reusable Bento & GroCloud UI Components & State Evaluation Helpers for GREENHOUSE OS.
"""

import html as _html
from datetime import datetime
import streamlit as st
from .tokens import get_theme
from .assets import svg_icon

try:
    from zone_resolver import (  # noqa: F401
        calc_vpd_kpa,
        rs485_is_air,
        rs485_is_soil,
        classify_climate_state,
        build_fusion_options,
        format_fusion_label,
        evaluate_connection_state,
        resolve_zone_state as resolve_ui_zone_state,
    )
except ImportError:
    from ..zone_resolver import (  # noqa: F401
        calc_vpd_kpa,
        rs485_is_air,
        rs485_is_soil,
        classify_climate_state,
        build_fusion_options,
        format_fusion_label,
        evaluate_connection_state,
        resolve_zone_state as resolve_ui_zone_state,
    )


def html_clean(markup: str) -> str:
    """Flatten multi-line HTML so Streamlit's Markdown parser never triggers <pre><code> blocks."""
    return " ".join(line.strip() for line in markup.splitlines() if line.strip())


def render_themed_table(df, theme_mode: str = "light", max_rows: int = 100):
    """Render DataFrame natively in Light Mode and as styled HTML table in Dark Mode (no stark white canvas)."""
    if df is None or df.empty:
        return
    if theme_mode != "dark":
        st.dataframe(df, width='stretch', hide_index=True)
        return
    view = df.head(max_rows)
    headers = "".join(f"<th>{_html.escape(str(col))}</th>" for col in view.columns)
    rows_html = ""
    for _, row in view.iterrows():
        cells = "".join(f"<td>{_html.escape(str(row[col]))}</td>" for col in view.columns)
        rows_html += f"<tr>{cells}</tr>"
    st.markdown(
        html_clean(
            f'<div class="gh-table-wrap"><table class="gh-table"><thead><tr>{headers}</tr></thead><tbody>{rows_html}</tbody></table></div>'
        ),
        unsafe_allow_html=True,
    )


def pill_html(kind: str, label: str) -> str:
    kind_norm = kind if kind in ("optimal", "warning", "critical", "offline", "pending") else "offline"
    return f'<span class="gh-pill gh-pill-{kind_norm}"><span class="gh-pill-dot"></span>{label}</span>'


def build_sparkline_svg(values: list, stroke_color: str, fill_color: str, width: int = 128, height: int = 28) -> str:
    """Render an inline SVG mini-sparkline for Bento & GroCloud KPI cards."""
    clean = [float(v) for v in values if v is not None]
    if len(clean) < 2:
        y_mid = height // 2
        return (
            f'<svg width="100%" height="{height}" viewBox="0 0 {width} {height}" preserveAspectRatio="none" aria-hidden="true">'
            f'<line x1="2" y1="{y_mid}" x2="{width - 2}" y2="{y_mid}" stroke="{stroke_color}" stroke-width="1.6" stroke-dasharray="3 3" opacity="0.45"/>'
            f'</svg>'
        )
    sample = clean[-24:]
    lo, hi = min(sample), max(sample)
    span = (hi - lo) if (hi - lo) > 1e-5 else 1.0
    pad_x, pad_y = 2.0, 3.0
    usable_w = width - pad_x * 2
    usable_h = height - pad_y * 2
    pts = []
    for idx, val in enumerate(sample):
        x = pad_x + (idx / (len(sample) - 1)) * usable_w
        y = pad_y + (1.0 - (val - lo) / span) * usable_h
        pts.append(f"{x:.1f},{y:.1f}")
    poly = " ".join(pts)
    area = f"{pad_x:.1f},{height - 1} {poly} {width - pad_x:.1f},{height - 1}"
    return (
        f'<svg width="100%" height="{height}" viewBox="0 0 {width} {height}" preserveAspectRatio="none" aria-hidden="true">'
        f'<polygon points="{area}" fill="{fill_color}" opacity="0.22"/>'
        f'<polyline points="{poly}" fill="none" stroke="{stroke_color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
        f'</svg>'
    )


def build_confidence_ring_svg(percent: float, theme_mode: str = "light", size: int = 92) -> str:
    """Circular confidence gauge inspired by AI Plant Health Analysis card."""
    t = get_theme(theme_mode)
    pct = max(0.0, min(100.0, float(percent)))
    r = 36
    c = 2 * 3.14159 * r
    dash = c * (pct / 100.0)
    track = t["border_strong"]
    ring = t["accent"]
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 92 92" aria-hidden="true">'
        f'<circle cx="46" cy="46" r="{r}" fill="none" stroke="{track}" stroke-width="8"/>'
        f'<circle cx="46" cy="46" r="{r}" fill="none" stroke="{ring}" stroke-width="8" '
        f'stroke-dasharray="{dash:.1f} {c:.1f}" stroke-linecap="round" transform="rotate(-90 46 46)"/>'
        f'<text x="46" y="49" text-anchor="middle" font-family="Plus Jakarta Sans, sans-serif" '
        f'font-size="16" font-weight="800" fill="{t["text_primary"]}">{pct:.0f}%</text>'
        f'</svg>'
    )


def evaluate_connection_health(df, has_rows: bool, sys_status: dict, demo_mode: bool) -> dict:
    """Truthfully determine whether telemetry is LIVE, WAIT_SERIAL, DISCONNECTED, or DEMO."""
    state = evaluate_connection_state(df, has_rows, sys_status, demo_mode)
    mode = state["mode"]
    pill_map = {
        "DEMO": pill_html("warning", "Demo Preview"),
        "LIVE": pill_html("optimal", "Live Connected"),
        "WAIT_SERIAL": pill_html("warning", "Awaiting Hardware"),
    }
    legacy_mode = "DISCONNECTED" if mode == "OFFLINE" else mode
    if mode == "OFFLINE":
        lbl = "Gateway Offline" if (has_rows and df is not None and not df.empty) else "Disconnected"
        pill = pill_html("offline", lbl)
    else:
        pill = pill_map[mode]
    return {
        "mode": legacy_mode,
        "pill": pill,
        "summary": state["summary_en"],
        "is_live": state["is_live"],
    }


def render_page_header(
    eyebrow: str,
    title: str,
    subtitle: str,
    health: dict,
    crop_profile: str,
    unread_alerts: int = 0,
    theme_mode: str = "light",
):
    t = get_theme(theme_mode)
    now_str = datetime.now().strftime("%a, %d %b · %H:%M")
    bell_icon = svg_icon("bell", size=14, color=t["text_primary"])
    clock_icon = svg_icon("clock", size=14, color=t["text_secondary"])
    leaf_icon = svg_icon("leaf", size=14, color=t["accent"])
    badge_html = f'<span class="gh-alert-count">{unread_alerts}</span>' if unread_alerts > 0 else ""

    st.markdown(
        html_clean(
            f"""
            <div class="gh-topbar">
                <div>
                    <div class="gh-eyebrow">{eyebrow}</div>
                    <h1 class="gh-page-title">{title}</h1>
                    <p class="gh-page-sub">{subtitle}</p>
                </div>
                <div class="gh-header-chips">
                    <span class="gh-chip">{clock_icon} {now_str}</span>
                    <span class="gh-chip">{leaf_icon} {crop_profile}</span>
                    <span class="gh-chip">{bell_icon} Alerts {badge_html}</span>
                    {health['pill']}
                </div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )
    if health["mode"] == "DEMO":
        st.markdown(
            html_clean(
                """
                <div class="gh-demo-banner">
                    <strong>DEMO / DEVELOPMENT ENVIRONMENT:</strong> Displaying synthetic preview telemetry.
                    No real greenhouse hardware is being actuated in Demo Mode. Switch back to <strong>Live Mode</strong> inside System Settings for physical deployment.
                </div>
                """
            ),
            unsafe_allow_html=True,
        )
    elif health["mode"] in ("DISCONNECTED", "WAIT_SERIAL"):
        st.info(health["summary"])


def render_connection_strip(sys_status: dict, slaves: list, demo_mode: bool, theme_mode: str = "light"):
    t = get_theme(theme_mode)
    gw_ok = bool(sys_status.get("gateway_online"))
    ser_ok = bool(sys_status.get("serial_connected"))
    mqtt_ok = bool(sys_status.get("mqtt_connected"))
    online_slaves = sum(1 for s in slaves if s.get("online"))
    total_slaves = len(slaves)

    with st.container(key="conn_strip"):
        c1, c2, c3, c4 = st.columns(4)
        cards = [
            (
                c1,
                "cpu",
                "PC Gateway",
                pill_html("warning", "Demo") if demo_mode else (pill_html("optimal", "Online") if gw_ok else pill_html("offline", "Offline")),
            ),
            (
                c2,
                "sliders",
                "Master USB Serial",
                pill_html("optimal", sys_status.get("serial_port") or "Connected") if ser_ok else pill_html("offline", "Disconnected"),
            ),
            (
                c3,
                "wifi",
                "Cloud MQTT",
                pill_html("optimal", "CoreIOT") if mqtt_ok else pill_html("warning" if gw_ok else "offline", "Local Buffer"),
            ),
            (
                c4,
                "leaf",
                "ESP-NOW Mesh",
                pill_html("offline", "0 Paired")
                if total_slaves == 0
                else (
                    pill_html("optimal", f"{online_slaves}/{total_slaves} Online")
                    if online_slaves == total_slaves
                    else (
                        pill_html("warning", f"{online_slaves}/{total_slaves} Online")
                        if online_slaves > 0
                        else pill_html("critical", f"0/{total_slaves} Online")
                    )
                ),
            ),
        ]
        for col, ico, label, pill in cards:
            with col:
                st.markdown(
                    html_clean(
                        f"""
                        <div class="gh-card-muted">
                            <div style="display:flex; justify-content:space-between; align-items:center; gap:0.5rem;">
                                <div>
                                    <div class="gh-kpi-label">{label}</div>
                                    {pill}
                                </div>
                                <div style="opacity:0.75;">{svg_icon(ico, size=18, color=t['accent'])}</div>
                            </div>
                        </div>
                        """
                    ),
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


def render_command_ledger(store, limit: int = 10, theme_mode: str = "light"):
    t = get_theme(theme_mode)
    cmds = store.get_recent_commands(limit=limit)
    if not cmds:
        st.caption("No device control commands dispatched yet.")
        return

    for cmd in cmds:
        badge = render_command_status_pill(cmd.get("status", "PENDING"))
        err = f" — {cmd['error_msg']}" if cmd.get("error_msg") else ""
        st.markdown(
            html_clean(
                f"""
                <div style="display:flex; justify-content:space-between; align-items:center; padding:0.55rem 0.75rem; border-bottom:1px solid {t['border']}; gap:0.5rem; flex-wrap:wrap;">
                    <div>
                        <strong style="font-size:0.84rem; color:{t['text_primary']};">{cmd['node_id']}</strong>
                        <span style="font-size:0.8rem; color:{t['text_secondary']};"> · {cmd['method']} {cmd['params_json']}{err}</span>
                    </div>
                    <div>{badge}</div>
                </div>
                """
            ),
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

