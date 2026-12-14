# -*- coding: utf-8 -*-
"""生成路网与历史路况数据：python -m tools.gen_data"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import roadnet, traffic


def main():
    net = roadnet.build_hongshan()
    path = roadnet.save_network(net)
    print(f"路网已生成：{path}（{len(net['nodes'])} 个节点，{len(net['edges'])} 条有向边）")

    series = traffic.generate_series(net, days=8)
    path = traffic.save_traffic(series)
    print(f"路况数据已生成：{path}（{len(series)} 条路段 × {len(next(iter(series.values())))} 小时）")


if __name__ == "__main__":
    main()
