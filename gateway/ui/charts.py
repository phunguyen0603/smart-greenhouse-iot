"""
GREENHOUSE OS — Dual-Theme Altair Chart Library (Light Botanical Bento & Dark GroCloud Pro).
"""

import altair as alt
import pandas as pd
from .tokens import get_theme


def _style_chart(chart: alt.Chart, theme_mode: str = "light") -> alt.Chart:
    t = get_theme(theme_mode)
    return (
        chart.configure_view(stroke=None, strokeWidth=0, fill="transparent")
        .configure(background="transparent", padding={"left": 4, "right": 10, "top": 6, "bottom": 4})
        .configure_axis(
            gridColor=t["chart_grid"],
            gridOpacity=0.85,
            domainColor=t["border"],
            tickColor=t["border"],
            labelColor=t["text_secondary"],
            titleColor=t["text_primary"],
            labelFont="Manrope, sans-serif",
            titleFont="Plus Jakarta Sans, sans-serif",
            labelFontSize=11,
            titleFontSize=11,
            titleFontWeight=600,
        )
        .configure_legend(
            labelColor=t["text_primary"],
            titleColor=t["text_secondary"],
            labelFont="Manrope, sans-serif",
            labelFontSize=11,
            labelLimit=160,
            orient="top-left",
            direction="horizontal",
        )
    )


def render_climate_chart(df: pd.DataFrame, height: int = 275, theme_mode: str = "light"):
    if df is None or df.empty:
        return None
    t = get_theme(theme_mode)
    melted = df[["timestamp", "temperature", "humidity"]].rename(
        columns={"temperature": "Temp (°C)", "humidity": "Humidity (%)"}
    ).melt(id_vars=["timestamp"], var_name="Metric", value_name="Value")

    color_scale = alt.Scale(
        domain=["Temp (°C)", "Humidity (%)"],
        range=[t["chart_temp"], t["chart_humi"]],
    )

    chart = (
        alt.Chart(melted)
        .mark_line(strokeWidth=2.4, interpolate="monotone")
        .encode(
            x=alt.X("timestamp:T", title="Time", axis=alt.Axis(format="%H:%M", labelOverlap=True)),
            y=alt.Y("Value:Q", title="Reading"),
            color=alt.Color("Metric:N", scale=color_scale, title=""),
            tooltip=[
                alt.Tooltip("timestamp:T", title="Time", format="%Y-%m-%d %H:%M:%S"),
                alt.Tooltip("Metric:N", title="Parameter"),
                alt.Tooltip("Value:Q", title="Value", format=".2f"),
            ],
        )
        .properties(width="container", height=height)
        .interactive()
    )
    return _style_chart(chart, theme_mode)


def render_vpd_chart(df: pd.DataFrame, vpd_low: float = 0.45, vpd_high: float = 1.80, height: int = 260, theme_mode: str = "light"):
    if df is None or df.empty:
        return None
    t = get_theme(theme_mode)
    base_df = df[["timestamp", "vpd"]].copy()
    base_df["band_low"] = float(vpd_low)
    base_df["band_high"] = float(vpd_high)

    band = (
        alt.Chart(base_df)
        .mark_area(color=t["chart_band"], opacity=0.55)
        .encode(
            x=alt.X("timestamp:T", title="Time", axis=alt.Axis(format="%H:%M", labelOverlap=True)),
            y=alt.Y("band_low:Q", title="VPD (kPa)"),
            y2="band_high:Q",
        )
    )

    line = (
        alt.Chart(base_df)
        .mark_line(color=t["chart_vpd"], strokeWidth=2.5, interpolate="monotone")
        .encode(
            x="timestamp:T",
            y="vpd:Q",
            tooltip=[
                alt.Tooltip("timestamp:T", title="Time", format="%Y-%m-%d %H:%M:%S"),
                alt.Tooltip("vpd:Q", title="VPD (kPa)", format=".3f"),
            ],
        )
    )

    return _style_chart((band + line).properties(width="container", height=height), theme_mode).interactive()


def render_metric_chart(df: pd.DataFrame, column: str, title: str, min_opt=None, max_opt=None, height: int = 230, theme_mode: str = "light"):
    if df is None or df.empty or column not in df.columns:
        return None
    t = get_theme(theme_mode)
    sub = df[["timestamp", column]].dropna().copy()
    if sub.empty:
        return None

    layers = []
    if min_opt is not None and max_opt is not None:
        sub["_low"] = float(min_opt)
        sub["_high"] = float(max_opt)
        layers.append(
            alt.Chart(sub)
            .mark_area(color=t["chart_band"], opacity=0.5)
            .encode(x=alt.X("timestamp:T", title="Time"), y="_low:Q", y2="_high:Q")
        )

    layers.append(
        alt.Chart(sub)
        .mark_area(
            line={"color": t["chart_temp"], "width": 2.3},
            color=t["chart_temp"],
            opacity=0.14,
            interpolate="monotone",
        )
        .encode(
            x=alt.X("timestamp:T", title="Time", axis=alt.Axis(format="%H:%M", labelOverlap=True)),
            y=alt.Y(f"{column}:Q", title=title),
            tooltip=[
                alt.Tooltip("timestamp:T", title="Time", format="%Y-%m-%d %H:%M:%S"),
                alt.Tooltip(f"{column}:Q", title=title, format=".2f"),
            ],
        )
    )

    return _style_chart(alt.layer(*layers).properties(width="container", height=height), theme_mode).interactive()


def render_forecast_chart(df: pd.DataFrame, height: int = 260, theme_mode: str = "light"):
    if df is None or df.empty or "predicted_temp_60m" not in df.columns:
        return None
    t = get_theme(theme_mode)
    melted = df[["timestamp", "temperature", "predicted_temp_60m"]].rename(
        columns={"temperature": "Measured (°C)", "predicted_temp_60m": "Forecast +60m (°C)"}
    ).melt(id_vars=["timestamp"], var_name="Series", value_name="Temp")

    scale = alt.Scale(
        domain=["Measured (°C)", "Forecast +60m (°C)"],
        range=[t["chart_temp"], t["chart_forecast"]],
    )

    chart = (
        alt.Chart(melted)
        .mark_line(strokeWidth=2.3)
        .encode(
            x=alt.X("timestamp:T", title="Time", axis=alt.Axis(format="%H:%M", labelOverlap=True)),
            y=alt.Y("Temp:Q", title="Temp (°C)"),
            color=alt.Color("Series:N", scale=scale, title=""),
            strokeDash=alt.condition(
                alt.datum.Series == "Forecast +60m (°C)",
                alt.value([5, 4]),
                alt.value([1, 0]),
            ),
            tooltip=[
                alt.Tooltip("timestamp:T", title="Time", format="%H:%M:%S"),
                alt.Tooltip("Series:N", title="Series"),
                alt.Tooltip("Temp:Q", title="°C", format=".2f"),
            ],
        )
        .properties(width="container", height=height)
        .interactive()
    )
    return _style_chart(chart, theme_mode)


def render_event_bar_chart(events: list, height: int = 230, theme_mode: str = "light"):
    if not events:
        return None
    t = get_theme(theme_mode)
    edf = pd.DataFrame(events)
    if edf.empty or "event_type" not in edf.columns:
        return None
    counts = edf.groupby("event_type").size().reset_index(name="Count").sort_values("Count", ascending=False).head(8)
    chart = (
        alt.Chart(counts)
        .mark_bar(color=t["chart_bar"], cornerRadiusEnd=6)
        .encode(
            x=alt.X("Count:Q", title="Events"),
            y=alt.Y("event_type:N", sort="-x", title=""),
            tooltip=[alt.Tooltip("event_type:N", title="Event"), alt.Tooltip("Count:Q", title="Count")],
        )
        .properties(width="container", height=height)
    )
    return _style_chart(chart, theme_mode)
