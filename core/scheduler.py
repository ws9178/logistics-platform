# -*- coding: utf-8 -*-
"""车辆调度：容量约束下的订单分配 + 插入式排线 + 2-opt 改进。"""
from .planner import Router

SERVICE_MIN = 5.0      # 每个站点服务时长
DAY_START = 8 * 60     # 早 8:00 出发
VEHICLE_CO2_FACTOR = {"van": 1.0, "truck": 1.45, "cold": 1.2}


class Scheduler:
    def __init__(self, net, speeds, depot="N00", service_min=SERVICE_MIN, late_penalty=5000.0):
        self.net = net
        self.speeds = speeds
        self.depot = depot
        self.service_min = float(service_min)
        self.late_penalty = float(late_penalty)
        self.router = Router(net, speeds, "fastest")
        self._cache = {}

    def travel(self, u, v):
        """返回 (分钟, 公里)。"""
        key = (u, v)
        if key not in self._cache:
            r = self.router.route(u, v)
            if r is None:
                self._cache[key] = (1e9, 0.0)
            else:
                self._cache[key] = (r["minutes"], r["distance_km"])
        return self._cache[key]

    def _insert_cost(self, route_nodes, order_node):
        best = (1e18, 0)
        seq = [self.depot] + route_nodes + [self.depot]
        for i in range(len(seq) - 1):
            a, b = seq[i], seq[i + 1]
            add = self.travel(a, order_node)[0] + self.travel(order_node, b)[0] - self.travel(a, b)[0]
            if add < best[0]:
                best = (add, i)
        return best

    def _late_in(self, route_orders, day_start=DAY_START):
        """估算某条路线的超时订单数，用于分配时惩罚。"""
        t = day_start
        prev = self.depot
        late = 0
        for o in route_orders:
            mins, _ = self.travel(prev, o["node"])
            t += mins
            if t > o["window_end"]:
                late += 1
            t = max(t, o["window_start"]) + self.service_min
            prev = o["node"]
        return late

    def assign(self, orders, vehicles):
        """贪心插入：按时间窗截止时间排序，逐单插入“行驶代价 + 超时惩罚”最小的位置。"""
        routes = {v["id"]: [] for v in vehicles}
        load = {v["id"]: [0.0, 0.0] for v in vehicles}
        by_id = {v["id"]: v for v in vehicles}
        unassigned = []

        for o in sorted(orders, key=lambda x: x["window_end"]):
            best = None          # (cost, vid, pos)
            for v in vehicles:
                cap = by_id[v["id"]]
                if load[v["id"]][0] + o["weight"] > cap["cap_kg"]:
                    continue
                if load[v["id"]][1] + o["volume"] > cap["cap_m3"]:
                    continue
                cur = routes[v["id"]]
                for pos in range(len(cur) + 1):
                    cand = cur[:pos] + [o] + cur[pos:]
                    cost = self._route_cost(cand) + self.late_penalty * self._late_in(cand)
                    if best is None or cost < best[0]:
                        best = (cost, v["id"], pos)
            if best is None:
                unassigned.append(o)
                continue
            _, vid, pos = best
            routes[vid].insert(pos, o)
            load[vid][0] += o["weight"]
            load[vid][1] += o["volume"]
        return routes, load, unassigned

    def _route_cost(self, route_orders):
        seq = [self.depot] + [o["node"] for o in route_orders] + [self.depot]
        return sum(self.travel(a, b)[0] for a, b in zip(seq, seq[1:]))

    def two_opt(self, seq, rounds=40):
        """对节点序列做 2-opt，缩短总行驶时间。"""
        best = [self.depot] + seq + [self.depot]
        improved = True
        it = 0
        while improved and it < rounds:
            improved = False
            it += 1
            for i in range(1, len(best) - 2):
                for j in range(i + 1, len(best) - 1):
                    a, b = best[i - 1], best[i]
                    c, d = best[j], best[j + 1]
                    old = self.travel(a, b)[0] + self.travel(c, d)[0]
                    new = self.travel(a, c)[0] + self.travel(b, d)[0]
                    if new + 1e-6 < old:
                        best[i:j + 1] = reversed(best[i:j + 1])
                        improved = True
        return best[1:-1]

    def build_plan(self, orders, vehicles, day_start=DAY_START):
        routes, load, unassigned = self.assign(orders, vehicles)
        by_id = {v["id"]: v for v in vehicles}
        result = []
        for vid, seq in routes.items():
            if not seq:
                continue
            seq = self.two_opt([o["node"] for o in seq])
            # 按节点顺序恢复订单对象（同节点多单按原顺序）
            pool = list(seq)
            ordered = []
            remaining = list(routes[vid])
            for node in pool:
                for k, o in enumerate(remaining):
                    if o["node"] == node:
                        ordered.append(o)
                        remaining.pop(k)
                        break
            t = day_start
            prev = self.depot
            dist_total = 0.0
            stops = []
            late = 0
            for o in ordered:
                mins, km = self.travel(prev, o["node"])
                t += mins
                dist_total += km
                arrive = t
                wait = max(0.0, o["window_start"] - arrive)
                t = arrive + wait
                if t > o["window_end"]:
                    late += 1
                stops.append({
                    "order_no": o["order_no"],
                    "node": o["node"],
                    "address": o["address"],
                    "arrive": _fmt(t),
                    "window": f"{_fmt(o['window_start'])}-{_fmt(o['window_end'])}",
                    "late": t > o["window_end"],
                })
                t += self.service_min
                prev = o["node"]
            back, km = self.travel(prev, self.depot)
            t += back
            dist_total += km
            v = by_id[vid]
            carbon = dist_total * 0.26 * VEHICLE_CO2_FACTOR.get(v["type"], 1.0)
            result.append({
                "vehicle_id": vid,
                "plate": v["plate"],
                "driver": v.get("driver", ""),
                "type": v["type"],
                "stops": stops,
                "order_count": len(stops),
                "distance_km": round(dist_total, 2),
                "duration_min": round(t - day_start, 1),
                "finish": _fmt(t),
                "co2_kg": round(carbon, 2),
                "load_kg": round(load[vid][0], 1),
                "cap_kg": v["cap_kg"],
                "late_count": late,
            })
        return {"routes": result, "unassigned": unassigned}


def _fmt(minutes):
    minutes = int(round(minutes))
    return f"{minutes // 60:02d}:{minutes % 60:02d}"
