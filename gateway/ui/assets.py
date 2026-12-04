"""
Vector SVG Icon Library & Bespoke Botanical Illustrations for GREENHOUSE OS.
Follows Phosphor-consistent 1.75px stroke geometry — zero emoji structural icons.
"""

import html as _html
from .tokens import get_theme

_ICON_PATHS = {
    "leaf": '<path d="M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.48 19 2c1 2 2 4.18 2 8 0 5.5-4.78 10-10 10Z"/><path d="M2 21c0-3 1.85-5.36 5.08-6C9.5 14.52 12 13 13 12"/>',
    "home": '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5.5v-6.5h-5V21H4a1 1 0 0 1-1-1v-9.5Z"/>',
    "thermometer": '<path d="M14 14.76V3.5a2 2 0 0 0-4 0v11.26a4.5 4.5 0 1 0 4 0Z"/>',
    "droplet": '<path d="M12 2.7C8.2 7.5 6 11 6 14.2a6 6 0 0 0 12 0C18 11 15.8 7.5 12 2.7Z"/>',
    "wind": '<path d="M17.7 7.7a2.5 2.5 0 1 1 1.8 4.3H2"/><path d="M9.6 4.6A2 2 0 1 1 11 8H2"/><path d="M12.6 19.4A2 2 0 1 0 14 16H2"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"/>',
    "moon": '<path d="M20.5 14.5A8.5 8.5 0 0 1 9.5 3.5a8.5 8.5 0 1 0 11 11Z"/>',
    "soil": '<path d="M4 19h16"/><path d="M12 19v-7"/><path d="M12 12c0-3 2.5-5 5-5 0 3-2.2 5-5 5Z"/><path d="M12 14c0-2.5-2.2-4.5-4.5-4.5 0 2.6 2 4.5 4.5 4.5Z"/>',
    "cpu": '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 15h3M1 9h3M1 15h3"/>',
    "sliders": '<line x1="4" y1="6" x2="20" y2="6"/><line x1="4" y1="12" x2="20" y2="12"/><line x1="4" y1="18" x2="20" y2="18"/><circle cx="9" cy="6" r="2"/><circle cx="15" cy="12" r="2"/><circle cx="10" cy="18" r="2"/>',
    "bell": '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
    "calendar": '<rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/>',
    "chart": '<path d="M3 3v18h18"/><path d="m7 15 4-4 4 3 5-6"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z"/>',
    "arrow_up_right": '<line x1="7" y1="17" x2="17" y2="7"/><polyline points="7 7 17 7 17 17"/>',
    "check": '<polyline points="20 6 9 17 4 12"/>',
    "alert": '<path d="m21.7 18-8-14a2 2 0 0 0-3.4 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.7-3Z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    "wifi": '<path d="M5 12.55a11 11 0 0 1 14.08 0"/><path d="M1.42 9a16 16 0 0 1 21.16 0"/><path d="M8.53 16.11a6 6 0 0 1 6.95 0"/><line x1="12" y1="20" x2="12.01" y2="20"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15.5 14"/>',
    "pin": '<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/>',
    "sparkle": '<path d="m12 3 1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3Z"/>',
    "fan": '<path d="M12 12c-2-2.7-2-5.3 0-7 2-1.7 4 0 3 3-1 3-3 4-3 4Z"/><path d="M12 12c2.7-2 5.3-2 7 0 1.7 2 0 4-3 3-3-1-4-3-4-3Z"/><path d="M12 12c2 2.7 2 5.3 0 7-2 1.7-4 0-3-3 1-3 3-4 3-4Z"/><path d="M12 12c-2.7 2-5.3 2-7 0-1.7-2 0-4 3-3 3 1 4 3 4 3Z"/><circle cx="12" cy="12" r="1.5"/>',
    "lightbulb": '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/><path d="M9 18h6"/><path d="M10 22h4"/>',
}


def svg_icon(name: str, size: int = 18, color: str = "currentColor", stroke: float = 1.85) -> str:
    paths = _ICON_PATHS.get(name, _ICON_PATHS["leaf"])
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round" '
        f'aria-hidden="true" style="flex-shrink:0; display:inline-block; vertical-align:middle;">{paths}</svg>'
    )


def get_brand_mark_svg(theme_mode: str = "light") -> str:
    t = get_theme(theme_mode)
    bg = "#469D18" if theme_mode == "light" else "#22C55E"
    return (
        f'<svg width="32" height="32" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
        f'<rect x="1" y="1" width="30" height="30" rx="9" fill="{bg}"/>'
        f'<path d="M16 7.5C11.3 9.9 9.4 13.7 9.4 17.5C9.4 21.2 12.3 23.8 16 23.8C19.7 23.8 22.6 21.2 22.6 17.5C22.6 13.7 20.7 9.9 16 7.5Z" stroke="{t["text_on_hero"]}" stroke-width="1.8" stroke-linejoin="round"/>'
        f'<path d="M16 12.5V23.8" stroke="#FFFFFF" stroke-width="1.6" stroke-linecap="round" opacity="0.9"/>'
        f'<path d="M16 17.2L19.2 14.4" stroke="#FFFFFF" stroke-width="1.5" stroke-linecap="round" opacity="0.9"/>'
        f'<path d="M16 19.4L12.8 16.6" stroke="#FFFFFF" stroke-width="1.5" stroke-linecap="round" opacity="0.9"/>'
        f'</svg>'
    )


BRAND_MARK_SVG = get_brand_mark_svg("light")


def get_isometric_greenhouse_svg(theme_mode: str = "light", active_zone: str = "Zone A") -> str:
    """Architectural isometric greenhouse plot illustration inspired by modern agri-telemetry dashboards."""
    is_dark = theme_mode == "dark"
    soil_top = "#3E2F23" if not is_dark else "#2B2118"
    soil_side_l = "#5A4534" if not is_dark else "#3D2E22"
    soil_side_r = "#483729" if not is_dark else "#31251B"
    turf_grad_a = "#72BE38" if not is_dark else "#2F7A2E"
    turf_grad_b = "#4C9C1F" if not is_dark else "#1E5620"
    glass_fill = "rgba(255, 255, 255, 0.56)" if not is_dark else "rgba(74, 222, 128, 0.12)"
    glass_stroke = "#3B8813" if not is_dark else "#4ADE80"
    bed_fill = "#3B8813" if not is_dark else "#22C55E"
    bed_light = "#8CD652" if not is_dark else "#86EFAC"
    label_bg = "#FFFFFF" if not is_dark else "#131C16"
    label_txt = "#141A15" if not is_dark else "#ECF4EE"

    raw_zone = str(active_zone or "Zone A").strip()
    if len(raw_zone) > 14 and "·" in raw_zone:
        short_zone = raw_zone.split("·", 1)[0].strip() or raw_zone
    else:
        short_zone = raw_zone
    if len(short_zone) > 20:
        short_zone = short_zone[:17].rstrip() + "..."

    est_w = sum(6.6 if ch.isupper() else (5.4 if ch.isalnum() else 4.0) for ch in short_zone) + 22
    pill_w = max(68, min(142, int(round(est_w))))
    pill_x = round(140.0 - pill_w / 2.0, 1)
    safe_badge = _html.escape(short_zone)
    safe_title = _html.escape(raw_zone)

    return (
        f'<svg width="236" height="152" viewBox="0 0 265 170" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" style="max-width:100%; height:auto; display:block;">'
        f'<defs><linearGradient id="ghTurf" x1="40" y1="50" x2="225" y2="145" gradientUnits="userSpaceOnUse">'
        f'<stop offset="0%" stop-color="{turf_grad_a}"/><stop offset="100%" stop-color="{turf_grad_b}"/></linearGradient></defs>'
        # Ground drop shadow
        f'<ellipse cx="132" cy="149" rx="92" ry="15" fill="rgba(20,30,22,0.12)"/>'
        # Isometric soil slab
        f'<polygon points="132,56 232,102 132,148 32,102" fill="url(#ghTurf)" stroke="{glass_stroke}" stroke-width="1.2"/>'
        f'<polygon points="32,102 132,148 132,160 32,114" fill="{soil_side_l}"/>'
        f'<polygon points="232,102 132,148 132,160 232,114" fill="{soil_side_r}"/>'
        f'<polygon points="32,102 132,148 132,152 32,106" fill="{soil_top}" opacity="0.55"/>'
        # Crop rows inside plot
        f'<polygon points="104,96 146,77 162,84 120,104" fill="{bed_fill}" opacity="0.88"/>'
        f'<polygon points="124,106 166,86 182,94 140,113" fill="{bed_fill}" opacity="0.92"/>'
        f'<polygon points="144,116 186,96 200,103 158,122" fill="{bed_fill}" opacity="0.85"/>'
        # Foliage canopy dots
        f'<circle cx="122" cy="94" r="5.5" fill="{bed_light}"/><circle cx="136" cy="87" r="5" fill="{bed_light}"/>'
        f'<circle cx="150" cy="81" r="4.5" fill="{bed_light}"/><circle cx="144" cy="103" r="5.5" fill="{bed_light}"/>'
        f'<circle cx="158" cy="96" r="5" fill="{bed_light}"/><circle cx="172" cy="90" r="4.5" fill="{bed_light}"/>'
        # Architectural Glass Wireframe Zone Box (clean gable ridge roof)
        f'<polygon points="82,92 152,59 210,86 140,119" fill="{glass_fill}" stroke="{glass_stroke}" stroke-width="1.3"/>'
        f'<polygon points="82,92 82,58 152,25 152,59" fill="{glass_fill}" stroke="{glass_stroke}" stroke-width="1.25"/>'
        f'<polygon points="152,59 152,25 210,52 210,86" fill="{glass_fill}" stroke="{glass_stroke}" stroke-width="1.25"/>'
        f'<polygon points="82,58 152,25 181,14 111,47" fill="{glass_fill}" stroke="{glass_stroke}" stroke-width="1.35" stroke-linejoin="round"/>'
        f'<polygon points="111,47 181,14 210,52 140,85" fill="{glass_fill}" stroke="{glass_stroke}" stroke-width="1.35" stroke-linejoin="round"/>'
        f'<line x1="140" y1="119" x2="140" y2="85" stroke="{glass_stroke}" stroke-width="1.35"/>'
        f'<line x1="82" y1="58" x2="140" y2="85" stroke="{glass_stroke}" stroke-width="1.25" opacity="0.75"/>'
        # Wireless Node Beacon Pins
        f'<circle cx="64" cy="95" r="4.5" fill="{glass_stroke}"/><circle cx="64" cy="95" r="8.5" stroke="{glass_stroke}" stroke-width="1" opacity="0.45"/>'
        f'<circle cx="140" cy="85" r="4" fill="#FFFFFF" stroke="{glass_stroke}" stroke-width="1.5"/>'
        # Floating Zone Tag Pill (auto-sized & centered over beacon pin)
        f'<g><title>{safe_title}</title>'
        f'<rect x="{pill_x}" y="60" width="{pill_w}" height="20" rx="10" fill="{label_bg}" stroke="{glass_stroke}" stroke-width="1"/>'
        f'<text x="140" y="73.5" text-anchor="middle" font-family="Plus Jakarta Sans, Manrope, sans-serif" font-size="9.5" font-weight="700" fill="{label_txt}">{safe_badge}</text>'
        f'</g></svg>'
    )


BOTANICAL_HERO_ACCENT_SVG = get_isometric_greenhouse_svg("light", "Zone A")


def get_crop_illustration_svg(crop_name: str, selected: bool = False, theme_mode: str = "light") -> str:
    """Clean botanical SVG emblem for visual Crop Selector cards (inspired by mobile UI reference)."""
    t = get_theme(theme_mode)
    stroke = t["accent"] if selected else t["text_secondary"]
    bg = t["accent_soft"] if selected else t["bg_card_muted"]
    lower = crop_name.lower()
    if "strawberry" in lower or "dâu" in lower:
        art = f'<path d="M22 15c3.5 0 6 2.8 5.2 6.8-.7 3.4-3.2 7.2-5.2 8.2-2-1-4.5-4.8-5.2-8.2-.8-4 1.7-6.8 5.2-6.8Z" fill="{stroke}" fill-opacity="0.18" stroke="{stroke}" stroke-width="1.7"/><path d="M18.5 14.5c1.5-2 5.5-2 7 0M22 12v3" stroke="{stroke}" stroke-width="1.6" stroke-linecap="round"/>'
    elif "orchid" in lower or "lan" in lower:
        art = f'<circle cx="22" cy="21" r="2.2" fill="{stroke}"/><path d="M22 18.5c-2.5-3.5 0-7 0-7s2.5 3.5 0 7ZM19.5 21c-4-2-7 1-7 1s3 3 7-1ZM24.5 21c4-2 7 1 7 1s-3 3-7-1ZM20.5 23.2c-2.5 3.8 1.5 6.8 1.5 6.8s4-3 1.5-6.8Z" stroke="{stroke}" stroke-width="1.5" fill="{stroke}" fill-opacity="0.14"/>'
    elif "mushroom" in lower or "nấm" in lower:
        art = f'<path d="M13 21c0-5 4-8.5 9-8.5s9 3.5 9 8.5H13Z" fill="{stroke}" fill-opacity="0.18" stroke="{stroke}" stroke-width="1.7" stroke-linejoin="round"/><path d="M19.5 21v7.5a2.5 2.5 0 0 0 5 0V21" stroke="{stroke}" stroke-width="1.7"/>'
    elif "cantaloupe" in lower or "melon" in lower or "dưa" in lower:
        art = f'<circle cx="22" cy="22" r="7.5" fill="{stroke}" fill-opacity="0.16" stroke="{stroke}" stroke-width="1.7"/><path d="M22 14.5c2.2 2.2 2.2 12.8 0 15M22 14.5c-2.2 2.2-2.2 12.8 0 15M15 22h14" stroke="{stroke}" stroke-width="1.3" opacity="0.7"/>'
    else:
        art = f'<path d="M22 13c-4.5 2.3-6.5 6.3-6.5 10.2 0 3.7 2.8 6.3 6.5 6.3s6.5-2.6 6.5-6.3C28.5 19.3 26.5 15.3 22 13Z" fill="{stroke}" fill-opacity="0.18" stroke="{stroke}" stroke-width="1.7"/><path d="M22 17.5v12M22 22l3-2.5M22 24.5l-3-2.5" stroke="{stroke}" stroke-width="1.5" stroke-linecap="round"/>'

    check_badge = (
        f'<circle cx="35" cy="9" r="6.5" fill="{t["accent"]}"/><path d="m32.2 9.1 1.9 1.9 3.4-3.6" stroke="#FFFFFF" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>'
        if selected
        else ""
    )
    return (
        f'<svg width="44" height="44" viewBox="0 0 44 44" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
        f'<rect x="1" y="1" width="42" height="42" rx="12" fill="{bg}" stroke="{t["accent_border"] if selected else t["border"]}" stroke-width="1.2"/>'
        f'{art}{check_badge}</svg>'
    )
