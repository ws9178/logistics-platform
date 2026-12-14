# -*- coding: utf-8 -*-
"""业务编排：预测 → 调度 → 成本核算 → 指标 → 轨迹 → 导出。"""
import csv
import io
import math
import os
import random
from datetime import datetime

from . import db, llm, planner, roadnet
from .scheduler import Scheduler

DEMO_HOUR = 7 * 24 + 9          # 第 8 天上午 9 点


def roadnet_traffic():
    from . import traffic
    return traffic.load_traffic()


def _num(settings, key, default):
    try:
        return float(settings.get(key, default))
    except (TypeError, ValueError):
        return float(default)


def load_context(hour_index):
    net = roadnet.load_network()
    series = roadnet_traffic()
    speeds = planner.predict_next_speeds(net, series, hour_index)
    return net, series, speeds


def _node_pos(net):
    return {n["id"]: (n["lng"], n["lat"], n["name"]) for n in net["nodes"]}


def _route_geometry(net, speeds, stops):
    router = planner.Router(net, speeds, "fastest")
    depot = "N00"
    pts = []
    seq = [depot] + [s["node"] for s in stops] + [depot]
    for u, v in zip(seq, seq[1:]):
        r = router.route(u, v)
        if r:
            pts.extend(r["geometry"])
    return pts


def route_cost(route, settings):
    """单条路线的成本构成（元）。"""
    km = route["distance_km"]
    fuel = km * _num(settings, "fuel_per_km", 0.12) * _num(settings, "fuel_price", 7.6)
    dep = km * _num(settings, "depreciation_per_km", 0.8)
    labor = _num(settings, "labor_per_vehicle", 300)
    return {
        "fuel": round(fuel, 2),
        "depreciation": round(dep, 2),
        "labor": round(labor, 2),
        "total": round(fuel + dep + labor, 2),
    }


def summarize(plan, orders, vehicles):
    routes = plan["routes"]
    total_km = round(sum(r["distance_km"] for r in routes), 2)
    total_co2 = round(sum(r["co2_kg"] for r in routes), 2)
    total_cost = round(sum(r.get("cost", {}).get("total", 0) for r in routes), 2)
    late = sum(r["late_count"] for r in routes)
    served = sum(r["order_count"] for r in routes)
    last_finish = max((r["finish"] for r in routes), default="--:--")
    used = {r["vehicle_id"] for r in routes}
    cap = sum(v["cap_kg"] for v in vehicles if v["id"] in used)
    load = sum(r["load_kg"] for r in routes)
    return {
        "total_km": total_km,
        "total_co2": total_co2,
        "co2_per_km": round(total_co2 / total_km, 3) if total_km else 0,
        "total_cost": total_cost,
        "cost_per_order": round(total_cost / served, 2) if served else 0,
        "late_count": late,
        "on_time_rate": round((served - late) / served * 100, 1) if served else 0,
        "order_count": served,
        "vehicle_count": len(routes),
        "load_rate": round(load / cap * 100, 1) if cap else 0,
        "last_finish": last_finish,
    }


def run_dispatch(hour_index=DEMO_HOUR, use_llm=True, operator="system", log=True):
    settings = db.get_settings()
    net, series, speeds = load_context(hour_index)
    orders = db.list_orders()
    vehicles = db.list_vehicles()

    sched = Scheduler(net, speeds,
                      service_min=_num(settings, "service_min", 5),
                      late_penalty=_num(settings, "late_penalty", 5000))
    day_start = int(_num(settings, "departure_hour", 8) * 60)
    plan = sched.build_plan(orders, vehicles, day_start=day_start)

    pos = _node_pos(net)
    for r in plan["routes"]:
        for s in r["stops"]:
            lng, lat, _ = pos[s["node"]]
            s["lng"], s["lat"] = lng, lat
        r["geometry"] = _route_geometry(net, speeds, r["stops"])
        r["cost"] = route_cost(r, settings)

    metrics = summarize(plan, orders, vehicles)

    steps = planner.predict_steps(net, series, hour_index, steps=3)
    forecast = {
        "hour": hour_index % 24,
        "avg_speed": steps[0]["avg_speed"],
        "min_speed": steps[0]["min_speed"],
        "max_speed": round(max(steps[0]["speeds"].values()), 1),
        "slow_edges": sorted(steps[0]["speeds"].items(), key=lambda kv: kv[1])[:5],
        "series": [{"hour": s["hour"], "avg_speed": s["avg_speed"]} for s in steps],
    }

    # 选一个离配送中心最远的地标作为方案对比的终点
    depot = next((n for n in net["nodes"] if n["id"] == "N00"), net["nodes"][0])
    dest = max((n for n in net["nodes"] if n["id"] != "N00"),
               key=lambda n: roadnet._haversine(depot["lat"], depot["lng"], n["lat"], n["lng"]))
    alternatives = planner.plan_alternatives(net, speeds, "N00", dest["id"])

    payload = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "settings": settings,
        "metrics": metrics,
        "routes": plan["routes"],
        "unassigned": [{"order_no": o["order_no"], "node": o["node"]} for o in plan["unassigned"]],
        "forecast": forecast,
        "alternatives": alternatives,
        "od": {"from": depot["name"], "to": dest["name"]},
        "network": {"nodes": net["nodes"], "edges": net["edges"]},
    }
    if use_llm:
        payload["explain"] = llm.explain_plan(plan, metrics)
    db.save_plan({k: payload[k] for k in ("generated_at", "metrics", "routes", "forecast")})
    if log:
        db.log_action(operator, "生成调度方案",
                      f"{metrics['vehicle_count']} 车 / {metrics['order_count']} 单 / "
                      f"{metrics['total_km']} km / {metrics['total_cost']} 元")
    return payload


def insert_order(data, operator="调度员"):
    """动态插单：插入一条订单后重新计算，并返回前后对比。"""
    order_no = (data.get("order_no") or "").strip()
    node = (data.get("node") or "").strip()
    if not order_no or not node:
        raise ValueError("订单号与站点不能为空")
    if not any(n["id"] == node for n in roadnet.load_network()["nodes"]):
        raise ValueError(f"站点 {node} 不存在，请从下拉框中选择")
    weight = float(data.get("weight") or 0)
    volume = float(data.get("volume") or 0)
    if weight <= 0 or weight > 1500:
        raise ValueError("重量需在 (0, 1500] kg")
    if volume <= 0 or volume > 8:
        raise ValueError("体积需在 (0, 8] m³")
    ws = _to_min(data.get("window_start", "09:00"))
    we = _to_min(data.get("window_end", "13:00"))
    if we <= ws:
        raise ValueError("时间窗非法")

    before = db.latest_plan()
    db.add_order({
        "order_no": order_no, "address": data.get("address") or f"{node} 临时插单",
        "node": node, "window_start": ws, "window_end": we,
        "weight": weight, "volume": volume,
        "temp_type": int(data.get("temp_type") or 0),
    })
    after = run_dispatch(operator=operator, log=False)
    db.log_action(operator, "动态插单", f"{order_no} → {node}")
    diff = None
    if before:
        bm, am = before.get("metrics", {}), after["metrics"]
        diff = {k: round(am.get(k, 0) - bm.get(k, 0), 2)
                for k in ("total_km", "total_co2", "total_cost", "late_count", "order_count")}
    return {"plan": after, "diff": diff}


def _to_min(s):
    s = str(s or "").strip()
    if ":" in s:
        h, m = s.split(":")[:2]
        return int(h) * 60 + int(m)
    return int(float(s))


# ---------------- 轨迹回放 ----------------
def _point_seg_dist(p, a, b):
    """点到线段距离（经纬度近似为平面，单位 km）。"""
    px, py = p
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return _dist(p, a)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return _dist(p, (ax + t * dx, ay + t * dy))


def _dist(a, b):
    return math.hypot((a[0] - b[0]) * 96.0, (a[1] - b[1]) * 111.0)


def simulate_track(route, settings, seed=7):
    """沿规划路线模拟 GPS 轨迹，并给出偏差告警。"""
    geo = route.get("geometry") or []
    if len(geo) < 2:
        return {"points": [], "alerts": []}
    rng = random.Random(seed + len(geo))
    duration = max(1.0, route.get("duration_min", 60))
    n = 60
    points, alerts = [], []
    for i in range(n + 1):
        p = i / n
        if p >= 1.0:
            seg, local = len(geo) - 2, 1.0
        else:
            pos = p * (len(geo) - 1)
            seg = min(len(geo) - 2, int(pos))
            local = pos - seg
        a, b = geo[seg], geo[seg + 1]
        lng = a[0] + (b[0] - a[0]) * local
        lat = a[1] + (b[1] - a[1]) * local
        # 模拟偶发偏移（约 6% 的采样点出现 0.2~0.5 km 偏差）
        dev = 0.0
        if rng.random() < 0.06:
            dev = rng.uniform(0.2, 0.5)
            ang = rng.uniform(0, 2 * math.pi)
            lng += dev / 96.0 * math.cos(ang)
            lat += dev / 111.0 * math.sin(ang)
        points.append({"t": round(p * duration, 1), "lng": round(lng, 6), "lat": round(lat, 6),
                       "deviation": round(dev, 2)})
        if dev >= 0.3:
            alerts.append({"t": round(p * duration, 1), "type": "路线偏移",
                           "detail": f"偏离规划路线约 {dev:.2f} km"})
    return {"points": points, "alerts": alerts[:8]}


def track(vehicle_id):
    plan = db.latest_plan()
    if not plan:
        return {"error": "请先生成调度方案"}
    routes = plan.get("routes", [])
    route = next((r for r in routes if r["vehicle_id"] == vehicle_id), None)
    if not route:
        return {"error": f"未找到车辆 {vehicle_id}"}
    settings = db.get_settings()
    data = simulate_track(route, settings)
    data["route"] = route
    return data


# ---------------- 导出 ----------------
def export_routes_csv():
    plan = db.latest_plan()
    if not plan:
        return "order_no,vehicle,plate,seq,arrive,window,late\n", 0
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["车牌", "司机", "序号", "订单号", "站点", "时窗", "到达", "是否超时",
                "里程km", "碳排kg"])
    n = 0
    for r in plan.get("routes", []):
        for i, s in enumerate(r.get("stops", []), 1):
            w.writerow([r.get("plate"), r.get("driver", ""), i, s["order_no"], s["node"],
                        s["window"], s["arrive"], "是" if s.get("late") else "否",
                        r.get("distance_km"), r.get("co2_kg")])
            n += 1
    return buf.getvalue(), n


def export_orders_csv():
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["order_no", "address", "node", "window_start", "window_end",
                "weight", "volume", "temp_type", "status"])
    orders = db.list_orders()
    for o in orders:
        w.writerow([o["order_no"], o["address"], o["node"],
                    _fmt(o["window_start"]), _fmt(o["window_end"]),
                    o["weight"], o["volume"], o["temp_type"], o["status"]])
    return buf.getvalue(), len(orders)


def _fmt(minutes):
    minutes = int(round(minutes))
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def driver_stats():
    plan = db.latest_plan()
    if not plan:
        return []
    out = []
    for r in plan.get("routes", []):
        out.append({
            "driver": r.get("driver", ""),
            "plate": r["plate"],
            "orders": r["order_count"],
            "km": r["distance_km"],
            "co2": r["co2_kg"],
            "on_time": r["order_count"] - r["late_count"],
            "on_time_rate": round((r["order_count"] - r["late_count"]) / r["order_count"] * 100, 1)
            if r["order_count"] else 0,
            "cost": r.get("cost", {}).get("total", 0),
        })
    return out


def ask(question):
    plan = db.latest_plan()
    if not plan:
        plan = run_dispatch(use_llm=False)
    context = {
        "metrics": plan.get("metrics", {}),
        "routes": [{"plate": r["plate"], "orders": r["order_count"], "km": r["distance_km"],
                    "co2": r["co2_kg"]} for r in plan.get("routes", [])],
    }
    return llm.answer(question, context)
