"""
Module 5: Analytics & Reports — Daily/Weekly/Monthly trends, Gateway Predictive AI (T09),
device actuation analytics, Gemini Agronomist Assistant (N01), and data export.
"""

import os
import sys
import pandas as pd
import streamlit as st

GATEWAY_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if GATEWAY_DIR not in sys.path:
    sys.path.append(GATEWAY_DIR)
from llm_assistant import analyze_greenhouse_state  # noqa: E402
from ..tokens import COLORS
from ..charts import render_forecast_chart, render_event_bar_chart
from ..components import pill_html, enqueue_confirmed_command


def _aggregate_trends(df: pd.DataFrame, period: str) -> pd.DataFrame:
    work = df.copy()
    work["ts"] = pd.to_datetime(work["timestamp"])
    if period == "Daily":
        work["bucket"] = work["ts"].dt.strftime("%Y-%m-%d")
    elif period == "Weekly":
        work["bucket"] = work["ts"].dt.to_period("W").astype(str)
    else:
        work["bucket"] = work["ts"].dt.to_period("M").astype(str)

    agg = (
        work.groupby("bucket", as_index=False)
        .agg(
            Samples=("temperature", "count"),
            Avg_Temp=("temperature", "mean"),
            Max_Temp=("temperature", "max"),
            Min_Temp=("temperature", "min"),
            Avg_Humi=("humidity", "mean"),
            Avg_VPD=("vpd", "mean"),
        )
        .sort_values("bucket", ascending=False)
    )
    for col in ("Avg_Temp", "Max_Temp", "Min_Temp", "Avg_Humi", "Avg_VPD"):
        agg[col] = agg[col].round(2)
    return agg


def render_analytics(store, df, has_rows: bool, health: dict, sys_status: dict, events: list, crop_profile: str, demo_mode: bool):
    has_data = df is not None and not df.empty and (health["is_live"] or demo_mode or has_rows)

    # ---------- Section 1: Gateway Predictive AI (T09) ----------
    st.markdown('<div class="gh-eyebrow">Edge-to-Gateway AI (T09)</div><h3 style="margin-top:0;">60-Minute Climate Forecast & Trends</h3>', unsafe_allow_html=True)

    if has_data:
        latest = df.iloc[-1]
        p1, p2, p3, p4 = st.columns(4)
        p1.metric("Projected Temp (+60m)", f"{float(latest.get('predicted_temp_60m', latest['temperature'])):.2f} °C")
        p2.metric("Projected VPD (+60m)", f"{float(latest.get('predicted_vpd_60m', latest['vpd'])):.3f} kPa")
        with p3:
            shock = bool(latest.get("thermal_shock_risk", 0))
            st.markdown(f'<div class="gh-card"><div class="gh-kpi-label">Thermal Shock Risk</div>{pill_html("critical", "Elevated") if shock else pill_html("optimal", "Nominal")}</div>', unsafe_allow_html=True)
        with p4:
            dew = bool(latest.get("dew_risk", 0))
            st.markdown(f'<div class="gh-card"><div class="gh-kpi-label">Dew Condensation</div>{pill_html("warning", "Risk Detected") if dew else pill_html("optimal", "Safe")}</div>', unsafe_allow_html=True)

        with st.container(border=True):
            fc = render_forecast_chart(df, height=265)
            if fc:
                st.altair_chart(fc, width='stretch')
    else:
        st.info("Predictive trends require telemetry samples in SQLite or Demo Preview Mode.")

    st.divider()

    # ---------- Section 2: Daily / Weekly / Monthly Analytics & Exports ----------
    c_left, c_right = st.columns([1.3, 1.0])
    with c_left:
        with st.container(border=True):
            st.markdown('<div class="gh-eyebrow">Aggregated Environmental Reports</div><h4 style="margin-top:0;">Historical Period Summary</h4>', unsafe_allow_html=True)
            period = st.radio("Aggregation Window", ["Daily", "Weekly", "Monthly"], horizontal=True, key="an_period")
            if has_data:
                agg_df = _aggregate_trends(df, period)
                st.dataframe(agg_df, width='stretch', hide_index=True)

                exp1, exp2 = st.columns(2)
                exp1.download_button(
                    "Export Aggregated Summary (.CSV)",
                    data=agg_df.to_csv(index=False).encode("utf-8-sig"),
                    file_name=f"greenhouse_{period.lower()}_summary.csv",
                    mime="text/csv",
                    width='stretch',
                )
                raw_export = df.drop(columns=["id"], errors="ignore")
                exp2.download_button(
                    "Export Telemetry Series (.CSV)",
                    data=raw_export.to_csv(index=False).encode("utf-8-sig"),
                    file_name="greenhouse_telemetry_raw.csv",
                    mime="text/csv",
                    width='stretch',
                )
            else:
                st.caption("No historical telemetry rows available for export.")

    with c_right:
        with st.container(border=True):
            st.markdown('<div class="gh-eyebrow">Operational Breakdown</div><h4 style="margin-top:0;">Device & Alert Activity</h4>', unsafe_allow_html=True)
            act_cnt = sum(1 for e in events if "RPC" in e.get("event_type", ""))
            alert_cnt = sum(1 for e in events if e.get("severity") in ("WARNING", "CRITICAL"))
            s1, s2 = st.columns(2)
            s1.metric("Control Actuations", act_cnt)
            s2.metric("Warnings & Criticals", alert_cnt)
            bar = render_event_bar_chart(events, height=220)
            if bar:
                st.altair_chart(bar, width='stretch')
            else:
                st.caption("No event history recorded yet.")

    st.divider()

    # ---------- Section 3: Gemini Agronomist Assistant (N01) ----------
    st.markdown(f'<div class="gh-eyebrow">Cloud Intelligence (N01)</div><h3 style="margin-top:0;">Gemini Agronomist Assistant — {crop_profile}</h3>', unsafe_allow_html=True)
    with st.container(border=True):
        c_key, c_stat = st.columns([2.4, 1])
        api_key_input = c_key.text_input(
            "Google Gemini API Key",
            value=os.environ.get("GEMINI_API_KEY", ""),
            placeholder="AIzaSy...",
            type="password",
            key="an_gemini_key",
        )
        c_stat.markdown(
            f'<div style="padding-top:1.75rem;">{pill_html("optimal", "API Key Loaded") if api_key_input else pill_html("warning", "API Key Required")}</div>',
            unsafe_allow_html=True,
        )

        q1, q2, q3 = st.columns(3)
        preset_q = ""
        if q1.button("Heat Stress Risk Assessment", key="an_q1", width='stretch'):
            preset_q = "Với tốc độ tăng nhiệt và chỉ số VPD hiện tại, cây có nguy cơ bị sốc nhiệt hoặc cháy rìa lá không?"
        if q2.button("Fungal & Dew Risk Assessment", key="an_q2", width='stretch'):
            preset_q = "Độ ẩm và VPD hiện tại có tạo điều kiện cho nấm phấn trắng hoặc đọng sương hại lá không?"
        if q3.button("Ventilation & Irrigation Advice", key="an_q3", width='stretch'):
            preset_q = "Tôi nên bật quạt đối lưu hay kích hoạt bơm tưới lúc này? Thời gian khuyến nghị là bao lâu?"

        user_question = st.text_input(
            "Ask Agronomist AI",
            value=preset_q,
            placeholder="Ask a physiology, VPD, disease, or control question...",
            key="an_llm_question",
        )

        can_analyze = has_data
        if st.button("Run Agronomic Diagnosis", type="primary", disabled=not can_analyze, key="an_run_llm", width='stretch'):
            latest_ai = df.iloc[-1]
            trend_ctx = {
                "pred_temp_60m": float(latest_ai.get("predicted_temp_60m", latest_ai["temperature"])),
                "pred_vpd_60m": float(latest_ai.get("predicted_vpd_60m", latest_ai["vpd"])),
                "thermal_shock_risk": bool(latest_ai.get("thermal_shock_risk", False)),
                "dew_risk": bool(latest_ai.get("dew_risk", False)),
            }
            with st.spinner("Consulting Google Gemini Agronomist..."):
                advice = analyze_greenhouse_state(
                    temp=float(latest_ai["temperature"]),
                    humi=float(latest_ai["humidity"]),
                    vpd=float(latest_ai["vpd"]),
                    ai_state_str=str(latest_ai.get("ai_state_str", "OPTIMAL")),
                    crop_name=crop_profile,
                    api_key=api_key_input or None,
                    trend_info=trend_ctx,
                    user_question=user_question or None,
                )
                st.session_state["last_llm_advice"] = advice

        if "last_llm_advice" in st.session_state:
            adv = st.session_state["last_llm_advice"]
            st.markdown("---")
            st.markdown(str(adv))

            rec_fan = getattr(adv, "fan", None)
            rec_pump = getattr(adv, "pump", None)
            if rec_fan or rec_pump:
                st.markdown("##### Recommended Actions")
                ac1, ac2 = st.columns(2)
                if rec_fan and ac1.button("Queue Master Fan ON (Recommended)", key="an_rec_fan", disabled=demo_mode, width='stretch'):
                    if enqueue_confirmed_command(store, "Master", "setStateFAN", True, sys_status, demo_mode):
                        st.toast("Master Fan ON queued — check Device Control ledger.")
                if rec_pump and ac2.button("Queue Master Pump ON (Recommended)", key="an_rec_pump", disabled=demo_mode, width='stretch'):
                    if enqueue_confirmed_command(store, "Master", "setStatePUMP", True, sys_status, demo_mode):
                        st.toast("Master Pump ON queued — check Device Control ledger.")
