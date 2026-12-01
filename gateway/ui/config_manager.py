"""
Safe configuration persistence for gateway/config.yaml without exposing secrets.
"""

import os
import yaml

GATEWAY_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(GATEWAY_DIR, "config.yaml")
EXAMPLE_CONFIG_PATH = os.path.join(GATEWAY_DIR, "config.example.yaml")


def get_active_config_path() -> str:
    return CONFIG_PATH if os.path.exists(CONFIG_PATH) else EXAMPLE_CONFIG_PATH


def load_gateway_config() -> dict:
    path = get_active_config_path()
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def mask_token(token: str) -> str:
    if not token or token == "YOUR_COREIOT_ACCESS_TOKEN_HERE":
        return "Not configured"
    if len(token) <= 6:
        return "••••••"
    return f"{token[:4]}••••••••{token[-4:]}"


def save_settings_to_config(
    *,
    temp_high: float,
    temp_low: float,
    humi_high: float,
    humi_low: float,
    vpd_high: float,
    vpd_low: float,
    sample_interval_sec: int,
    require_hardware: bool,
    gateway_sync_enabled: bool,
    serial_port: str,
    auto_detect: bool,
) -> str:
    """Update non-secret operational settings while preserving CoreIOT credentials."""
    target_path = CONFIG_PATH if os.path.exists(CONFIG_PATH) else CONFIG_PATH
    cfg = load_gateway_config()

    cfg.setdefault("coreiot", {})
    cfg.setdefault("gateway_sync", {})
    cfg.setdefault("serial", {})
    cfg.setdefault("ai", {})

    cfg["gateway_sync"]["enabled"] = bool(gateway_sync_enabled)
    cfg["serial"]["port"] = serial_port.strip() or "COM3"
    cfg["serial"]["auto_detect"] = bool(auto_detect)
    cfg["serial"]["require_hardware"] = bool(require_hardware)

    ai = cfg["ai"]
    ai["sample_interval_sec"] = int(sample_interval_sec)
    ai["temp_high_threshold"] = round(float(temp_high), 2)
    ai["temp_low_threshold"] = round(float(temp_low), 2)
    ai["humi_high_threshold"] = round(float(humi_high), 2)
    ai["humi_low_threshold"] = round(float(humi_low), 2)
    ai["vpd_high_threshold"] = round(float(vpd_high), 2)
    ai["vpd_low_threshold"] = round(float(vpd_low), 2)

    with open(target_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
    return target_path
