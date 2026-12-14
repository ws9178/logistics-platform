# -*- coding: utf-8 -*-
"""路网模型：生成网格路网、坐标计算、最短路径（Dijkstra）。"""
import json
import math
import heapq
import os

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def _haversine(lat1, lng1, lat2, lng2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def build_hongshan():
    """武汉市洪山区真实地理坐标路网：节点为真实地标，边为真实道路走向。"""
    raw_nodes = [
        ("N00", "光谷配送中心", 30.5070, 114.3990),
        ("N01", "光谷广场", 30.5060, 114.3970),
        ("N02", "珞雄路", 30.5050, 114.4070),
        ("N03", "关山口", 30.5060, 114.4180),
        ("N04", "华中科技大学", 30.5120, 114.4200),
        ("N05", "光谷大道", 30.4950, 114.4250),
        ("N06", "光谷软件园", 30.4790, 114.4160),
        ("N07", "金融港", 30.4880, 114.4300),
        ("N08", "关山大道", 30.4890, 114.4040),
        ("N09", "民族大道", 30.5000, 114.3910),
        ("N10", "虎泉", 30.5140, 114.3830),
        ("N11", "卓刀泉", 30.5170, 114.3730),
        ("N12", "广埠屯", 30.5230, 114.3620),
        ("N13", "街道口", 30.5260, 114.3520),
        ("N14", "武汉大学", 30.5350, 114.3600),
        ("N15", "水果湖", 30.5500, 114.3480),
        ("N16", "洪山广场", 30.5450, 114.3390),
        ("N17", "中南路", 30.5390, 114.3300),
        ("N18", "楚雄大道", 30.5060, 114.3600),
        ("N19", "书城路", 30.5060, 114.3510),
        ("N20", "南湖", 30.4880, 114.3390),
        ("N21", "野芷湖", 30.4770, 114.3480),
        ("N22", "马房山", 30.5150, 114.3560),
        ("N23", "东湖", 30.5520, 114.3760),
        ("N24", "珞喻东路", 30.5090, 114.4100),
        ("N25", "武汉理工大学", 30.5140, 114.3600),
    ]
    nodes = [{"id": i, "name": name, "lat": lat, "lng": lng}
             for i, name, lat, lng in raw_nodes]
    by_id = {n["id"]: n for n in nodes}

    # (起点, 终点, 道路名, 是否快速路)
    roads = [
        ("N13", "N12", "珞喻路", False),
        ("N12", "N11", "珞喻路", False),
        ("N11", "N10", "珞喻路", False),
        ("N10", "N01", "珞喻路", False),
        ("N01", "N24", "珞喻路", False),
        ("N24", "N03", "珞喻路", False),
        ("N19", "N18", "雄楚大道", False),
        ("N18", "N09", "雄楚大道", False),
        ("N09", "N08", "雄楚大道", False),
        ("N01", "N09", "民族大道", False),
        ("N09", "N20", "民族大道", False),
        ("N03", "N08", "关山大道", False),
        ("N08", "N06", "关山大道", False),
        ("N20", "N21", "南湖大道", False),
        ("N21", "N06", "南湖大道", False),
        ("N13", "N22", "珞狮路", False),
        ("N22", "N25", "珞狮路", False),
        ("N25", "N18", "珞狮路", False),
        ("N22", "N19", "珞狮路", False),
        ("N19", "N20", "南湖大道", False),
        ("N13", "N14", "八一路", False),
        ("N14", "N15", "东湖路", False),
        ("N15", "N23", "东湖路", False),
        ("N15", "N16", "中南路", False),
        ("N16", "N17", "中南路", False),
        ("N01", "N02", "光谷大道", False),
        ("N02", "N05", "光谷大道", False),
        ("N03", "N04", "喻家山路", False),
        ("N05", "N07", "高新大道", False),
        ("N07", "N06", "高新大道", False),
        ("N00", "N01", "光谷路", False),
        ("N22", "N12", "珞狮路", False),
        # 快速路：距离更长但限速更高
        ("N23", "N01", "东湖隧道", True),
        ("N21", "N06", "三环线", True),
        ("N04", "N24", "喻家湖路", False),
    ]

    edges = []
    for u, v, label, express in roads:
        a, b = by_id[u], by_id[v]
        base = _haversine(a["lat"], a["lng"], b["lat"], b["lng"])
        length = base * (1.25 if express else 1.0)
        seed = (hash(u + v) % 17)
        free_speed = 85 if express else 42 + abs(seed)
        for s, t in ((u, v), (v, u)):
            edges.append({
                "id": f"{'X' if express else 'E'}{s}-{t}",
                "u": s, "v": t,
                "road": label,
                "express": express,
                "length_km": round(length, 3),
                "free_speed": free_speed,
            })
    return {"nodes": nodes, "edges": edges, "city": "武汉市洪山区"}


def build_grid(rows=5, cols=5, lat0=30.50, lng0=114.30, step=0.01):
    """生成 rows x cols 的网格路网，返回 nodes / edges 两个列表。"""
    nodes = []
    by_id = {}
    for r in range(rows):
        for c in range(cols):
            nid = f"N{r}{c}"
            node = {
                "id": nid,
                "name": f"站点{r}-{c}",
                "lat": round(lat0 + r * step, 6),
                "lng": round(lng0 + c * step, 6),
            }
            nodes.append(node)
            by_id[nid] = node

    edges = []
    for r in range(rows):
        for c in range(cols):
            nid = f"N{r}{c}"
            for dr, dc in ((0, 1), (1, 0)):
                rr, cc = r + dr, c + dc
                if rr >= rows or cc >= cols:
                    continue
                other = f"N{rr}{cc}"
                a, b = by_id[nid], by_id[other]
                length = _haversine(a["lat"], a["lng"], b["lat"], b["lng"])
                # 自由流速度 40~60 km/h，按边编号确定性取值，保证可复现
                seed = (r * 31 + c * 17 + dr * 7 + dc * 3) % 21
                free_speed = 40 + seed
                edges.append({
                    "id": f"E{nid}-{other}",
                    "u": nid, "v": other,
                    "length_km": round(length, 3),
                    "free_speed": free_speed,
                })
                edges.append({
                    "id": f"E{other}-{nid}",
                    "u": other, "v": nid,
                    "length_km": round(length, 3),
                    "free_speed": free_speed,
                })

    # 对角线快速路：距离更长但速度更高，制造“时间 vs 碳排”的权衡
    for k in range(min(rows, cols) - 1):
        a_id, b_id = f"N{k}{k}", f"N{k + 1}{k + 1}"
        a, b = by_id[a_id], by_id[b_id]
        length = _haversine(a["lat"], a["lng"], b["lat"], b["lng"]) * 2.2
        for u, v in ((a_id, b_id), (b_id, a_id)):
            edges.append({
                "id": f"X{u}-{v}",
                "u": u, "v": v,
                "length_km": round(length, 3),
                "free_speed": 90,
            })
    return {"nodes": nodes, "edges": edges}


def save_network(net, filename="road_network.json"):
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, filename)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(net, f, ensure_ascii=False, indent=1)
    return path


def load_network(filename="road_network.json"):
    path = os.path.join(DATA_DIR, filename)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def build_adjacency(net):
    """返回邻接表：node -> [(to, length_km, free_speed, edge_id), ...]"""
    adj = {n["id"]: [] for n in net["nodes"]}
    for e in net["edges"]:
        adj[e["u"]].append((e["v"], e["length_km"], e["free_speed"], e["id"]))
    return adj


def dijkstra(adj, start, goal, weight_fn):
    """通用 Dijkstra：weight_fn(edge) 返回该边的代价（>0）。"""
    dist = {start: 0.0}
    prev = {start: None}
    pq = [(0.0, start)]
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist.get(u, float("inf")):
            continue
        if u == goal:
            break
        for v, length, speed, edge_id in adj[u]:
            w = weight_fn({"from": u, "to": v, "length": length, "speed": speed, "edge_id": edge_id})
            nd = d + w
            if nd < dist.get(v, float("inf")):
                dist[v] = nd
                prev[v] = u
                heapq.heappush(pq, (nd, v))
    if goal not in dist:
        return None, None
    path, cur = [], goal
    while cur is not None:
        path.append(cur)
        cur = prev[cur]
    return dist[goal], list(reversed(path))


def path_geometry(net, path):
    """把节点序列转为坐标序列，供前端画线。"""
    pos = {n["id"]: (n["lng"], n["lat"]) for n in net["nodes"]}
    return [pos[p] for p in path]
