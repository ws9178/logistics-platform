# -*- coding: utf-8 -*-
"""numpy 实现的单层 LSTM（前向 + BPTT 反向传播 + Adam），用于路况预测。"""
import numpy as np


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30, 30)))


class LSTM:
    def __init__(self, input_size, hidden_size=16, seed=1):
        rng = np.random.RandomState(seed)
        H, I = hidden_size, input_size
        scale = 1.0 / np.sqrt(H)
        self.H, self.I = H, I
        self.Wx = rng.uniform(-scale, scale, (4 * H, I))
        self.Wh = rng.uniform(-scale, scale, (4 * H, H))
        self.b = np.zeros(4 * H)
        self.Wy = rng.uniform(-scale, scale, H)
        self.by = 0.0

    # ---------- 前向 ----------
    def forward(self, X):
        """X: (B, T, I) -> y: (B,)"""
        B, T, I = X.shape
        H = self.H
        h = np.zeros((B, H))
        c = np.zeros((B, H))
        cache = []
        for t in range(T):
            x = X[:, t, :]
            z = x @ self.Wx.T + h @ self.Wh.T + self.b
            i = sigmoid(z[:, :H])
            f = sigmoid(z[:, H:2 * H])
            o = sigmoid(z[:, 2 * H:3 * H])
            g = np.tanh(z[:, 3 * H:])
            c_prev = c
            c = f * c_prev + i * g
            tc = np.tanh(c)
            h_prev = h
            h = o * tc
            cache.append((x, h_prev, c_prev, i, f, o, g, c, tc))
        h_last = h
        y = sigmoid(h_last @ self.Wy + self.by)
        return y, {"cache": cache, "h_last": h_last, "B": B, "T": T}

    # ---------- 反向 ----------
    def backward(self, cache, dy):
        """dy: (B,)，损失对输出的梯度，返回各参数梯度。"""
        ck = cache["cache"]
        h_last = cache["h_last"]
        H = self.H
        dWx = np.zeros_like(self.Wx)
        dWh = np.zeros_like(self.Wh)
        db = np.zeros_like(self.b)
        dWy = h_last.T @ dy
        dby = float(np.sum(dy))
        dh = dy[:, None] * self.Wy[None, :]
        dc_next = np.zeros_like(dh)

        for t in range(len(ck) - 1, -1, -1):
            x, h_prev, c_prev, i, f, o, g, c, tc = ck[t]
            dc = dh * o * (1 - tc ** 2) + dc_next
            do = dh * tc * o * (1 - o)
            df = dc * c_prev * f * (1 - f)
            di = dc * g * i * (1 - i)
            dg = dc * i * (1 - g ** 2)
            dz = np.concatenate([di, df, do, dg], axis=1)
            dWx += dz.T @ x
            dWh += dz.T @ h_prev
            db += dz.sum(axis=0)
            dh = dz @ self.Wh
            dc_next = dc * f

        return {"Wx": dWx, "Wh": dWh, "b": db, "Wy": dWy, "by": dby}

    # ---------- 参数读写 ----------
    def params(self):
        return {"Wx": self.Wx, "Wh": self.Wh, "b": self.b, "Wy": self.Wy,
                "by": np.array([self.by]), "H": np.array([self.H]), "I": np.array([self.I])}

    def load(self, npz):
        self.Wx = npz["Wx"]; self.Wh = npz["Wh"]; self.b = npz["b"]
        self.Wy = npz["Wy"]; self.by = float(npz["by"][0])
        self.H = int(npz["H"][0]); self.I = int(npz["I"][0])


class Adam:
    def __init__(self, lr=0.01, b1=0.9, b2=0.999, eps=1e-8):
        self.lr, self.b1, self.b2, self.eps = lr, b1, b2, eps
        self.m = {}
        self.v = {}
        self.t = 0

    def step(self, params, grads):
        self.t += 1
        for k, g in grads.items():
            p = params[k]
            self.m[k] = self.b1 * self.m.get(k, 0) + (1 - self.b1) * g
            self.v[k] = self.b2 * self.v.get(k, 0) + (1 - self.b2) * (g * g)
            mh = self.m[k] / (1 - self.b1 ** self.t)
            vh = self.v[k] / (1 - self.b2 ** self.t)
            p -= self.lr * mh / (np.sqrt(vh) + self.eps)


def train(model, X, y, epochs=120, batch=64, lr=0.01, seed=0, verbose=True):
    rng = np.random.RandomState(seed)
    opt = Adam(lr=lr)
    n = len(X)
    losses = []
    for ep in range(epochs):
        idx = rng.permutation(n)
        total = 0.0
        for s in range(0, n, batch):
            b = idx[s:s + batch]
            xb, yb = X[b], y[b]
            pred, cache = model.forward(xb)
            diff = pred - yb
            total += float(np.mean(diff ** 2))
            dy = 2 * diff * pred * (1 - pred) / len(b)
            grads = model.backward(cache, dy)
            opt.step({"Wx": model.Wx, "Wh": model.Wh, "b": model.b, "Wy": model.Wy},
                     {"Wx": grads["Wx"], "Wh": grads["Wh"], "b": grads["b"], "Wy": grads["Wy"]})
            model.by -= lr * grads["by"]   # 偏置用普通梯度下降
        losses.append(total / max(1, (n + batch - 1) // batch))
        if verbose and (ep % 20 == 0 or ep == epochs - 1):
            print(f"epoch {ep:3d}  mse={losses[-1]:.6f}")
    return losses
