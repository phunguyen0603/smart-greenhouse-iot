"""
Shared SQLite Storage & Event/Topology Manager for Smart Greenhouse Gateway & Custom Dashboard.
Uses SQLite WAL mode for safe concurrent access between gateway_service.py and web_app.py.
Supports:
- Offline telemetry buffering (T15)
- Real-time telemetry history feed (T10 / N06)
- Automated Event Detection & Recording logs (N06)
- Multi-Gateway -> Multi-MasterNode -> Multi-SubNode topology management
- Local Dashboard -> Gateway command queue
"""

import json
import os
import sqlite3
import threading
import time
from datetime import datetime


class GreenhouseStore:
    def __init__(self, db_path):
        self.db_path = db_path
        self._lock = threading.Lock()
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._init_schema()
        self._seed_default_topology()

    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self):
        with self._lock, self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS telemetry_buffer (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_name TEXT NOT NULL,
                    ts_ms INTEGER NOT NULL,
                    values_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS telemetry_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    node_id TEXT NOT NULL,
                    zone_id TEXT DEFAULT 'ZONE_A',
                    ts_ms INTEGER NOT NULL,
                    temperature REAL,
                    humidity REAL,
                    vpd REAL,
                    ai_state INTEGER,
                    ai_state_str TEXT,
                    predicted_temp_60m REAL,
                    predicted_vpd_60m REAL,
                    thermal_shock_risk INTEGER DEFAULT 0,
                    dew_risk INTEGER DEFAULT 0,
                    fan_state INTEGER DEFAULT 0,
                    pump_state INTEGER DEFAULT 0,
                    light_state INTEGER DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS event_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts_ms INTEGER NOT NULL,
                    timestamp_str TEXT NOT NULL,
                    node_id TEXT NOT NULL,
                    master_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    description TEXT NOT NULL,
                    sensor_snapshot_json TEXT,
                    acknowledged INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS topology_gateways (
                    gateway_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    host_info TEXT,
                    status TEXT DEFAULT 'ONLINE',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS topology_masters (
                    master_id TEXT PRIMARY KEY,
                    gateway_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    mac_addr TEXT,
                    protocol TEXT DEFAULT 'USB Serial / Wi-Fi',
                    status TEXT DEFAULT 'ACTIVE',
                    FOREIGN KEY (gateway_id) REFERENCES topology_gateways(gateway_id)
                );

                CREATE TABLE IF NOT EXISTS topology_nodes (
                    node_id TEXT PRIMARY KEY,
                    master_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    mac_addr TEXT,
                    protocol TEXT DEFAULT 'ESP-NOW',
                    role TEXT DEFAULT 'Hybrid Sensor/Actuator',
                    fan_state INTEGER DEFAULT 0,
                    pump_state INTEGER DEFAULT 0,
                    light_state INTEGER DEFAULT 1,
                    status TEXT DEFAULT 'ONLINE',
                    FOREIGN KEY (master_id) REFERENCES topology_masters(master_id)
                );

                CREATE TABLE IF NOT EXISTS command_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    node_id TEXT NOT NULL,
                    method TEXT NOT NULL,
                    params_json TEXT NOT NULL,
                    processed INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'PENDING',
                    error_msg TEXT DEFAULT '',
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS espnow_slaves (
                    mac TEXT PRIMARY KEY,
                    device_id TEXT NOT NULL,
                    online INTEGER DEFAULT 0,
                    caps_mask INTEGER DEFAULT 0,
                    temperature REAL DEFAULT 0.0,
                    humidity REAL DEFAULT 0.0,
                    soil_moisture REAL DEFAULT 0.0,
                    lux REAL DEFAULT 0.0,
                    co2 REAL DEFAULT 0.0,
                    fan_state INTEGER DEFAULT 0,
                    fan_speed INTEGER DEFAULT 0,
                    pump_state INTEGER DEFAULT 0,
                    lcd_state INTEGER DEFAULT 1,
                    light_state INTEGER DEFAULT 0,
                    rs485_json TEXT DEFAULT '',
                    updated_at_ms INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS system_status (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    gateway_alive_ms INTEGER NOT NULL,
                    serial_connected INTEGER DEFAULT 0,
                    serial_ready INTEGER DEFAULT 0,
                    serial_port TEXT DEFAULT '',
                    mqtt_connected INTEGER DEFAULT 0,
                    coreiot_broker TEXT DEFAULT '',
                    coreiot_mode TEXT DEFAULT 'DIRECT_DEVICE',
                    require_hardware INTEGER DEFAULT 1,
                    master_caps INTEGER DEFAULT 0,
                    master_soil REAL DEFAULT 0.0,
                    master_lux REAL DEFAULT 0.0,
                    master_co2 REAL DEFAULT 0.0,
                    master_fan_state INTEGER DEFAULT 0,
                    master_fan_speed INTEGER DEFAULT 0,
                    master_pump_state INTEGER DEFAULT 0,
                    master_lcd_state INTEGER DEFAULT 1,
                    master_light_state INTEGER DEFAULT 0,
                    master_rs485_json TEXT DEFAULT '',
                    active_source TEXT DEFAULT '',
                    control_authority TEXT DEFAULT 'MANUAL'
                );

                CREATE TABLE IF NOT EXISTS node_telemetry_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    node_id TEXT NOT NULL,
                    node_name TEXT NOT NULL,
                    ts_ms INTEGER NOT NULL,
                    temperature REAL,
                    humidity REAL,
                    vpd REAL,
                    soil_moisture REAL,
                    lux REAL,
                    co2 REAL,
                    caps_mask INTEGER DEFAULT 0,
                    rs485_json TEXT DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_node_tel_node_ts ON node_telemetry_history(node_id, ts_ms DESC);

                CREATE TABLE IF NOT EXISTS zones (
                    zone_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    crop_profile TEXT DEFAULT 'General Greenhouse',
                    temp_high REAL DEFAULT 33.0,
                    temp_low REAL DEFAULT 18.0,
                    humi_high REAL DEFAULT 88.0,
                    humi_low REAL DEFAULT 45.0,
                    vpd_high REAL DEFAULT 1.80,
                    vpd_low REAL DEFAULT 0.45,
                    fusion_mode TEXT DEFAULT 'auto'
                );

                CREATE TABLE IF NOT EXISTS node_zone_map (
                    node_id TEXT PRIMARY KEY,
                    zone_id TEXT NOT NULL DEFAULT 'ZONE_A'
                );

                CREATE TABLE IF NOT EXISTS irrigation_rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    target_mac TEXT NOT NULL,
                    moisture_threshold REAL DEFAULT 40.0,
                    duration_sec INTEGER DEFAULT 10,
                    cooldown_min INTEGER DEFAULT 15,
                    schedule_time TEXT DEFAULT '07:00',
                    schedule_enabled INTEGER DEFAULT 0,
                    auto_mode INTEGER DEFAULT 1,
                    enabled INTEGER DEFAULT 1,
                    last_triggered_ms INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS irrigation_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts_ms INTEGER NOT NULL,
                    timestamp_str TEXT NOT NULL,
                    rule_name TEXT NOT NULL,
                    target_mac TEXT NOT NULL,
                    trigger_reason TEXT NOT NULL,
                    moisture_pct REAL,
                    duration_sec INTEGER DEFAULT 0,
                    water_estimate_ml REAL DEFAULT 0.0,
                    status TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS system_preferences (
                    pref_key TEXT PRIMARY KEY,
                    pref_value TEXT NOT NULL
                );
            """)
            th_cols = [r["name"] for r in conn.execute("PRAGMA table_info(telemetry_history)").fetchall()]
            if "zone_id" not in th_cols:
                conn.execute("ALTER TABLE telemetry_history ADD COLUMN zone_id TEXT DEFAULT 'ZONE_A'")

            cols = [r["name"] for r in conn.execute("PRAGMA table_info(espnow_slaves)").fetchall()]
            if "fan_speed" not in cols:
                conn.execute("ALTER TABLE espnow_slaves ADD COLUMN fan_speed INTEGER DEFAULT 0")
            if "rs485_json" not in cols:
                conn.execute("ALTER TABLE espnow_slaves ADD COLUMN rs485_json TEXT DEFAULT ''")
            if "lux" not in cols:
                conn.execute("ALTER TABLE espnow_slaves ADD COLUMN lux REAL DEFAULT 0.0")
            if "co2" not in cols:
                conn.execute("ALTER TABLE espnow_slaves ADD COLUMN co2 REAL DEFAULT 0.0")
            if "light_state" not in cols:
                conn.execute("ALTER TABLE espnow_slaves ADD COLUMN light_state INTEGER DEFAULT 0")

            nt_cols = [r["name"] for r in conn.execute("PRAGMA table_info(node_telemetry_history)").fetchall()]
            if "lux" not in nt_cols:
                conn.execute("ALTER TABLE node_telemetry_history ADD COLUMN lux REAL")
            if "co2" not in nt_cols:
                conn.execute("ALTER TABLE node_telemetry_history ADD COLUMN co2 REAL")

            cmd_cols = [r["name"] for r in conn.execute("PRAGMA table_info(command_queue)").fetchall()]
            if "status" not in cmd_cols:
                conn.execute("ALTER TABLE command_queue ADD COLUMN status TEXT DEFAULT 'PENDING'")
            if "error_msg" not in cmd_cols:
                conn.execute("ALTER TABLE command_queue ADD COLUMN error_msg TEXT DEFAULT ''")
            if "updated_at" not in cmd_cols:
                conn.execute("ALTER TABLE command_queue ADD COLUMN updated_at INTEGER DEFAULT 0")

            sys_cols = [r["name"] for r in conn.execute("PRAGMA table_info(system_status)").fetchall()]
            for col_name, col_def in [
                ("master_caps", "INTEGER DEFAULT 0"),
                ("master_soil", "REAL DEFAULT 0.0"),
                ("master_lux", "REAL DEFAULT 0.0"),
                ("master_co2", "REAL DEFAULT 0.0"),
                ("master_fan_state", "INTEGER DEFAULT 0"),
                ("master_fan_speed", "INTEGER DEFAULT 0"),
                ("master_pump_state", "INTEGER DEFAULT 0"),
                ("master_lcd_state", "INTEGER DEFAULT 1"),
                ("master_light_state", "INTEGER DEFAULT 0"),
                ("master_rs485_json", "TEXT DEFAULT ''"),
                ("active_source", "TEXT DEFAULT ''"),
                ("control_authority", "TEXT DEFAULT 'MANUAL'"),
            ]:
                if col_name not in sys_cols:
                    conn.execute(f"ALTER TABLE system_status ADD COLUMN {col_name} {col_def}")

    def _seed_default_topology(self):
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO zones (
                    zone_id, name, crop_profile, temp_high, temp_low,
                    humi_high, humi_low, vpd_high, vpd_low, fusion_mode
                ) VALUES ('ZONE_A', 'Zone A · Main Greenhouse', 'General Greenhouse', 33.0, 18.0, 88.0, 45.0, 1.80, 0.45, 'auto')
                """
            )
            gw_count = conn.execute("SELECT COUNT(*) FROM topology_gateways").fetchone()[0]
            if gw_count > 0:
                return
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn.execute(
                "INSERT INTO topology_gateways (gateway_id, name, host_info, status, created_at) VALUES (?, ?, ?, ?, ?)",
                ("GW-PC-01", "Greenhouse_Gateway_PC", "PC Python Gateway (app.coreiot.io)", "ONLINE", now_str),
            )
            conn.executemany(
                "INSERT INTO topology_masters (master_id, gateway_id, name, mac_addr, protocol, status) VALUES (?, ?, ?, ?, ?, ?)",
                [
                    ("MASTER-ZONE-A", "GW-PC-01", "YoloUNO Master Zone A", "AA:BB:CC:11:22:01", "USB Serial (115200)", "ACTIVE"),
                ],
            )
            conn.executemany(
                "INSERT INTO topology_nodes (node_id, master_id, name, mac_addr, protocol, role, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    ("YoloUNO_Node1", "MASTER-ZONE-A", "Zone A Climate & TinyML Node", "AA:BB:CC:11:22:01", "I2C + TinyML", "Sensor + Actuator", "ONLINE"),
                    ("Node_Relay_A2", "MASTER-ZONE-A", "Zone A Irrigation & Fan Relay", "AA:BB:CC:11:22:12", "ESP-NOW", "Actuator", "ONLINE"),
                ],
            )

    # ---------------- Offline Buffer (T15) ----------------
    def save_offline_packet(self, device_name, ts_ms, values_dict):
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO telemetry_buffer (device_name, ts_ms, values_json) VALUES (?, ?, ?)",
                (device_name, ts_ms, json.dumps(values_dict)),
            )
            return conn.execute("SELECT COUNT(*) FROM telemetry_buffer").fetchone()[0]

    def get_offline_packets(self):
        with self._lock, self._connect() as conn:
            return conn.execute(
                "SELECT id, device_name, ts_ms, values_json FROM telemetry_buffer ORDER BY id ASC"
            ).fetchall()

    def delete_offline_packet(self, row_id):
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM telemetry_buffer WHERE id = ?", (row_id,))

    def count_offline_packets(self):
        with self._lock, self._connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM telemetry_buffer").fetchone()[0]

    # ---------------- Live Telemetry Feed (T10 / N06) ----------------
    def record_telemetry(self, node_id, ts_ms, t, zone_id="ZONE_A"):
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO telemetry_history (
                    node_id, zone_id, ts_ms, temperature, humidity, vpd, ai_state, ai_state_str,
                    predicted_temp_60m, predicted_vpd_60m, thermal_shock_risk, dew_risk,
                    fan_state, pump_state, light_state
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    node_id,
                    zone_id or "ZONE_A",
                    ts_ms,
                    t.get("temperature"),
                    t.get("humidity"),
                    t.get("vpd"),
                    t.get("tinyml_state", 0),
                    t.get("tinyml_state_str", "OPTIMAL"),
                    t.get("predicted_temp_60m"),
                    t.get("predicted_vpd_60m"),
                    int(bool(t.get("thermal_shock_risk", False))),
                    int(bool(t.get("dew_risk", False))),
                    int(bool(t.get("fan_state", False))),
                    int(bool(t.get("pump_state", False))),
                    int(bool(t.get("light_state", False))),
                ),
            )
            conn.execute(
                "DELETE FROM telemetry_history WHERE id NOT IN (SELECT id FROM telemetry_history ORDER BY id DESC LIMIT 3000)"
            )

    def get_recent_telemetry(self, node_id=None, limit=180, zone_id=None):
        with self._lock, self._connect() as conn:
            if zone_id:
                rows = conn.execute(
                    "SELECT * FROM telemetry_history WHERE COALESCE(zone_id, 'ZONE_A') = ? ORDER BY id DESC LIMIT ?",
                    (zone_id, limit),
                ).fetchall()
            elif node_id:
                rows = conn.execute(
                    "SELECT * FROM telemetry_history WHERE node_id = ? ORDER BY id DESC LIMIT ?",
                    (node_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM telemetry_history ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in reversed(rows)]

    @staticmethod
    def _serialize_rs485(rs485_obj):
        if not isinstance(rs485_obj, dict):
            return ""
        detected = bool(rs485_obj.get("detected", False)) or int(rs485_obj.get("type", 0) or 0) > 0
        if not detected:
            return ""
        return json.dumps(rs485_obj, ensure_ascii=False)

    @staticmethod
    def _parse_rs485(raw):
        if not raw:
            return None
        try:
            obj = json.loads(raw)
        except Exception:
            return None
        if not isinstance(obj, dict):
            return None
        if bool(obj.get("detected", False)) or int(obj.get("type", 0) or 0) > 0:
            return obj
        return None

    def record_node_telemetry(
        self,
        *,
        node_id: str,
        node_name: str,
        ts_ms: int,
        temperature: float,
        humidity: float,
        vpd: float,
        soil_moisture: float = None,
        lux: float = None,
        co2: float = None,
        caps_mask: int = 0,
        rs485: dict = None,
    ):
        rs485_json = self._serialize_rs485(rs485)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO node_telemetry_history (
                    node_id, node_name, ts_ms, temperature, humidity, vpd,
                    soil_moisture, lux, co2, caps_mask, rs485_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(node_id),
                    str(node_name),
                    int(ts_ms),
                    float(temperature) if temperature is not None else None,
                    float(humidity) if humidity is not None else None,
                    float(vpd) if vpd is not None else None,
                    float(soil_moisture) if soil_moisture is not None else None,
                    float(lux) if lux is not None else None,
                    float(co2) if co2 is not None else None,
                    int(caps_mask or 0),
                    rs485_json,
                ),
            )
            conn.execute(
                "DELETE FROM node_telemetry_history WHERE id NOT IN (SELECT id FROM node_telemetry_history ORDER BY id DESC LIMIT 4000)"
            )

    def get_recent_node_telemetry(self, node_id=None, limit=360):
        with self._lock, self._connect() as conn:
            if node_id:
                rows = conn.execute(
                    "SELECT * FROM node_telemetry_history WHERE node_id = ? ORDER BY ts_ms DESC LIMIT ?",
                    (node_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM node_telemetry_history ORDER BY ts_ms DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            result = []
            for r in reversed(rows):
                item = dict(r)
                item["rs485"] = self._parse_rs485(item.get("rs485_json"))
                result.append(item)
            return result

    def get_latest_node_snapshots(self):
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT n1.*
                FROM node_telemetry_history n1
                INNER JOIN (
                    SELECT node_id, MAX(id) AS max_id
                    FROM node_telemetry_history
                    GROUP BY node_id
                ) n2 ON n1.id = n2.max_id
                ORDER BY n1.id ASC
                """
            ).fetchall()
            out = {}
            for r in rows:
                item = dict(r)
                item["rs485"] = self._parse_rs485(item.get("rs485_json"))
                out[item["node_id"]] = item
            return out

    # ---------------- Event Detection & Recording (N06) ----------------
    def record_event(self, node_id, master_id, event_type, severity, description, snapshot=None):
        ts_ms = int(time.time() * 1000)
        ts_str = datetime.fromtimestamp(ts_ms / 1000.0).strftime("%Y-%m-%d %H:%M:%S")
        snap_json = json.dumps(snapshot or {}, ensure_ascii=False)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO event_logs (
                    ts_ms, timestamp_str, node_id, master_id, event_type,
                    severity, description, sensor_snapshot_json, acknowledged
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (ts_ms, ts_str, node_id, master_id, event_type, severity, description, snap_json),
            )

    def get_events(self, severity=None, event_type=None, limit=200):
        query = "SELECT * FROM event_logs WHERE 1=1"
        params = []
        if severity and severity != "ALL":
            query += " AND severity = ?"
            params.append(severity)
        if event_type and event_type != "ALL":
            query += " AND event_type = ?"
            params.append(event_type)
        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with self._lock, self._connect() as conn:
            return [dict(r) for r in conn.execute(query, params).fetchall()]

    def acknowledge_all_events(self):
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE event_logs SET acknowledged = 1 WHERE acknowledged = 0")

    def acknowledge_event(self, event_id):
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE event_logs SET acknowledged = 1 WHERE id = ?", (event_id,))

    # ---------------- Command Queue ----------------
    def enqueue_command(self, node_id, method, params):
        now_ms = int(time.time() * 1000)
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO command_queue (node_id, method, params_json, processed, status, error_msg, created_at, updated_at) VALUES (?, ?, ?, 0, 'PENDING', '', ?, ?)",
                (node_id, method, json.dumps(params), now_ms, now_ms),
            )
            return cur.lastrowid

    def pop_pending_commands(self):
        now_ms = int(time.time() * 1000)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, node_id, method, params_json FROM command_queue WHERE processed = 0 ORDER BY id ASC"
            ).fetchall()
            if rows:
                ids = [(now_ms, r["id"]) for r in rows]
                conn.executemany(
                    "UPDATE command_queue SET processed = 1, status = 'SENT', updated_at = ? WHERE id = ?",
                    ids,
                )
            return [dict(r) for r in rows]

    def mark_command_status(self, cmd_id, status, error_msg=""):
        now_ms = int(time.time() * 1000)
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE command_queue SET status = ?, error_msg = ?, updated_at = ? WHERE id = ?",
                (status, error_msg, now_ms, cmd_id),
            )

    def get_recent_commands(self, limit=40):
        with self._lock, self._connect() as conn:
            return [
                dict(r)
                for r in conn.execute(
                    "SELECT id, node_id, method, params_json, status, error_msg, created_at, updated_at FROM command_queue ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            ]

    def reconcile_commands(self, master_actuators, slaves_list, timeout_ms=12000):
        """Reconcile dispatched commands against actual hardware telemetry/heartbeats."""
        now_ms = int(time.time() * 1000)
        slaves_by_mac = {s.get("mac", ""): s for s in (slaves_list or []) if s.get("mac")}

        with self._lock, self._connect() as conn:
            sent_rows = conn.execute(
                "SELECT id, node_id, method, params_json, updated_at FROM command_queue WHERE status = 'SENT' ORDER BY id ASC"
            ).fetchall()

            for row in sent_rows:
                cmd_id = row["id"]
                method = (row["method"] or "").upper()
                try:
                    params = json.loads(row["params_json"])
                except Exception:
                    params = {}

                confirmed = False
                if method == "SLAVE_CMD" and isinstance(params, dict):
                    mac = str(params.get("mac", "")).strip()
                    target = str(params.get("target", "")).strip().lower()
                    desired = params.get("state")
                    slave = slaves_by_mac.get(mac)
                    if slave and bool(slave.get("online", False)):
                        if target == "fan":
                            desired_spd = 100 if desired is True or desired == 1 else (0 if desired is False else int(desired))
                            actual_spd = int(slave.get("fan_speed", 100 if slave.get("fan", False) else 0))
                            confirmed = (actual_spd == desired_spd) or (desired_spd > 0 and bool(slave.get("fan", False)) and abs(actual_spd - desired_spd) <= 5)
                        elif target == "pump":
                            confirmed = bool(slave.get("pump", False)) == bool(desired)
                        elif target == "lcd":
                            confirmed = bool(slave.get("lcd", True)) == bool(desired)
                        elif target == "light":
                            confirmed = bool(slave.get("light", slave.get("light_state", False))) == bool(desired)
                else:
                    if "SET" in method and "FAN" in method:
                        if isinstance(params, (int, float)) and not isinstance(params, bool):
                            desired_spd = 100 if int(params) == 1 else max(0, min(100, int(params)))
                            actual_spd = int(master_actuators.get("fan_speed", 100 if master_actuators.get("fan", False) else 0))
                            confirmed = (actual_spd == desired_spd) or (desired_spd > 0 and bool(master_actuators.get("fan", False)) and abs(actual_spd - desired_spd) <= 5)
                        else:
                            confirmed = bool(master_actuators.get("fan", False)) == bool(params)
                    elif "SET" in method and "PUMP" in method:
                        confirmed = bool(master_actuators.get("pump", False)) == bool(params)
                    elif "SET" in method and "LCD" in method:
                        confirmed = bool(master_actuators.get("lcd", True)) == bool(params)
                    elif "SET" in method and ("LIGHT" in method or "LED" in method):
                        confirmed = bool(master_actuators.get("light", False)) == bool(params)

                if confirmed:
                    conn.execute(
                        "UPDATE command_queue SET status = 'CONFIRMED', updated_at = ? WHERE id = ?",
                        (now_ms, cmd_id),
                    )
                elif (now_ms - int(row["updated_at"] or 0)) > timeout_ms:
                    conn.execute(
                        "UPDATE command_queue SET status = 'TIMEOUT', error_msg = 'No hardware confirmation within 12s', updated_at = ? WHERE id = ?",
                        (now_ms, cmd_id),
                    )

    # ---------------- Multi-Gateway / MasterNode / Sub-Node Topology ----------------
    def get_gateways(self):
        with self._lock, self._connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM topology_gateways ORDER BY gateway_id").fetchall()]

    def add_gateway(self, gateway_id, name, host_info="PC Python Gateway"):
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO topology_gateways (gateway_id, name, host_info, status, created_at) VALUES (?, ?, ?, 'ONLINE', ?)",
                (gateway_id.strip(), name.strip(), host_info.strip(), now_str),
            )

    def get_masters(self, gateway_id=None):
        with self._lock, self._connect() as conn:
            if gateway_id:
                rows = conn.execute("SELECT * FROM topology_masters WHERE gateway_id = ? ORDER BY master_id", (gateway_id,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM topology_masters ORDER BY master_id").fetchall()
            return [dict(r) for r in rows]

    def add_master(self, master_id, gateway_id, name, mac_addr="", protocol="USB Serial / Wi-Fi"):
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO topology_masters (master_id, gateway_id, name, mac_addr, protocol, status) VALUES (?, ?, ?, ?, ?, 'ACTIVE')",
                (master_id.strip(), gateway_id, name.strip(), mac_addr.strip(), protocol),
            )

    def reassign_master_gateway(self, master_id, new_gateway_id):
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE topology_masters SET gateway_id = ? WHERE master_id = ?", (new_gateway_id, master_id))

    def get_nodes(self, master_id=None):
        with self._lock, self._connect() as conn:
            if master_id:
                rows = conn.execute("SELECT * FROM topology_nodes WHERE master_id = ? ORDER BY node_id", (master_id,)).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT n.*, m.gateway_id, m.name AS master_name
                    FROM topology_nodes n
                    LEFT JOIN topology_masters m ON n.master_id = m.master_id
                    ORDER BY n.node_id
                    """
                ).fetchall()
            return [dict(r) for r in rows]

    def add_node(self, node_id, master_id, name, mac_addr="", protocol="ESP-NOW", role="Sensor + Actuator"):
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO topology_nodes
                (node_id, master_id, name, mac_addr, protocol, role, status)
                VALUES (?, ?, ?, ?, ?, ?, 'ONLINE')
                """,
                (node_id.strip(), master_id, name.strip(), mac_addr.strip(), protocol, role),
            )

    def reassign_node_master(self, node_id, new_master_id):
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE topology_nodes SET master_id = ? WHERE node_id = ?", (new_master_id, node_id))

    def delete_node(self, node_id):
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM topology_nodes WHERE node_id = ?", (node_id.strip(),))

    def update_node_actuators(self, node_id, fan=None, pump=None, light=None):
        with self._lock, self._connect() as conn:
            if fan is not None:
                conn.execute("UPDATE topology_nodes SET fan_state = ? WHERE node_id = ?", (int(bool(fan)), node_id))
            if pump is not None:
                conn.execute("UPDATE topology_nodes SET pump_state = ? WHERE node_id = ?", (int(bool(pump)), node_id))
            if light is not None:
                conn.execute("UPDATE topology_nodes SET light_state = ? WHERE node_id = ?", (int(bool(light)), node_id))

    # ---------------- Live ESP-NOW Slaves Sync ----------------
    def sync_espnow_slaves(self, slaves_list):
        now_ms = int(time.time() * 1000)
        with self._lock, self._connect() as conn:
            active_macs = [s.get("mac", "") for s in slaves_list if s.get("mac")]
            if active_macs:
                placeholders = ",".join("?" for _ in active_macs)
                conn.execute(f"DELETE FROM espnow_slaves WHERE mac NOT IN ({placeholders})", active_macs)
            else:
                conn.execute("DELETE FROM espnow_slaves")

            used_ids = set()
            for idx, s in enumerate(slaves_list, start=1):
                mac = s.get("mac", "").strip()
                if not mac:
                    continue
                raw_id = str(s.get("id") or "").strip()
                device_id = raw_id or f"Slave-Relay-{idx:02d}"
                if device_id in used_ids:
                    device_id = f"{device_id}-{idx:02d}"
                used_ids.add(device_id)
                rs485_json = self._serialize_rs485(s.get("rs485"))
                conn.execute(
                    """
                    INSERT OR REPLACE INTO espnow_slaves (
                        mac, device_id, online, caps_mask, temperature, humidity,
                        soil_moisture, lux, co2, fan_state, fan_speed, pump_state, lcd_state, light_state, rs485_json, updated_at_ms
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        mac,
                        device_id,
                        int(bool(s.get("online", False))),
                        int(s.get("caps", 0)),
                        float(s.get("temp", 0.0)),
                        float(s.get("humi", 0.0)),
                        float(s.get("soil", 0.0)),
                        float(s.get("lux", 0.0)),
                        float(s.get("co2", 0.0)),
                        int(bool(s.get("fan", False))),
                        int(s.get("fan_speed", 100 if s.get("fan", False) else 0)),
                        int(bool(s.get("pump", False))),
                        int(bool(s.get("lcd", True))),
                        int(bool(s.get("light", False))),
                        rs485_json,
                        now_ms,
                    ),
                )

    def get_espnow_slaves(self):
        with self._lock, self._connect() as conn:
            rows = [dict(r) for r in conn.execute("SELECT * FROM espnow_slaves ORDER BY rowid ASC").fetchall()]
            seen_ids = set()
            for idx, r in enumerate(rows, start=1):
                did = r.get("device_id", "") or f"Slave-Relay-{idx:02d}"
                if did in seen_ids:
                    did = f"Slave-Relay-{idx:02d}"
                r["device_id"] = did
                seen_ids.add(did)
                r["rs485"] = self._parse_rs485(r.get("rs485_json"))
            return rows

    def update_espnow_slave_state(self, mac, fan=None, fan_speed=None, pump=None, lcd=None, light=None):
        with self._lock, self._connect() as conn:
            if fan is not None:
                conn.execute("UPDATE espnow_slaves SET fan_state = ? WHERE mac = ?", (int(bool(fan)), mac))
            if fan_speed is not None:
                spd = max(0, min(100, int(fan_speed)))
                conn.execute("UPDATE espnow_slaves SET fan_speed = ?, fan_state = ? WHERE mac = ?", (spd, int(spd > 0), mac))
            if pump is not None:
                conn.execute("UPDATE espnow_slaves SET pump_state = ? WHERE mac = ?", (int(bool(pump)), mac))
            if lcd is not None:
                conn.execute("UPDATE espnow_slaves SET lcd_state = ? WHERE mac = ?", (int(bool(lcd)), mac))
            if light is not None:
                conn.execute("UPDATE espnow_slaves SET light_state = ? WHERE mac = ?", (int(bool(light)), mac))

    # ---------------- Live System Status ----------------
    def update_system_status(
        self,
        *,
        serial_connected: bool,
        serial_ready: bool,
        serial_port: str,
        mqtt_connected: bool,
        coreiot_broker: str,
        coreiot_mode: str,
        require_hardware: bool,
        master_caps: int = 0,
        master_soil: float = 0.0,
        master_lux: float = 0.0,
        master_co2: float = 0.0,
        master_fan_state: bool = False,
        master_fan_speed: int = 0,
        master_pump_state: bool = False,
        master_lcd_state: bool = True,
        master_light_state: bool = False,
        master_rs485: dict = None,
        active_source: str = "",
        control_authority: str = "MANUAL",
    ):
        now_ms = int(time.time() * 1000)
        master_rs485_json = self._serialize_rs485(master_rs485)
        auth_val = str(control_authority or "MANUAL").strip().upper()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO system_status (
                    id, gateway_alive_ms, serial_connected, serial_ready,
                    serial_port, mqtt_connected, coreiot_broker, coreiot_mode, require_hardware,
                    master_caps, master_soil, master_lux, master_co2, master_fan_state, master_fan_speed,
                    master_pump_state, master_lcd_state, master_light_state,
                    master_rs485_json, active_source, control_authority
                ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now_ms,
                    int(bool(serial_connected)),
                    int(bool(serial_ready)),
                    serial_port or "",
                    int(bool(mqtt_connected)),
                    coreiot_broker or "",
                    coreiot_mode or "DIRECT_DEVICE",
                    int(bool(require_hardware)),
                    int(master_caps),
                    float(master_soil),
                    float(master_lux),
                    float(master_co2),
                    int(bool(master_fan_state)),
                    int(master_fan_speed),
                    int(bool(master_pump_state)),
                    int(bool(master_lcd_state)),
                    int(bool(master_light_state)),
                    master_rs485_json,
                    active_source or "",
                    auth_val,
                ),
            )

    def get_system_status(self, stale_ms=10000):
        now_ms = int(time.time() * 1000)
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM system_status WHERE id = 1").fetchone()
            if not row:
                return {
                    "gateway_online": False,
                    "age_sec": None,
                    "serial_connected": False,
                    "serial_ready": False,
                    "serial_port": "",
                    "mqtt_connected": False,
                    "coreiot_broker": "",
                    "coreiot_mode": "UNKNOWN",
                    "require_hardware": True,
                    "master_caps": 0,
                    "master_soil": 0.0,
                    "master_lux": 0.0,
                    "master_co2": 0.0,
                    "master_fan_state": False,
                    "master_fan_speed": 0,
                    "master_pump_state": False,
                    "master_lcd_state": True,
                    "master_light_state": False,
                    "master_rs485": None,
                    "active_source": "",
                    "control_authority": "MANUAL",
                }
            d = dict(row)
            age_ms = max(0, now_ms - int(d["gateway_alive_ms"]))
            gw_online = age_ms <= stale_ms
            return {
                "gateway_online": gw_online,
                "age_sec": round(age_ms / 1000.0, 1),
                "serial_connected": bool(d["serial_connected"]) and gw_online,
                "serial_ready": bool(d["serial_ready"]) and gw_online,
                "serial_port": d["serial_port"],
                "mqtt_connected": bool(d["mqtt_connected"]) and gw_online,
                "coreiot_broker": d["coreiot_broker"],
                "coreiot_mode": d["coreiot_mode"],
                "require_hardware": bool(d["require_hardware"]),
                "master_caps": int(d.get("master_caps", 0)),
                "master_soil": float(d.get("master_soil", 0.0)),
                "master_lux": float(d.get("master_lux", 0.0)),
                "master_co2": float(d.get("master_co2", 0.0)),
                "master_fan_state": bool(d.get("master_fan_state", 0)),
                "master_fan_speed": int(d.get("master_fan_speed", 0)),
                "master_pump_state": bool(d.get("master_pump_state", 0)),
                "master_lcd_state": bool(d.get("master_lcd_state", 1)),
                "master_light_state": bool(d.get("master_light_state", 0)),
                "master_rs485": self._parse_rs485(d.get("master_rs485_json")),
                "active_source": d.get("active_source", "") or "",
                "control_authority": str(d.get("control_authority") or "MANUAL").strip().upper(),
            }

    # ---------------- Irrigation Rules & Logs ----------------
    def get_irrigation_rules(self):
        with self._lock, self._connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM irrigation_rules ORDER BY id DESC").fetchall()]

    def upsert_irrigation_rule(
        self,
        *,
        name,
        target_mac,
        moisture_threshold=40.0,
        duration_sec=10,
        cooldown_min=15,
        schedule_time="07:00",
        schedule_enabled=False,
        auto_mode=True,
        enabled=True,
    ):
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO irrigation_rules (
                    name, target_mac, moisture_threshold, duration_sec, cooldown_min,
                    schedule_time, schedule_enabled, auto_mode, enabled, last_triggered_ms, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    name.strip(),
                    target_mac.strip(),
                    float(moisture_threshold),
                    int(duration_sec),
                    int(cooldown_min),
                    schedule_time.strip(),
                    int(bool(schedule_enabled)),
                    int(bool(auto_mode)),
                    int(bool(enabled)),
                    now_str,
                ),
            )
            return cur.lastrowid

    def toggle_irrigation_rule(self, rule_id, enabled):
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE irrigation_rules SET enabled = ? WHERE id = ?", (int(bool(enabled)), int(rule_id)))

    def delete_irrigation_rule(self, rule_id):
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM irrigation_rules WHERE id = ?", (int(rule_id),))

    def mark_rule_triggered(self, rule_id, ts_ms=None):
        ts_ms = ts_ms or int(time.time() * 1000)
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE irrigation_rules SET last_triggered_ms = ? WHERE id = ?", (ts_ms, int(rule_id)))

    def record_irrigation_log(self, rule_name, target_mac, trigger_reason, moisture_pct, duration_sec, water_estimate_ml, status):
        ts_ms = int(time.time() * 1000)
        ts_str = datetime.fromtimestamp(ts_ms / 1000.0).strftime("%Y-%m-%d %H:%M:%S")
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO irrigation_logs (
                    ts_ms, timestamp_str, rule_name, target_mac, trigger_reason,
                    moisture_pct, duration_sec, water_estimate_ml, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (ts_ms, ts_str, rule_name, target_mac, trigger_reason, moisture_pct, int(duration_sec), float(water_estimate_ml), status),
            )

    def get_irrigation_logs(self, limit=100):
        with self._lock, self._connect() as conn:
            return [
                dict(r)
                for r in conn.execute("SELECT * FROM irrigation_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            ]

    # ---------------- Preferences ----------------
    def get_preference(self, key, default=None):
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT pref_value FROM system_preferences WHERE pref_key = ?", (key,)).fetchone()
            return row["pref_value"] if row else default

    def set_preference(self, key, value):
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO system_preferences (pref_key, pref_value) VALUES (?, ?)",
                (key, str(value)),
            )

    # ---------------- Multi-Zone Management ----------------
    def get_zones(self):
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM zones ORDER BY CASE WHEN zone_id='ZONE_A' THEN 0 ELSE 1 END, zone_id ASC").fetchall()
            return [dict(r) for r in rows]

    def get_zone(self, zone_id: str):
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM zones WHERE zone_id = ?", (zone_id,)).fetchone()
            return dict(row) if row else None

    def upsert_zone(
        self,
        *,
        zone_id: str,
        name: str,
        crop_profile: str = "General Greenhouse",
        temp_high: float = 33.0,
        temp_low: float = 18.0,
        humi_high: float = 88.0,
        humi_low: float = 45.0,
        vpd_high: float = 1.80,
        vpd_low: float = 0.45,
        fusion_mode: str = "auto",
    ):
        zid = str(zone_id).strip().upper().replace(" ", "_") or "ZONE_A"
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO zones (
                    zone_id, name, crop_profile, temp_high, temp_low,
                    humi_high, humi_low, vpd_high, vpd_low, fusion_mode
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    zid,
                    str(name).strip() or zid,
                    str(crop_profile),
                    float(temp_high),
                    float(temp_low),
                    float(humi_high),
                    float(humi_low),
                    float(vpd_high),
                    float(vpd_low),
                    str(fusion_mode or "auto"),
                ),
            )
            return zid

    def delete_zone(self, zone_id: str) -> bool:
        if zone_id == "ZONE_A":
            return False
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE node_zone_map SET zone_id = 'ZONE_A' WHERE zone_id = ?", (zone_id,))
            conn.execute("DELETE FROM zones WHERE zone_id = ?", (zone_id,))
            return True

    def get_node_zone_map(self) -> dict:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT node_id, zone_id FROM node_zone_map").fetchall()
            return {r["node_id"]: r["zone_id"] for r in rows}

    def get_node_zone(self, node_id: str) -> str:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT zone_id FROM node_zone_map WHERE node_id = ?", (node_id,)).fetchone()
            return row["zone_id"] if row else "ZONE_A"

    def set_node_zone(self, node_id: str, zone_id: str):
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO node_zone_map (node_id, zone_id) VALUES (?, ?)",
                (str(node_id).strip(), str(zone_id).strip() or "ZONE_A"),
            )

    # ---------------- Analytics Helpers ----------------
    def get_telemetry_history_limit(self, limit=2000):
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM telemetry_history ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in reversed(rows)]
