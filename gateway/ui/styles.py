"""
GREENHOUSE OS — Scandinavian Minimalism CSS Architecture.
Supports Desktop (>=1024px), Tablet (640px-1023px), and Mobile (<640px) breakpoints.
"""

from .tokens import COLORS


def get_global_css() -> str:
    c = COLORS
    return f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:opsz,wght@9..40,400;9..40,500;9..40,600;9..40,700&family=Manrope:wght@400;500;600;700&display=swap');

:root {{
    --gh-forest: {c['forest_green']};
    --gh-forest-hover: {c['forest_hover']};
    --gh-sage: {c['sage_green']};
    --gh-soft-green: {c['soft_green']};
    --gh-ivory: {c['warm_ivory']};
    --gh-card: {c['surface_card']};
    --gh-beige: {c['natural_beige']};
    --gh-border: {c['border_subtle']};
    --gh-charcoal: {c['charcoal']};
    --gh-muted: {c['muted_slate']};
    --gh-warn: {c['warning_amber']};
    --gh-warn-bg: {c['warning_bg']};
    --gh-crit: {c['critical_red']};
    --gh-crit-bg: {c['critical_bg']};
}}

html, body, [class*="css"] {{
    font-family: 'Manrope', 'DM Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif !important;
    color: var(--gh-charcoal);
}}

.stApp {{
    background-color: var(--gh-ivory);
    color: var(--gh-charcoal);
}}

/* Generous Scandinavian spacing + clearance below Streamlit top toolbar */
.main .block-container {{
    max-width: 1380px;
    padding: 3.4rem 2.25rem 3.5rem 2.25rem;
}}

/* Sidebar Architecture */
section[data-testid="stSidebar"] {{
    background-color: var(--gh-beige);
    border-right: 1px solid var(--gh-border);
}}

section[data-testid="stSidebar"] .block-container {{
    padding-top: 1.5rem;
    padding-bottom: 1.5rem;
}}

/* Typography scale */
h1, h2, h3, h4 {{
    font-family: 'DM Sans', 'Manrope', sans-serif !important;
    color: var(--gh-forest) !important;
    letter-spacing: -0.02em;
}}

.gh-eyebrow {{
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: var(--gh-sage);
    margin-bottom: 0.25rem;
}}

.gh-page-title {{
    font-size: 1.85rem;
    font-weight: 700;
    line-height: 1.18;
    color: var(--gh-forest);
    margin: 0 0 0.25rem 0;
}}

.gh-page-sub {{
    font-size: 0.92rem;
    color: var(--gh-muted);
    margin: 0;
}}

/* Architectural cards — subtle borders, crisp restraint */
.gh-card {{
    background: var(--gh-card);
    border: 1px solid var(--gh-border);
    border-radius: 10px;
    padding: 1.25rem 1.35rem;
    box-shadow: 0 1px 2px rgba(38, 63, 50, 0.03);
    margin-bottom: 0.85rem;
}}

.gh-card-accent {{
    background: linear-gradient(135deg, #FAF8F2 0%, #EFECE0 100%);
    border: 1px solid var(--gh-border);
    border-left: 3px solid var(--gh-forest);
    border-radius: 10px;
    padding: 1.35rem 1.5rem;
    margin-bottom: 1rem;
}}

.gh-card-muted {{
    background: #F1EDE0;
    border: 1px solid var(--gh-border);
    border-radius: 10px;
    padding: 1rem 1.2rem;
    margin-bottom: 0.85rem;
}}

/* Tabular numerical hierarchy */
.gh-num {{
    font-variant-numeric: tabular-nums;
    font-feature-settings: "tnum" 1;
}}

.gh-kpi-hero-val {{
    font-size: 2.6rem;
    font-weight: 700;
    line-height: 1.05;
    color: var(--gh-forest);
    font-variant-numeric: tabular-nums;
    letter-spacing: -0.03em;
}}

.gh-kpi-val {{
    font-size: 1.65rem;
    font-weight: 700;
    line-height: 1.15;
    color: var(--gh-charcoal);
    font-variant-numeric: tabular-nums;
}}

.gh-kpi-unit {{
    font-size: 0.88rem;
    font-weight: 500;
    color: var(--gh-muted);
    margin-left: 0.2rem;
}}

.gh-kpi-label {{
    font-size: 0.78rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--gh-muted);
    margin-bottom: 0.35rem;
}}

.gh-kpi-meta {{
    font-size: 0.8rem;
    color: var(--gh-muted);
    margin-top: 0.35rem;
}}

/* Status Pills — Restrained Organic Semantics */
.gh-pill {{
    display: inline-flex;
    align-items: center;
    gap: 0.38rem;
    padding: 0.22rem 0.65rem;
    border-radius: 999px;
    font-size: 0.75rem;
    font-weight: 600;
    letter-spacing: 0.02em;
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
    background: var(--gh-soft-green);
    color: var(--gh-forest);
    border-color: #C3D5BE;
}}
.gh-pill-optimal .gh-pill-dot {{ background: var(--gh-forest); }}

.gh-pill-warning {{
    background: var(--gh-warn-bg);
    color: var(--gh-warn);
    border-color: #E7CCA8;
}}
.gh-pill-warning .gh-pill-dot {{ background: var(--gh-warn); }}

.gh-pill-critical {{
    background: var(--gh-crit-bg);
    color: var(--gh-crit);
    border-color: #E3BDBE;
}}
.gh-pill-critical .gh-pill-dot {{ background: var(--gh-crit); }}

.gh-pill-offline {{
    background: #ECE8DD;
    color: #656C66;
    border-color: #D7D1C3;
}}
.gh-pill-offline .gh-pill-dot {{ background: #8A918B; }}

.gh-pill-pending {{
    background: #EFE7D6;
    color: #7A5C29;
    border-color: #DED0B3;
}}
.gh-pill-pending .gh-pill-dot {{ background: #B86B2B; }}

/* Styled Streamlit containers with border=True */
[data-testid="stVerticalBlockBorderWrapper"] {{
    background: var(--gh-card);
    border: 1px solid var(--gh-border) !important;
    border-radius: 10px !important;
    box-shadow: 0 1px 2px rgba(38, 63, 50, 0.03);
}}

/* Streamlit metric polish */
[data-testid="stMetric"] {{
    background: var(--gh-card);
    border: 1px solid var(--gh-border);
    border-radius: 10px;
    padding: 0.85rem 1rem;
}}
[data-testid="stMetricLabel"] {{
    font-size: 0.78rem !important;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--gh-muted) !important;
}}
[data-testid="stMetricValue"] {{
    font-variant-numeric: tabular-nums;
    color: var(--gh-charcoal) !important;
    font-weight: 700 !important;
}}

/* Accessible buttons & >= 44px touch targets across standard, form-submit, and download buttons */
.stButton > button,
[data-testid="stFormSubmitButton"] > button,
[data-testid="stDownloadButton"] > button {{
    min-height: 46px;
    border-radius: 8px;
    font-weight: 600;
    border: 1px solid var(--gh-border);
    transition: background-color 0.15s ease, border-color 0.15s ease;
}}

.stButton > button[kind="primary"],
[data-testid="stFormSubmitButton"] > button[kind="primary"] {{
    background-color: var(--gh-forest);
    border-color: var(--gh-forest);
    color: var(--gh-ivory);
}}

.stButton > button[kind="primary"]:hover,
[data-testid="stFormSubmitButton"] > button[kind="primary"]:hover {{
    background-color: var(--gh-forest-hover);
    border-color: var(--gh-forest-hover);
}}

.stButton > button:focus-visible,
[role="switch"]:focus-visible,
input:focus-visible,
select:focus-visible {{
    outline: 2px solid var(--gh-forest) !important;
    outline-offset: 2px !important;
}}

/* Sidebar navigation buttons styling */
section[data-testid="stSidebar"] .stButton > button {{
    justify-content: flex-start;
    text-align: left;
    background: transparent;
    border: 1px solid transparent;
    color: var(--gh-charcoal);
    padding: 0.55rem 0.85rem;
    min-height: 44px;
}}

section[data-testid="stSidebar"] .stButton > button:hover {{
    background: rgba(38, 63, 50, 0.07);
    border-color: rgba(38, 63, 50, 0.12);
}}

section[data-testid="stSidebar"] .stButton > button[kind="primary"] {{
    background: var(--gh-forest);
    color: var(--gh-ivory);
    border-color: var(--gh-forest);
}}

/* Toggle touch ergonomics */
[data-testid="stCheckbox"] label,
[data-testid="stToggle"] label {{
    min-height: 44px;
    display: flex;
    align-items: center;
}}

/* Demo Banner */
.gh-demo-banner {{
    background: var(--gh-warn-bg);
    border: 1px solid #E5C7A3;
    border-left: 4px solid var(--gh-warn);
    border-radius: 8px;
    padding: 0.7rem 1rem;
    margin-bottom: 1rem;
    font-size: 0.85rem;
    color: #5C3815;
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
        padding: 3.5rem 1.25rem 3rem 1.25rem;
    }}
    .st-key-compact_nav_box {{
        display: block !important;
        background: var(--gh-card);
        border: 1px solid var(--gh-border);
        border-radius: 10px;
        padding: 0.75rem 0.9rem;
        margin-bottom: 1rem;
    }}
    .st-key-compact_nav_box [data-testid="stVerticalBlock"] {{
        gap: 0.75rem !important;
    }}
    .st-key-compact_nav_box [data-testid="stSelectbox"] {{
        margin-top: 0.75rem !important;
    }}
    [data-testid="stSelectbox"] [data-baseweb="select"] > div,
    [data-testid="stSelectbox"] [role="combobox"],
    [data-testid="stSelectbox"] [role="group"] {{
        min-height: 46px !important;
        height: auto !important;
        display: flex !important;
        align-items: center !important;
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
        padding: 3.35rem 0.85rem 4rem 0.85rem;
    }}
    .gh-page-title {{
        font-size: 1.4rem;
    }}
    .gh-kpi-hero-val {{
        font-size: 2.05rem;
    }}
    .gh-kpi-val {{
        font-size: 1.35rem;
    }}
    [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{
        flex: 1 1 100% !important;
        min-width: 100% !important;
    }}
    /* Render single-column compact link rows on mobile so metrics sit above the fold */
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
    .stButton > button,
    [data-testid="stFormSubmitButton"] > button,
    [data-testid="stDownloadButton"] > button,
    [data-testid="stSelectbox"] [data-baseweb="select"] > div,
    [data-testid="stSelectbox"] [role="combobox"],
    [data-testid="stSelectbox"] [role="group"],
    [data-testid="stNumberInput"] input,
    [data-testid="stTextInput"] input {{
        min-height: 46px !important;
    }}
}}
</style>
"""
