"""
GREENHOUSE OS — Altair Chart Library tuned to Scandinavian Organic palette.
"""

import altair as alt
import pandas as pd
from .tokens import COLORS


def _style_chart(chart: alt.Chart) -> alt.Chart:
    return (
        chart.configure_view(stroke=COLORS["border_subtle"], strokeWidth=1, fill=COLORS["surface_card"])
        .configure_axis(
            gridColor="#E9E2D2",
            gridOpacity=0.8,
            domainColor=COLORS["border_subtle"],
            tickColor=COLORS["border_subtle"],
            labelColor=COLORS["muted_slate"],
            titleColor=COLORS["charcoal"],
            labelFont="Manrope, sans-serif",
            titleFont="DM Sans, sans-serif",
            labelFontSize=11,
            titleFontSize=11,
            titleFontWeight=600,
        )
        .configure_legend(
            labelColor=COLORS["charcoal"],
            titleColor=COLORS["muted_slate"],
            labelFont="Manrope, sans-serif",
            orient="top",
            direction="horizontal",
        )
    )


def render_climate_chart(df: pd.DataFrame, height: int = 290):
    if df is None or df.empty:
        return None
    melted = df[["timestamp", "temperature", "humidity"]].rename(
        columns={"temperature": "Temperature (°C)", "humidity": "Humidity (%)"}
    ).melt(id_vars=["timestamp"], var_name="Metric", value_name="Value")

    color_scale = alt.Scale(
        domain=["Temperature (°C)", "Humidity (%)"],
        range=[COLORS["forest_green"], COLORS["sage_green"]],
    )

    chart = (
        alt.Chart(melted)
        .mark_line(strokeWidth=2.2, interpolate="monotone")
        .encode(
            x=alt.X("timestamp:T", title="Time", axis=alt.Axis(format="%H:%M")),
            y=alt.Y("Value:Q", title="Reading"),
            color=alt.Color("Metric:N", scale=color_scale, title=""),
            tooltip=[
                alt.Tooltip("timestamp:T", title="Time", format="%Y-%m-%d %H:%M:%S"),
                alt.Tooltip("Metric:N", title="Parameter"),
                alt.Tooltip("Value:Q", title="Value", format=".2f"),
            ],
        )
        .properties(height=height)
        .interactive()
    )
    return _style_chart(chart)


def render_vpd_chart(df: pd.DataFrame, vpd_low: float = 0.45, vpd_high: float = 1.80, height: int = 260):
    if df is None or df.empty:
        return None
    base_df = df[["timestamp", "vpd"]].copy()
    base_df["band_low"] = float(vpd_low)
    base_df["band_high"] = float(vpd_high)

    band = (
        alt.Chart(base_df)
        .mark_area(color=COLORS["soft_green"], opacity=0.65)
        .encode(
            x=alt.X("timestamp:T", title="Time", axis=alt.Axis(format="%H:%M")),
            y=alt.Y("band_low:Q", title="VPD (kPa)"),
            y2="band_high:Q",
        )
    )

    line = (
        alt.Chart(base_df)
        .mark_line(color=COLORS["forest_green"], strokeWidth=2.3, interpolate="monotone")
        .encode(
            x="timestamp:T",
            y="vpd:Q",
            tooltip=[
                alt.Tooltip("timestamp:T", title="Time", format="%Y-%m-%d %H:%M:%S"),
                alt.Tooltip("vpd:Q", title="VPD (kPa)", format=".3f"),
            ],
        )
    )

    return _style_chart((band + line).properties(height=height)).interactive()


def render_metric_chart(df: pd.DataFrame, column: str, title: str, min_opt=None, max_opt=None, height: int = 230):
    if df is None or df.empty or column not in df.columns:
        return None
    sub = df[["timestamp", column]].dropna().copy()
    if sub.empty:
        return None

    layers = []
    if min_opt is not None and max_opt is not None:
        sub["_low"] = float(min_opt)
        sub["_high"] = float(max_opt)
        layers.append(
            alt.Chart(sub)
            .mark_area(color=COLORS["soft_green"], opacity=0.55)
            .encode(x=alt.X("timestamp:T", title="Time"), y="_low:Q", y2="_high:Q")
        )

    layers.append(
        alt.Chart(sub)
        .mark_line(color=COLORS["forest_green"], strokeWidth=2.2, interpolate="monotone")
        .encode(
            x=alt.X("timestamp:T", title="Time", axis=alt.Axis(format="%H:%M")),
            y=alt.Y(f"{column}:Q", title=title),
            tooltip=[
                alt.Tooltip("timestamp:T", title="Time", format="%Y-%m-%d %H:%M:%S"),
                alt.Tooltip(f"{column}:Q", title=title, format=".2f"),
            ],
        )
    )

    return _style_chart(alt.layer(*layers).properties(height=height)).interactive()


def render_forecast_chart(df: pd.DataFrame, height: int = 260):
    if df is None or df.empty or "predicted_temp_60m" not in df.columns:
        return None
    melted = df[["timestamp", "temperature", "predicted_temp_60m"]].rename(
        columns={"temperature": "Measured Temp (°C)", "predicted_temp_60m": "Projected +60m (°C)"}
    ).melt(id_vars=["timestamp"], var_name="Series", value_name="Temp")

    scale = alt.Scale(
        domain=["Measured Temp (°C)", "Projected +60m (°C)"],
        range=[COLORS["forest_green"], COLORS["warning_amber"]],
    )

    chart = (
        alt.Chart(melted)
        .mark_line(strokeWidth=2.2)
        .encode(
            x=alt.X("timestamp:T", title="Time", axis=alt.Axis(format="%H:%M")),
            y=alt.Y("Temp:Q", title="Temperature (°C)"),
            color=alt.Color("Series:N", scale=scale, title=""),
            strokeDash=alt.condition(
                alt.datum.Series == "Projected +60m (°C)",
                alt.value([5, 4]),
                alt.value([1, 0]),
            ),
            tooltip=[
                alt.Tooltip("timestamp:T", title="Time", format="%H:%M:%S"),
                alt.Tooltip("Series:N", title="Series"),
                alt.Tooltip("Temp:Q", title="°C", format=".2f"),
            ],
        )
        .properties(height=height)
        .interactive()
    )
    return _style_chart(chart)


def render_event_bar_chart(events: list, height: int = 230):
    if not events:
        return None
    edf = pd.DataFrame(events)
    if edf.empty or "event_type" not in edf.columns:
        return None
    counts = edf.groupby("event_type").size().reset_index(name="Count").sort_values("Count", ascending=False).head(8)
    chart = (
        alt.Chart(counts)
        .mark_bar(color=COLORS["sage_green"], cornerRadiusEnd=4)
        .encode(
            x=alt.X("Count:Q", title="Events"),
            y=alt.Y("event_type:N", sort="-x", title=""),
            tooltip=[alt.Tooltip("event_type:N", title="Event"), alt.Tooltip("Count:Q", title="Count")],
        )
        .properties(height=height)
    )
    return _style_chart(chart)
