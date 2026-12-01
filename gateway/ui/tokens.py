"""
GREENHOUSE OS — Design Tokens (Organic Farming + Scandinavian Minimalism).
Single source of truth for palette, typography, spacing, and severity tokens.
"""

COLORS = {
    "forest_green": "#263F32",
    "forest_hover": "#1E3328",
    "sage_green": "#78917A",
    "soft_green": "#DCE7D9",
    "warm_ivory": "#F5F3EA",
    "surface_card": "#FAF8F2",
    "natural_beige": "#E7DDCA",
    "border_subtle": "#DDD3BE",
    "charcoal": "#343A35",
    "muted_slate": "#5E665F",
    "warning_amber": "#B86B2B",
    "warning_bg": "#F5E9DC",
    "critical_red": "#A8383B",
    "critical_bg": "#F4E1E1",
    "offline_gray": "#6E746F",
    "offline_bg": "#ECE8DD",
    "optimal_bg": "#DCE7D9",
}

CAPABILITY_FLAGS = {
    "dht20": 1 << 0,
    "lcd": 1 << 1,
    "fan": 1 << 2,
    "pump": 1 << 3,
    "soil": 1 << 4,
}

MODULES = [
    ("overview", "Overview", "Greenhouse status & summary"),
    ("sensors", "Sensor Monitoring", "Climate, soil & node diagnostics"),
    ("devices", "Device Control", "Master & Slave actuators"),
    ("irrigation", "Irrigation Management", "Rules, schedule & watering logs"),
    ("analytics", "Analytics & Reports", "Trends, AI forecast & export"),
    ("alerts", "Alerts & Events", "Warnings, disconnects & audit log"),
    ("settings", "System Settings", "Thresholds, hardware & preferences"),
]

CROP_PROFILE_OPTIONS = [
    "General Greenhouse",
    "Strawberry (Dâu tây)",
    "Orchid (Hoa Lan)",
    "Mushroom (Nhà Nấm)",
    "Cantaloupe (Dưa lưới)",
]
