# -*- coding: utf-8 -*-
"""训练 LSTM 路况预测模型：python -m tools.train_lstm"""
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import roadnet, traffic
from core.lstm import LSTM, train

WINDOW = 6
SCALE = 70.0


def evaluate(model, X, y):
    pred, _ = model.forward(X)
    mae_ratio = float(np.mean(np.abs(pred - y)))
    return mae_ratio * SCALE


def main():
    t0 = time.time()
    net = roadnet.load_network()
    series = traffic.load_traffic()

    X, y = traffic.build_training_set(net, series, window=WINDOW, days_train=7, speed_scale=SCALE)
    X = np.array(X, dtype=np.float32)
    y = np.array(y, dtype=np.float32)
    print(f"训练样本：{len(X)}，窗口={WINDOW}")

    # 抽样加速训练（演示环境足够）
    rng = np.random.RandomState(7)
    idx = rng.choice(len(X), size=min(2400, len(X)), replace=False)
    Xt, yt = X[idx], y[idx]

    model = LSTM(input_size=4, hidden_size=16, seed=3)
    train(model, Xt, yt, epochs=80, batch=64, lr=0.02, verbose=True)

    # 用第 8 天（未参与训练）做验证
    Xv, yv = [], []
    for e in net["edges"]:
        s = series[e["id"]]
        for t in range(7 * 24, 8 * 24):
            seq = []
            for k in range(t - WINDOW, t):
                hour = k % 24
                seq.append([s[k] / SCALE,
                            np.sin(2 * np.pi * hour / 24),
                            np.cos(2 * np.pi * hour / 24),
                            1.0 if (k // 24) % 7 >= 5 else 0.0])
            Xv.append(seq)
            yv.append(s[t] / SCALE)
    Xv, yv = np.array(Xv, dtype=np.float32), np.array(yv, dtype=np.float32)
    mae = evaluate(model, Xv, yv)

    # 基线：直接拿最后一个观测值当预测
    baseline = float(np.mean(np.abs(Xv[:, -1, 0] - yv))) * SCALE

    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "lstm_weights.npz")
    np.savez(out, **model.params())
    print(f"验证集 MAE = {mae:.2f} km/h（基线：{baseline:.2f} km/h）")
    print(f"模型已保存：{out}，耗时 {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
