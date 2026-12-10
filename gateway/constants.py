"""
GREENHOUSE OS — Shared Domain Constants.
Capability bitmasks and crop target specifications used across the Gateway and Web Dashboard.
"""

CAPABILITY_FLAGS = {
    "dht20": 1 << 0,
    "lcd": 1 << 1,
    "fan": 1 << 2,
    "pump": 1 << 3,
    "soil": 1 << 4,
    "rs485": 1 << 5,
    "light_lux": 1 << 6,
    "co2": 1 << 7,
    "grow_light": 1 << 8,
}

CROP_PROFILE_OPTIONS = [
    "General Greenhouse",
    "Strawberry (Dâu tây)",
    "Orchid (Hoa Lan)",
    "Mushroom (Nhà Nấm)",
    "Cantaloupe (Dưa lưới)",
]

CROP_TARGET_SPECS = {
    "General Greenhouse": {"short": "General", "temp": "20–32°C", "humi": "45–85%", "vpd": "0.45–1.80 kPa"},
    "Strawberry (Dâu tây)": {"short": "Strawberry", "temp": "18–25°C", "humi": "65–80%", "vpd": "0.70–1.10 kPa"},
    "Orchid (Hoa Lan)": {"short": "Orchid", "temp": "20–28°C", "humi": "60–80%", "vpd": "0.80–1.20 kPa"},
    "Mushroom (Nhà Nấm)": {"short": "Mushroom", "temp": "22–26°C", "humi": "85–95%", "vpd": "0.30–0.50 kPa"},
    "Cantaloupe (Dưa lưới)": {"short": "Cantaloupe", "temp": "25–32°C", "humi": "55–70%", "vpd": "1.00–1.40 kPa"},
}
