"""
GREENHOUSE OS — Dual-Theme CSS Architecture.
Supports Light Botanical Bento (default) & Dark GroCloud Pro across Desktop, Tablet, and Mobile.
"""

from .tokens import get_theme


def get_global_css(theme_mode: str = "light") -> str:
    t = get_theme(theme_mode)
    is_dark = t["mode"] == "dark"
    shadow_card = "0 4px 20px rgba(0, 0, 0, 0.28)" if is_dark else "0 2px 10px rgba(18, 35, 22, 0.04)"
    shadow_hero = "0 10px 26px rgba(16, 48, 22, 0.38)" if is_dark else "0 8px 24px rgba(63, 145, 21, 0.20)"
    input_bg = "#17221B" if is_dark else "#FFFFFF"
    header_bg = "rgba(11, 16, 13, 0.85)" if is_dark else "rgba(243, 246, 243, 0.88)"
    btn_sec_bg = "#1A271F" if is_dark else "#FFFFFF"

    return f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;600&family=Manrope:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@500;600;700;800&display=swap');

:root {{
    --gh-bg: {t['bg_app']};
    --gh-sidebar: {t['bg_sidebar']};
    --gh-card: {t['bg_card']};
    --gh-muted-bg: {t['bg_card_muted']};
    --gh-sage-bg: {t['bg_card_sage']};
    --gh-hero-accent: {t['bg_hero_accent']};
    --gh-hero-green: {t['bg_hero_green']};
    --gh-spotlight: {t['bg_spotlight']};
    --gh-spotlight-row: {t['spotlight_row_bg']};
    --gh-spotlight-row-border: {t['spotlight_row_border']};
    --gh-spotlight-text: {t['spotlight_text']};
    --gh-spotlight-sub: {t['spotlight_subtext']};
    --gh-border: {t['border']};
    --gh-border-strong: {t['border_strong']};
    --gh-text: {t['text_primary']};
    --gh-text-sec: {t['text_secondary']};
    --gh-text-muted: {t['text_muted']};
    --gh-accent: {t['accent']};
    --gh-accent-hover: {t['accent_hover']};
    --gh-accent-soft: {t['accent_soft']};
    --gh-accent-border: {t['accent_border']};
    --gh-nav-active-bg: {t['nav_active_bg']};
    --gh-nav-active-text: {t['nav_active_text']};
    --gh-nav-hover: {t['nav_hover_bg']};
    --gh-warn: {t['warn']};
    --gh-warn-bg: {t['warn_bg']};
    --gh-warn-border: {t['warn_border']};
    --gh-crit: {t['crit']};
    --gh-crit-bg: {t['crit_bg']};
    --gh-crit-border: {t['crit_border']};
    --gh-offline: {t['offline']};
    --gh-offline-bg: {t['offline_bg']};
    --gh-offline-border: {t['offline_border']};
    --gh-pending: {t['pending']};
    --gh-pending-bg: {t['pending_bg']};
    --gh-pending-border: {t['pending_border']};
}}

html, body, [class*="css"] {{
    font-family: 'Manrope', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif !important;
    color: var(--gh-text);
}}

.stApp {{
    background-color: var(--gh-bg) !important;
    color: var(--gh-text) !important;
}}

header[data-testid="stHeader"] {{
    background: {header_bg} !important;
    backdrop-filter: blur(8px);
    color: var(--gh-text) !important;
}}

/* Sidebar collapse/expand & header toolbar buttons (Light & Dark accessible, incl. Material Symbols spans) */
[data-testid="stSidebarCollapseButton"] button,
[data-testid="stSidebarHeader"] button,
[data-testid="stExpandSidebarButton"],
[data-testid="stExpandSidebarButton"] button,
[data-testid="collapsedControl"] button,
header[data-testid="stHeader"] button {{
    color: var(--gh-text) !important;
    background-color: var(--gh-muted-bg) !important;
    border: 1px solid var(--gh-border-strong) !important;
    border-radius: 10px !important;
    opacity: 1 !important;
}}

[data-testid="stSidebarCollapseButton"] button:hover,
[data-testid="stSidebarHeader"] button:hover,
[data-testid="stExpandSidebarButton"]:hover,
[data-testid="stExpandSidebarButton"] button:hover,
[data-testid="collapsedControl"] button:hover,
header[data-testid="stHeader"] button:hover {{
    background-color: var(--gh-accent-soft) !important;
    border-color: var(--gh-accent) !important;
    color: var(--gh-accent) !important;
}}

[data-testid="stSidebarCollapseButton"] *,
[data-testid="stSidebarHeader"] button *,
[data-testid="stExpandSidebarButton"] *,
[data-testid="collapsedControl"] button *,
header[data-testid="stHeader"] button *,
[data-testid="stIconMaterial"] {{
    color: var(--gh-text) !important;
}}

[data-testid="stSidebarCollapseButton"] svg,
[data-testid="stSidebarHeader"] svg,
[data-testid="stExpandSidebarButton"] svg,
[data-testid="collapsedControl"] svg,
header[data-testid="stHeader"] button svg {{
    color: var(--gh-text) !important;
    fill: var(--gh-text) !important;
}}

header[data-testid="stHeader"] [data-testid="stToolbarActionButton"] *,
header[data-testid="stHeader"] .stAppDeployButton * {{
    color: var(--gh-text) !important;
}}

.main .block-container {{
    max-width: 1440px;
    padding: 3.1rem 2rem 3.25rem 2rem;
}}

/* ================= SIDEBAR NAVIGATION ================= */
section[data-testid="stSidebar"] {{
    background-color: var(--gh-sidebar) !important;
    border-right: 1px solid var(--gh-border) !important;
}}

section[data-testid="stSidebar"] .block-container {{
    padding-top: 1.25rem;
    padding-bottom: 1.5rem;
}}

section[data-testid="stSidebar"] .stButton > button {{
    justify-content: flex-start !important;
    text-align: left !important;
    background: transparent !important;
    border: 1px solid transparent !important;
    border-radius: 12px !important;
    color: var(--gh-text-sec) !important;
    font-weight: 600 !important;
    padding: 0.62rem 0.9rem !important;
    min-height: 44px !important;
    transition: background-color 0.15s ease, color 0.15s ease, border-color 0.15s ease;
}}

section[data-testid="stSidebar"] .stButton > button p,
section[data-testid="stSidebar"] .stButton > button span {{
    color: var(--gh-text-sec) !important;
}}

section[data-testid="stSidebar"] .stButton > button:hover {{
    background: var(--gh-nav-hover) !important;
    color: var(--gh-text) !important;
    border-color: var(--gh-border) !important;
}}

section[data-testid="stSidebar"] .stButton > button:hover p {{
    color: var(--gh-text) !important;
}}

section[data-testid="stSidebar"] .stButton > button[kind="primary"],
section[data-testid="stSidebar"] .stButton > button[data-testid="stBaseButton-primary"] {{
    background: var(--gh-nav-active-bg) !important;
    color: var(--gh-nav-active-text) !important;
    border-color: transparent !important;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.14);
}}

section[data-testid="stSidebar"] .stButton > button[kind="primary"] p,
section[data-testid="stSidebar"] .stButton > button[kind="primary"] span,
section[data-testid="stSidebar"] .stButton > button[data-testid="stBaseButton-primary"] p,
section[data-testid="stSidebar"] .stButton > button[data-testid="stBaseButton-primary"] span {{
    color: var(--gh-nav-active-text) !important;
    font-weight: 700 !important;
}}

/* ================= TYPOGRAPHY ================= */
h1, h2, h3, h4, h5 {{
    font-family: 'Plus Jakarta Sans', 'Manrope', sans-serif !important;
    color: var(--gh-text) !important;
    letter-spacing: -0.02em;
}}

.gh-eyebrow {{
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: var(--gh-accent);
    margin-bottom: 0.25rem;
}}

.gh-page-title {{
    font-family: 'Plus Jakarta Sans', sans-serif !important;
    font-size: 1.68rem;
    font-weight: 800;
    line-height: 1.16;
    color: var(--gh-text);
    margin: 0 0 0.2rem 0;
}}

.gh-page-sub {{
    font-size: 0.88rem;
    color: var(--gh-text-sec);
    margin: 0;
}}

.gh-mono {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.77rem;
}}

/* ================= TOP HEADER BAR ================= */
.gh-topbar {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 1rem;
    flex-wrap: wrap;
    background: var(--gh-card);
    border: 1px solid var(--gh-border);
    border-radius: 18px;
    padding: 1rem 1.35rem;
    margin-bottom: 1rem;
    box-shadow: {shadow_card};
}}

.gh-header-chips {{
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
}}

.gh-chip {{
    display: inline-flex;
    align-items: center;
    gap: 0.42rem;
    padding: 0.42rem 0.78rem;
    border-radius: 999px;
    background: var(--gh-muted-bg);
    border: 1px solid var(--gh-border);
    color: var(--gh-text);
    font-size: 0.78rem;
    font-weight: 600;
    max-width: 100%;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}}

.gh-alert-count {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 19px;
    height: 19px;
    padding: 0 5px;
    border-radius: 999px;
    background: var(--gh-crit);
    color: #FFFFFF;
    font-size: 0.68rem;
    font-weight: 700;
}}

/* ================= BENTO SURFACES ================= */
.gh-card {{
    background: var(--gh-card);
    border: 1px solid var(--gh-border);
    border-radius: 18px;
    padding: 1.2rem 1.35rem;
    box-shadow: {shadow_card};
    margin-bottom: 0.9rem;
}}

.gh-card-accent {{
    background: var(--gh-hero-accent);
    border: 1px solid var(--gh-border);
    border-radius: 20px;
    padding: 1.35rem 1.5rem;
    box-shadow: {shadow_card};
    margin-bottom: 0.9rem;
}}

.gh-card-muted {{
    background: var(--gh-muted-bg);
    border: 1px solid var(--gh-border);
    border-radius: 14px;
    padding: 0.85rem 1.05rem;
    margin-bottom: 0.7rem;
}}

.gh-sage-panel {{
    background: var(--gh-sage-bg);
    border: 1px solid var(--gh-border);
    border-radius: 18px;
    padding: 1.15rem 1.25rem;
    margin-bottom: 0.9rem;
}}

.gh-hero-bento {{
    background: var(--gh-hero-accent);
    border: 1px solid var(--gh-border);
    border-radius: 20px;
    padding: 1.3rem 1.45rem;
    box-shadow: {shadow_card};
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 1.25rem;
    flex-wrap: wrap;
    margin-bottom: 0.95rem;
}}

.gh-hero-temp {{
    font-family: 'Plus Jakarta Sans', sans-serif;
    font-size: 3rem;
    font-weight: 800;
    line-height: 1;
    color: var(--gh-text);
    font-variant-numeric: tabular-nums;
    letter-spacing: -0.04em;
    margin: 0.35rem 0;
    white-space: nowrap;
}}

.gh-kpi-hero-green {{
    background: var(--gh-hero-green);
    border: 1px solid transparent;
    border-radius: 18px;
    padding: 1rem 1.05rem;
    color: #FFFFFF;
    box-shadow: {shadow_hero};
    height: 100%;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
}}

.gh-kpi-bento {{
    background: var(--gh-card);
    border: 1px solid var(--gh-border);
    border-radius: 18px;
    padding: 0.92rem 0.92rem;
    box-shadow: {shadow_card};
    height: 100%;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    overflow: hidden;
}}

.gh-kpi-head {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.28rem;
    margin-bottom: 0.42rem;
    min-width: 0;
}}

.gh-kpi-title-wrap {{
    display: flex;
    align-items: center;
    gap: 0.32rem;
    font-size: 0.75rem;
    font-weight: 700;
    color: var(--gh-text-sec);
    white-space: nowrap;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
}}

.gh-kpi-arrow {{
    width: 21px;
    height: 21px;
    border-radius: 50%;
    flex-shrink: 0;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    background: var(--gh-muted-bg);
    border: 1px solid var(--gh-border);
    color: var(--gh-text-sec);
}}

.gh-kpi-hero-val {{
    font-family: 'Plus Jakarta Sans', sans-serif;
    font-size: clamp(1.5rem, 1.85vw, 1.95rem);
    font-weight: 800;
    line-height: 1.08;
    color: var(--gh-text);
    font-variant-numeric: tabular-nums;
    letter-spacing: -0.03em;
    white-space: nowrap;
}}

.gh-kpi-val {{
    font-family: 'Plus Jakarta Sans', sans-serif;
    font-size: clamp(1.22rem, 1.5vw, 1.52rem);
    font-weight: 800;
    line-height: 1.12;
    color: var(--gh-text);
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
}}

.gh-kpi-unit {{
    font-size: 0.78rem;
    font-weight: 600;
    color: var(--gh-text-muted);
    margin-left: 0.18rem;
    white-space: nowrap;
}}

.gh-kpi-label {{
    font-size: 0.72rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.07em;
    color: var(--gh-text-muted);
    margin-bottom: 0.25rem;
}}

.gh-kpi-meta {{
    font-size: 0.76rem;
    color: var(--gh-text-sec);
    margin-top: 0.35rem;
    line-height: 1.35;
}}

/* Spotlight Alert Panel */
.gh-alert-spotlight {{
    background: var(--gh-spotlight);
    border: 1px solid var(--gh-accent-border);
    border-radius: 20px;
    padding: 1.15rem 1.2rem;
    color: var(--gh-spotlight-text);
    box-shadow: {shadow_hero};
    margin-bottom: 0.9rem;
}}

.gh-alert-row {{
    background: var(--gh-spotlight-row);
    border: 1px solid var(--gh-spotlight-row-border);
    border-radius: 14px;
    padding: 0.65rem 0.8rem;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.6rem;
    margin-top: 0.55rem;
}}

.gh-alert-icon-circle {{
    width: 30px;
    height: 30px;
    border-radius: 50%;
    background: rgba(255, 255, 255, 0.22);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}}

/* Device Status Rows */
.gh-device-row {{
    background: var(--gh-muted-bg);
    border: 1px solid var(--gh-border);
    border-radius: 13px;
    padding: 0.62rem 0.82rem;
    margin-bottom: 0.5rem;
}}

.gh-dot {{
    width: 8px;
    height: 8px;
    border-radius: 50%;
    display: inline-block;
    flex-shrink: 0;
}}
.gh-dot-online {{ background: #22C55E; box-shadow: 0 0 0 3px rgba(34, 197, 94, 0.18); }}
.gh-dot-warn {{ background: #F59E0B; box-shadow: 0 0 0 3px rgba(245, 158, 11, 0.18); }}
.gh-dot-off {{ background: #94A3B8; }}

/* Schedule Day Strip */
.gh-day-strip {{
    display: grid;
    grid-template-columns: repeat(7, 1fr);
    gap: 0.3rem;
    margin: 0.65rem 0 0.85rem 0;
}}

.gh-day-pill {{
    text-align: center;
    font-size: 0.7rem;
    font-weight: 700;
    padding: 0.35rem 0.2rem;
    border-radius: 999px;
    color: var(--gh-text-sec);
    background: var(--gh-card);
    border: 1px solid var(--gh-border);
}}

.gh-day-pill-active {{
    background: var(--gh-accent);
    color: #FFFFFF;
    border-color: transparent;
}}

/* Fleet Summary Footer Bar — 6 columns on desktop, zero orphans */
.gh-fleet-bar {{
    background: var(--gh-card);
    border: 1px solid var(--gh-border);
    border-radius: 16px;
    padding: 0.85rem 1.15rem;
    margin-top: 0.9rem;
    display: grid;
    grid-template-columns: repeat(6, minmax(0, 1fr));
    gap: 0.75rem;
    box-shadow: {shadow_card};
}}

.gh-fleet-cell {{
    display: flex;
    align-items: center;
    gap: 0.55rem;
    min-width: 0;
}}

/* Visual Crop Profile Cards */
.gh-crop-card {{
    background: var(--gh-card);
    border: 1px solid var(--gh-border);
    border-radius: 16px;
    padding: 0.8rem 0.85rem;
    display: flex;
    align-items: center;
    gap: 0.65rem;
    margin-bottom: 0.55rem;
}}

.gh-crop-card-active {{
    border-color: var(--gh-accent);
    background: var(--gh-accent-soft);
}}

/* Dual-theme clean HTML table (eliminates white dataframe canvas in Dark Mode) */
.gh-table-wrap {{
    width: 100%;
    overflow-x: auto;
    border: 1px solid var(--gh-border);
    border-radius: 14px;
    background: var(--gh-card);
}}

.gh-table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 0.81rem;
    font-variant-numeric: tabular-nums;
}}

.gh-table th {{
    text-align: left;
    padding: 0.62rem 0.8rem;
    background: var(--gh-muted-bg);
    color: var(--gh-text-sec);
    font-weight: 700;
    font-size: 0.74rem;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    border-bottom: 1px solid var(--gh-border);
    white-space: nowrap;
}}

.gh-table td {{
    padding: 0.56rem 0.8rem;
    color: var(--gh-text);
    border-bottom: 1px solid var(--gh-border);
}}

.gh-table tr:last-child td {{
    border-bottom: none;
}}

/* Status Pills */
.gh-pill {{
    display: inline-flex;
    align-items: center;
    gap: 0.36rem;
    padding: 0.22rem 0.64rem;
    border-radius: 999px;
    font-size: 0.74rem;
    font-weight: 700;
    letter-spacing: 0.01em;
    border: 1px solid transparent;
    white-space: nowrap;
}}

.gh-pill-dot {{
    width: 6px;
    height: 6px;
    border-radius: 50%;
    display: inline-block;
}}

.gh-pill-optimal {{
    background: var(--gh-accent-soft);
    color: var(--gh-accent);
    border-color: var(--gh-accent-border);
}}
.gh-pill-optimal .gh-pill-dot {{ background: var(--gh-accent); }}

.gh-pill-warning {{
    background: var(--gh-warn-bg);
    color: var(--gh-warn);
    border-color: var(--gh-warn-border);
}}
.gh-pill-warning .gh-pill-dot {{ background: var(--gh-warn); }}

.gh-pill-critical {{
    background: var(--gh-crit-bg);
    color: var(--gh-crit);
    border-color: var(--gh-crit-border);
}}
.gh-pill-critical .gh-pill-dot {{ background: var(--gh-crit); }}

.gh-pill-offline {{
    background: var(--gh-offline-bg);
    color: var(--gh-offline);
    border-color: var(--gh-offline-border);
}}
.gh-pill-offline .gh-pill-dot {{ background: var(--gh-offline); }}

.gh-pill-pending {{
    background: var(--gh-pending-bg);
    color: var(--gh-pending);
    border-color: var(--gh-pending-border);
}}
.gh-pill-pending .gh-pill-dot {{ background: var(--gh-pending); }}

/* Demo Banner */
.gh-demo-banner {{
    background: var(--gh-warn-bg);
    border: 1px solid var(--gh-warn-border);
    border-left: 4px solid var(--gh-warn);
    border-radius: 12px;
    padding: 0.7rem 1rem;
    margin-bottom: 0.95rem;
    font-size: 0.84rem;
    color: var(--gh-text);
}}

/* ================= STREAMLIT NATIVE OVERRIDES (LIGHT & DARK SAFE) ================= */
[data-testid="stVerticalBlockBorderWrapper"] {{
    background: var(--gh-card) !important;
    border: 1px solid var(--gh-border) !important;
    border-radius: 18px !important;
    box-shadow: {shadow_card};
}}

[data-testid="stMetric"] {{
    background: var(--gh-card) !important;
    border: 1px solid var(--gh-border) !important;
    border-radius: 16px !important;
    padding: 0.9rem 1rem !important;
    box-shadow: {shadow_card};
}}

[data-testid="stMetricLabel"],
[data-testid="stMetricLabel"] p {{
    font-size: 0.73rem !important;
    font-weight: 700 !important;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--gh-text-muted) !important;
}}

[data-testid="stMetricValue"] {{
    font-family: 'Plus Jakarta Sans', sans-serif !important;
    font-variant-numeric: tabular-nums;
    color: var(--gh-text) !important;
    font-weight: 800 !important;
    font-size: 1.48rem !important;
}}

/* Scope text color WITHOUT overriding button label colors */
.stMarkdown p,
.stMarkdown li,
[data-testid="stWidgetLabel"] p,
.stRadio label p,
.stCheckbox label p,
.stToggle label p {{
    color: var(--gh-text) !important;
}}

code,
.stMarkdown code {{
    background-color: var(--gh-muted-bg) !important;
    color: var(--gh-accent) !important;
    border: 1px solid var(--gh-border);
    border-radius: 6px;
    padding: 0.1rem 0.36rem;
    font-family: 'JetBrains Mono', monospace !important;
    font-size: 0.8em;
}}

.stCaption, [data-testid="stCaptionContainer"] p {{
    color: var(--gh-text-sec) !important;
}}

/* Help (?) Tooltip Icons in Light & Dark Mode */
[data-testid="stTooltipHoverTarget"] svg,
[data-testid="stTooltipIcon"] svg {{
    color: var(--gh-text-sec) !important;
    stroke: var(--gh-text-sec) !important;
}}

/* Inputs, Placeholders, Password Toggle & Selectboxes */
[data-testid="stTextInput"] > div > div,
[data-testid="stNumberInput"] > div > div {{
    background-color: {input_bg} !important;
    border-color: var(--gh-border-strong) !important;
    border-radius: 11px !important;
}}

[data-testid="stTextInput"] input,
[data-testid="stNumberInput"] input {{
    background-color: {input_bg} !important;
    color: var(--gh-text) !important;
}}

[data-testid="stTextInput"] input::placeholder {{
    color: var(--gh-text-muted) !important;
    opacity: 0.9 !important;
}}

[data-testid="stTextInput"] button,
[data-testid="stNumberInput"] button {{
    background: transparent !important;
    border: none !important;
    color: var(--gh-text) !important;
}}

[data-testid="stNumberInput"] button svg,
[data-testid="stTextInput"] button svg {{
    fill: var(--gh-text) !important;
    color: var(--gh-text) !important;
}}

[data-testid="stSelectbox"] div[data-baseweb="select"],
div[data-baseweb="select"] {{
    background-color: {input_bg} !important;
    border: 1px solid var(--gh-border-strong) !important;
    border-radius: 11px !important;
}}

[data-testid="stSelectbox"] div[data-baseweb="select"] > div,
div[data-baseweb="select"] > div,
div[data-baseweb="select"] > div > div {{
    background-color: {input_bg} !important;
    border-color: transparent !important;
    color: var(--gh-text) !important;
}}

[data-baseweb="popover"] [role="listbox"],
[data-baseweb="menu"] {{
    background-color: {input_bg} !important;
    color: var(--gh-text) !important;
    border: 1px solid var(--gh-border-strong) !important;
}}

[data-baseweb="menu"] li,
[data-baseweb="menu"] li span {{
    color: var(--gh-text) !important;
}}

[data-testid="stSelectbox"] [data-baseweb="select"] span,
[data-testid="stSelectbox"] [data-baseweb="select"] div,
[data-testid="stSelectbox"] [data-baseweb="select"] svg {{
    color: var(--gh-text) !important;
    fill: var(--gh-text) !important;
}}

/* Expanders & Alerts */
[data-testid="stExpander"] {{
    background: var(--gh-card) !important;
    border: 1px solid var(--gh-border) !important;
    border-radius: 16px !important;
}}

/* Accessible buttons & >= 44px touch targets */
.stButton > button,
[data-testid="stFormSubmitButton"] > button,
[data-testid="stDownloadButton"] > button {{
    min-height: 44px;
    border-radius: 12px;
    font-weight: 600;
    background-color: {btn_sec_bg} !important;
    color: var(--gh-text) !important;
    border: 1px solid var(--gh-border-strong) !important;
    transition: background-color 0.15s ease, border-color 0.15s ease;
}}

.stButton > button p,
[data-testid="stFormSubmitButton"] > button p,
[data-testid="stDownloadButton"] > button p {{
    color: var(--gh-text) !important;
}}

.stButton > button:hover,
[data-testid="stDownloadButton"] > button:hover {{
    border-color: var(--gh-accent) !important;
    background-color: var(--gh-muted-bg) !important;
}}

.stButton > button[kind="primary"],
.stButton > button[data-testid="stBaseButton-primary"],
[data-testid="stFormSubmitButton"] > button[kind="primary"],
[data-testid="stFormSubmitButton"] > button[data-testid="stBaseButton-primaryFormSubmit"] {{
    background: var(--gh-hero-green) !important;
    border-color: transparent !important;
    color: #FFFFFF !important;
}}

.stButton > button[kind="primary"] p,
.stButton > button[kind="primary"] span,
.stButton > button[data-testid="stBaseButton-primary"] p,
.stButton > button[data-testid="stBaseButton-primary"] span,
[data-testid="stFormSubmitButton"] > button[kind="primary"] p,
[data-testid="stFormSubmitButton"] > button[kind="primary"] span,
[data-testid="stFormSubmitButton"] > button[data-testid="stBaseButton-primaryFormSubmit"] p,
[data-testid="stFormSubmitButton"] > button[data-testid="stBaseButton-primaryFormSubmit"] span {{
    color: #FFFFFF !important;
    font-weight: 700 !important;
}}

.stButton > button[kind="primary"]:hover,
.stButton > button[data-testid="stBaseButton-primary"]:hover,
[data-testid="stFormSubmitButton"] > button[kind="primary"]:hover,
[data-testid="stFormSubmitButton"] > button[data-testid="stBaseButton-primaryFormSubmit"]:hover {{
    filter: brightness(1.07);
}}

.stButton > button:focus-visible,
[role="switch"]:focus-visible,
input:focus-visible,
select:focus-visible {{
    outline: 2px solid var(--gh-accent) !important;
    outline-offset: 2px !important;
}}

[data-testid="stCheckbox"] label,
[data-testid="stToggle"] label {{
    min-height: 44px;
    display: flex;
    align-items: center;
}}

/* Hide compact Tablet/Mobile navigation bar on Desktop (>=1024px) */
@media (min-width: 1024px) {{
    .st-key-compact_nav_box {{
        display: none !important;
    }}
}}

/* ================= TABLET BREAKPOINT (640px - 1023px) ================= */
@media (max-width: 1023px) {{
    .main .block-container {{
        padding: 3.35rem 1.2rem 3rem 1.2rem;
    }}
    .gh-fleet-bar {{
        grid-template-columns: repeat(3, minmax(0, 1fr));
    }}
    .st-key-compact_nav_box {{
        display: block !important;
        background: var(--gh-card);
        border: 1px solid var(--gh-border);
        border-radius: 16px;
        padding: 0.75rem 0.9rem;
        margin-bottom: 1rem;
    }}
    [data-testid="stHorizontalBlock"] {{
        flex-wrap: wrap !important;
        gap: 0.75rem !important;
    }}
    [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{
        flex: 1 1 calc(50% - 0.5rem) !important;
        min-width: calc(50% - 0.5rem) !important;
    }}
}}

/* ================= MOBILE BREAKPOINT (< 640px) ================= */
@media (max-width: 639px) {{
    .main .block-container {{
        padding: 3.2rem 0.85rem 3.8rem 0.85rem;
    }}
    .gh-fleet-bar {{
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }}
    .gh-page-title {{
        font-size: 1.35rem;
    }}
    .gh-hero-temp {{
        font-size: 2.35rem;
    }}
    .gh-kpi-hero-val {{
        font-size: 1.65rem;
    }}
    .gh-kpi-val {{
        font-size: 1.3rem;
    }}
    [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{
        flex: 1 1 100% !important;
        min-width: 100% !important;
    }}
    .st-key-conn_strip .gh-card-muted {{
        display: flex !important;
        justify-content: space-between !important;
        align-items: center !important;
        padding: 0.55rem 0.85rem !important;
        margin-bottom: 0.2rem !important;
    }}
    .st-key-conn_strip .gh-kpi-label {{
        margin-bottom: 0 !important;
    }}
}}
</style>
"""
