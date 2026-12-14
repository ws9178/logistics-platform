# -*- coding: utf-8 -*-
"""SQLite 数据层：订单、车辆、调度方案的存取。"""
import csv
import io
import json
import os
import random
import sqlite3
from datetime import datetime

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
DB_PATH = os.path.join(DATA_DIR, "logistics.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    order_no     TEXT PRIMARY KEY,
    address      TEXT NOT NULL,
    node         TEXT NOT NULL,
    contact      TEXT,
    phone        TEXT,
    window_start INTEGER NOT NULL,
    window_end   INTEGER NOT NULL,
    weight       REAL NOT NULL,
    volume       REAL NOT NULL,
    temp_type    INTEGER NOT NULL DEFAULT 0,
    status       TEXT NOT NULL DEFAULT '待调度',
    created_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS vehicles (
    id       TEXT PRIMARY KEY,
    plate    TEXT NOT NULL,
    type     TEXT NOT NULL,
    cap_kg   REAL NOT NULL,
    cap_m3   REAL NOT NULL,
    status   TEXT NOT NULL DEFAULT '空闲'
);
CREATE TABLE IF NOT EXISTS plans (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    payload    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS import_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_no   TEXT NOT NULL,
    created_at TEXT NOT NULL,
    order_nos  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    operator   TEXT NOT NULL,
    action     TEXT NOT NULL,
    detail     TEXT
);
"""

# 系统默认参数（可在「系统设置」中修改）
DEFAULT_SETTINGS = {
    "co2_per_km": "0.26",            # kg CO2 / km
    "fuel_price": "7.60",            # 元 / L
    "fuel_per_km": "0.12",           # L / km
    "labor_per_vehicle": "300",      # 元 / 车 / 天
    "depreciation_per_km": "0.80",   # 元 / km
    "service_min": "5",              # 每站服务分钟
    "late_penalty": "5000",          # 超时惩罚权重
    "departure_hour": "8",           # 默认发车小时
}


def connect():
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(force=False):
    conn = connect()
    conn.executescript(SCHEMA)
    # 兼容旧库：补充 driver 字段
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(vehicles)")]
    if "driver" not in cols:
        conn.execute("ALTER TABLE vehicles ADD COLUMN driver TEXT DEFAULT ''")
        for vid, name in {"V1": "王建国", "V2": "李强", "V3": "张伟",
                          "V4": "刘洋", "V5": "陈磊", "V6": "赵敏"}.items():
            conn.execute("UPDATE vehicles SET driver=? WHERE id=?", (name, vid))
    if force:
        conn.execute("DELETE FROM orders")
        conn.execute("DELETE FROM vehicles")
        conn.execute("DELETE FROM plans")
        conn.execute("DELETE FROM import_log")
        conn.execute("DELETE FROM audit_log")
        conn.execute("DELETE FROM settings")
    n = conn.execute("SELECT COUNT(*) AS c FROM orders").fetchone()["c"]
    if n == 0:
        _seed(conn)
    conn.commit()
    conn.close()


def _seed(conn):
    from . import roadnet
    net = roadnet.load_network()
    nodes = [n["id"] for n in net["nodes"]]
    names = {n["id"]: n["name"] for n in net["nodes"]}
    rng = random.Random(2024)
    windows = [(8 * 60, 12 * 60), (9 * 60, 13 * 60), (13 * 60, 17 * 60), (14 * 60, 18 * 60)]
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for i in range(1, 31):
        node = rng.choice(nodes)
        if i <= 2:            # 初始数据固定包含武汉理工大学，方便演示
            node = "N25"
        ws, we = rng.choice(windows)
        conn.execute(
            "INSERT INTO orders(order_no,address,node,contact,phone,window_start,window_end,"
            "weight,volume,temp_type,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (f"ORD{i:04d}", f"{names.get(node, node)} {rng.randint(1, 99)} 号", node,
             f"客户{i}", f"138****{rng.randint(1000, 9999)}", ws, we,
             round(rng.uniform(5, 180), 1), round(rng.uniform(0.05, 1.2), 2),
             rng.choice([0, 0, 0, 1, 2]), "待调度", now))
    vehicles = [
        ("V1", "鄂A·10001", "van", 800, 3.0, "王建国"),
        ("V2", "鄂A·10002", "van", 800, 3.0, "李强"),
        ("V3", "鄂A·10003", "truck", 1500, 8.0, "张伟"),
        ("V4", "鄂A·10004", "cold", 1000, 5.0, "刘洋"),
        ("V5", "鄂A·10005", "truck", 1500, 8.0, "陈磊"),
        ("V6", "鄂A·10006", "cold", 1000, 5.0, "赵敏"),
    ]
    for v in vehicles:
        conn.execute("INSERT INTO vehicles(id,plate,type,cap_kg,cap_m3,driver) VALUES(?,?,?,?,?,?)", v)
    for k, val in DEFAULT_SETTINGS.items():
        conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, val))


def list_orders():
    conn = connect()
    rows = [dict(r) for r in conn.execute("SELECT * FROM orders ORDER BY order_no")]
    conn.close()
    return rows


def list_vehicles():
    conn = connect()
    rows = [dict(r) for r in conn.execute("SELECT * FROM vehicles ORDER BY id")]
    conn.close()
    return rows


def save_plan(payload):
    conn = connect()
    conn.execute("INSERT INTO plans(created_at,payload) VALUES(?,?)",
                 (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), json.dumps(payload, ensure_ascii=False)))
    pid = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    conn.commit()
    conn.close()
    return pid


def latest_plan():
    conn = connect()
    row = conn.execute("SELECT * FROM plans ORDER BY id DESC LIMIT 1").fetchone()
    conn.close()
    if not row:
        return None
    return json.loads(row["payload"])


def import_orders_csv(text):
    """导入 CSV：order_no,address,node,window_start,window_end,weight,volume,temp_type"""
    ok, errors = 0, []
    inserted = []
    text = (text or "").lstrip("\ufeff")          # 去掉 Excel 保存时带的 BOM
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames:
        reader.fieldnames = [f.strip().lstrip("\ufeff") for f in reader.fieldnames]
    required = {"order_no", "node", "window_start", "window_end", "weight", "volume"}
    missing = required - set(reader.fieldnames or [])
    if missing:
        return {"ok": 0, "errors": [{"row": 1, "reason": "缺少列：" + "、".join(sorted(missing))}]}
    conn = connect()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    from . import roadnet as _rn
    valid_nodes = {n["id"] for n in _rn.load_network()["nodes"]}
    for i, row in enumerate(reader, start=2):
        try:
            row = {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k}
            order_no = (row.get("order_no") or "").strip()
            node = (row.get("node") or "").strip()
            if not order_no or not node:
                raise ValueError("订单号或站点为空")
            if node not in valid_nodes:
                raise ValueError(f"站点 {node} 不存在（可用 N00~N24）")
            ws = _parse_min(row.get("window_start"))
            we = _parse_min(row.get("window_end"))
            if we <= ws:
                raise ValueError("时间窗非法")
            weight = float(row.get("weight") or 0)
            volume = float(row.get("volume") or 0)
            if weight <= 0 or weight > 1500:
                raise ValueError("重量越界")
            if volume <= 0 or volume > 8:
                raise ValueError("体积越界")
            cur = conn.execute(
                "INSERT OR IGNORE INTO orders(order_no,address,node,contact,phone,"
                "window_start,window_end,weight,volume,temp_type,status,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (order_no, row.get("address") or node, node, row.get("contact") or "",
                 row.get("phone") or "", ws, we, weight, volume,
                 int(row.get("temp_type") or 0), "待调度", now))
            if cur.rowcount > 0:          # 真正插入的才计入，重复订单不算
                inserted.append(order_no)
                ok += 1
        except Exception as e:
            errors.append({"row": i, "reason": str(e)})

    batch_no = None
    if inserted:
        batch_no = "IMP" + datetime.now().strftime("%Y%m%d%H%M%S")
        conn.execute("INSERT INTO import_log(batch_no,created_at,order_nos) VALUES(?,?,?)",
                     (batch_no, now, ",".join(inserted)))
    conn.commit()
    conn.close()
    return {"ok": ok, "errors": errors, "batch_no": batch_no}


def undo_last_import():
    """撤销最近一次 CSV 导入：删除该批次插入的订单。"""
    conn = connect()
    row = conn.execute("SELECT * FROM import_log ORDER BY id DESC LIMIT 1").fetchone()
    if not row:
        conn.close()
        return {"deleted": 0, "message": "没有可撤销的导入记录"}
    nos = [n for n in row["order_nos"].split(",") if n]
    placeholders = ",".join("?" for _ in nos)
    cur = conn.execute(f"DELETE FROM orders WHERE order_no IN ({placeholders})", nos)
    conn.execute("DELETE FROM import_log WHERE id=?", (row["id"],))
    conn.commit()
    conn.close()
    return {"deleted": cur.rowcount, "batch_no": row["batch_no"],
            "message": f"已撤销批次 {row['batch_no']}，删除 {cur.rowcount} 条订单"}


def _parse_min(s):
    s = (s or "").strip()
    if ":" in s:
        h, m = s.split(":")[:2]
        return int(h) * 60 + int(m)
    return int(float(s))


# ---------------- 系统设置 ----------------
def get_settings():
    conn = connect()
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    conn.close()
    data = dict(DEFAULT_SETTINGS)
    data.update({r["key"]: r["value"] for r in rows})
    return data


def save_settings(data):
    conn = connect()
    for k, v in data.items():
        if k in DEFAULT_SETTINGS:
            conn.execute(
                "INSERT INTO settings(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, str(v)))
    conn.commit()
    conn.close()
    return get_settings()


# ---------------- 操作日志 ----------------
def log_action(operator, action, detail=""):
    conn = connect()
    conn.execute("INSERT INTO audit_log(created_at,operator,action,detail) VALUES(?,?,?,?)",
                 (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), operator, action, detail))
    conn.commit()
    conn.close()


def list_logs(limit=100):
    conn = connect()
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))]
    conn.close()
    return rows


# ---------------- 订单与客户 ----------------
def delete_order(order_no):
    conn = connect()
    cur = conn.execute("DELETE FROM orders WHERE order_no=?", (order_no,))
    conn.commit()
    conn.close()
    return cur.rowcount


def add_order(data):
    """插入一条订单（动态插单用）。"""
    conn = connect()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "INSERT OR REPLACE INTO orders(order_no,address,node,contact,phone,"
        "window_start,window_end,weight,volume,temp_type,status,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (data["order_no"], data.get("address", ""), data["node"], data.get("contact", ""),
         data.get("phone", ""), data["window_start"], data["window_end"],
         data["weight"], data["volume"], data.get("temp_type", 0), "待调度", now))
    conn.commit()
    conn.close()


def list_customers():
    conn = connect()
    rows = [dict(r) for r in conn.execute(
        "SELECT contact, phone, COUNT(*) AS order_count, "
        "SUM(weight) AS total_weight, MAX(created_at) AS last_order "
        "FROM orders GROUP BY contact, phone ORDER BY order_count DESC")]
    conn.close()
    return rows
