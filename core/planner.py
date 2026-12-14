# -*- coding: utf-8 -*-
"""路况预测服务 + 路径规划（最短时间 / 低碳 / 均衡三方案）。"""
import math
import os

import numpy as np

from . import roadnet
from .lstm import LSTM

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
SCALE = 70.0
WINDOW = 6
CO2_PER_KM = 0.26   # 轻型货车每公里碳排放（kg），用于低碳目标

_model = None


def load_model():
    global _model
    if _model is None:
        _model = LSTM(input_size=4, hidden_size=16)
        _model.load(np.load(os.path.join(DATA_DIR, "lstm_weights.npz")))
    return _model


def predict_next_speeds(net, series, upto):
    """预测 upto 时刻（不含）之后一小时各路段速度，返回 {edge_id: km/h}。"""
    return predict_steps(net, series, upto, steps=1)[0]["speeds"]


def predict_steps(net, series, upto, steps=3):
    """滚动预测未来 steps 小时，返回 [{hour, avg_speed, speeds}, ...]。"""
    model = load_model()
    edges = net["edges"]
    buf = {e["id"]: [series[e["id"]][upto - WINDOW + k] / SCALE for k in range(WINDOW)]
           for e in edges}
    out = []
    for s in range(steps):
        hour = (upto + s) % 24
        X = np.zeros((len(edges), WINDOW, 4), dtype=np.float32)
        for i, e in enumerate(edges):
            for k in range(WINDOW):
                X[i, k] = [buf[e["id"]][k],
                           math.sin(2 * math.pi * hour / 24),
                           math.cos(2 * math.pi * hour / 24),
                           0.0]
        pred, _ = model.forward(X)
        speeds = {e["id"]: float(pred[i]) * SCALE for i, e in enumerate(edges)}
        vals = list(speeds.values())
        out.append({"hour": hour,
                    "avg_speed": round(sum(vals) / len(vals), 1),
                    "min_speed": round(min(vals), 1),
                    "speeds": speeds})
        for i, e in enumerate(edges):
            buf[e["id"]] = buf[e["id"]][1:] + [float(pred[i])]
    return out


class Router:
    """在给定路况下，按不同目标做最短路径。"""

    def __init__(self, net, speeds, mode="balanced"):
        self.net = net
        self.speeds = speeds
        self.adj = roadnet.build_adjacency(net)
        self.mode = mode

    def _minutes(self, length, speed):
        return length / max(speed, 5.0) * 60.0

    def weight_fn(self, edge):
        speed = self.speeds.get(edge["edge_id"], edge["speed"])
        minutes = self._minutes(edge["length"], speed)
        carbon = edge["length"] * CO2_PER_KM
        if self.mode == "fastest":
            return minutes
        if self.mode == "green":
            return minutes * 0.05 + carbon * 1.0
        return minutes * 0.5 + carbon * 2.0   # balanced

    def route(self, start, goal):
        cost, path = roadnet.dijkstra(self.adj, start, goal, self.weight_fn)
        if path is None:
            return None
        dist = 0.0
        minutes = 0.0
        for u, v in zip(path, path[1:]):
            for to, length, speed, eid in self.adj[u]:
                if to == v:
                    s = self.speeds.get(eid, speed)
                    dist += length
                    minutes += self._minutes(length, s)
                    break
        return {
            "path": path,
            "geometry": roadnet.path_geometry(self.net, path),
            "distance_km": round(dist, 2),
            "minutes": round(minutes, 1),
            "co2_kg": round(dist * CO2_PER_KM, 2),
        }


def plan_alternatives(net, speeds, start, goal):
    """对同一 OD 生成三种方案，供调度员对比。"""
    names = {
        "fastest": "最快路径",
        "green": "低碳路径",
        "balanced": "均衡路径",
    }
    out = []
    for mode in ("fastest", "green", "balanced"):
        r = Router(net, speeds, mode).route(start, goal)
        if r:
            r["mode"] = mode
            r["name"] = names[mode]
            out.append(r)
    return out
