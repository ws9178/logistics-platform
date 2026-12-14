# -*- coding: utf-8 -*-
"""路况数据生成：24 小时拥堵规律 + 随机扰动，产出逐小时路段车速。"""
import csv
import math
import os
import random

from .roadnet import DATA_DIR

# 每个整点的速度系数（相对自由流速度），体现早晚高峰
HOUR_RATIO = {
    0: 0.94, 1: 0.96, 2: 0.97, 3: 0.97, 4: 0.96, 5: 0.92,
    6: 0.82, 7: 0.62, 8: 0.55, 9: 0.60, 10: 0.74, 11: 0.78,
    12: 0.70, 13: 0.72, 14: 0.80, 15: 0.83, 16: 0.78, 17: 0.58,
    18: 0.52, 19: 0.60, 20: 0.74, 21: 0.82, 22: 0.88, 23: 0.92,
}


def speed_at(free_speed, hour, rng, noise=0.05):
    """某路段在某小时的速度（km/h）。"""
    ratio = HOUR_RATIO[hour % 24]
    # 偶发拥堵事件：约 3% 的小时出现明显减速
    if rng.random() < 0.03:
        ratio *= rng.uniform(0.55, 0.75)
    ratio *= 1 + rng.uniform(-noise, noise)
    return max(5.0, free_speed * ratio)


def generate_series(net, days=8, seed=42):
    """为每条边生成 days*24 小时的连续速度序列。"""
    rng = random.Random(seed)
    series = {}
    for e in net["edges"]:
        # 每条路段有自己的固有拥堵系数，使不同路径的速度差异可感知
        edge_factor = rng.uniform(0.82, 1.15)
        speeds = []
        for h in range(days * 24):
            s = speed_at(e["free_speed"], h % 24, rng) * edge_factor
            speeds.append(round(max(6.0, s), 2))
        series[e["id"]] = speeds
    return series


def save_traffic(series, filename="traffic.csv"):
    path = os.path.join(DATA_DIR, filename)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["edge_id", "hour_index", "speed"])
        for edge_id, speeds in series.items():
            for i, s in enumerate(speeds):
                w.writerow([edge_id, i, s])
    return path


def load_traffic(filename="traffic.csv"):
    path = os.path.join(DATA_DIR, filename)
    series = {}
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            series.setdefault(row["edge_id"], []).append(float(row["speed"]))
    return series


def build_training_set(net, series, window=6, days_train=7, speed_scale=70.0):
    """滑动窗口构造 LSTM 训练样本。

    输入：window 个时间步，每步 [speed/scale, sin(h), cos(h), is_weekend]
    输出：下一小时 speed/scale
    """
    X, y = [], []
    for e in net["edges"]:
        speeds = series[e["id"]]
        n = days_train * 24
        for t in range(window, n):
            seq = []
            for k in range(t - window, t):
                hour = k % 24
                seq.append([
                    speeds[k] / speed_scale,
                    math.sin(2 * math.pi * hour / 24),
                    math.cos(2 * math.pi * hour / 24),
                    1.0 if (k // 24) % 7 >= 5 else 0.0,
                ])
            X.append(seq)
            y.append(speeds[t] / speed_scale)
    return X, y
