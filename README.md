# DeepSeek 路径优化智能物流平台（课程设计演示版）

融合 **LSTM 路况预测 + 车辆调度优化 + 低碳路径 + DeepSeek 智能交互** 的城市配送调度系统。
纯 Python 标准库 + numpy 实现，无需安装 Flask、PyTorch 等第三方框架，`python app.py` 即可运行。

---

## 一、三分钟跑起来

```bash
# 1. 生成模拟路网与历史路况（只需一次）
python -m tools.gen_data

# 2. 训练 LSTM 路况预测模型（约 5 秒）
python -m tools.train_lstm

# 3. 启动服务
python app.py 8000
```

浏览器打开 <http://127.0.0.1:8000> 即可看到调度工作台。

> 也可以直接双击 `run.bat`。
> 首次启动会自动建库并写入 30 条模拟订单、6 辆车。

### 配置 DeepSeek（可选）

```bash
set DEEPSEEK_API_KEY=sk-xxxxxxxx      # Windows
export DEEPSEEK_API_KEY=sk-xxxxxxxx   # macOS / Linux
```

未配置时，方案解释与问答自动降级为本地模板，不影响演示。

---

## 二、目录结构

```
logistics_platform/
├─ app.py                  # HTTP 服务：API + 静态页面（标准库 http.server）
├─ run.bat                 # Windows 一键启动
├─ core/
│  ├─ roadnet.py           # 洪山区真实路网（地标 + 道路）+ Dijkstra
│  ├─ traffic.py           # 24 小时拥堵规律、历史车速生成、训练样本构造
│  ├─ lstm.py              # numpy 手写 LSTM：前向 + BPTT + Adam
│  ├─ planner.py           # 路况预测服务 + 三种目标路径规划
│  ├─ scheduler.py         # 订单分配（插入法）+ 2-opt 排线 + 时刻表
│  ├─ db.py                # SQLite：订单/车辆/方案 + CSV 导入校验
│  ├─ llm.py               # DeepSeek 调用与本地降级
│  └─ service.py           # 业务编排：预测→调度→指标→前端数据
├─ tools/
│  ├─ gen_data.py          # 生成 road_network.json / traffic.csv
│  └─ train_lstm.py        # 训练并保存 lstm_weights.npz
├─ static/                 # 前端：index.html / app.js / style.css
└─ data/                   # 运行后生成：路网、路况、模型权重、SQLite
```

---

## 三、核心原理

### 1. 路况预测（LSTM）

- **数据**：每条路段按 24 小时拥堵曲线生成连续车速，早晚高峰系数 0.52～0.62，夜间 0.95 左右。
- **样本**：滑动窗口取最近 6 小时，每步特征 `[速度/70, sin(h), cos(h), 是否周末]`，标签为下一小时速度。
- **模型**：单层 LSTM，隐藏层 16，`numpy` 手写前向与 BPTT，Adam 优化。
- **效果**：验证集 MAE ≈ 2 km/h，优于“用上一时刻外推”的基线（≈4 km/h）。

### 2. 路径规划（Dijkstra + 多目标）

- 路网采用**武汉市洪山区真实地理坐标**：26 个地标节点（光谷广场、街道口、中南路、卓刀泉、关山大道、南湖、武汉大学、华中科技大学、武汉理工大学等），边按珞喻路、雄楚大道、民族大道、关山大道、南湖大道、珞狮路、东湖路等真实道路走向连接；另含东湖隧道、三环线两条快速路（更长但更快）。
- 三种权重函数生成三种方案：
  - 最快：`cost = 通行分钟`
  - 低碳：`cost = 0.05×分钟 + 碳排放`
  - 均衡：`cost = 0.5×分钟 + 2×碳排放`
- 碳排放按 `距离 × 0.26 kg/km × 车型系数` 估算。

### 3. 车辆调度（插入法 + 2-opt）

1. 按配送时窗截止时间排序；
2. 对每个订单，尝试插入每辆车每个位置，代价 = 行驶时间增量 + 5000 × 预计超时单数；
3. 选代价最小且不超载的位置；
4. 对每辆车做 2-opt 局部优化，减少绕行；
5. 从 08:00 出发推算到达时刻、等待时间、超时标记与服务时长（5 分钟）。

### 4. DeepSeek 智能交互

- `/api/dispatch` 生成方案后，把指标与路线摘要交给大模型生成 120 字解释；
- 问答接口把当前方案作为上下文，让模型回答“为什么这样排线”“碳排放多少”；
- 无 Key 或调用失败时自动走规则模板，**不阻断主流程**（对应 SRS 的降级要求）。

---

## 四、接口一览

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/orders` | 订单列表 |
| GET | `/api/vehicles` | 车辆列表 |
| GET | `/api/network` | 路网节点与边 |
| GET | `/api/plan` | 最近一次调度方案 |
| POST | `/api/dispatch` | 生成调度方案，body `{"hour": 159}` |
| POST | `/api/ask` | 智能问答，body `{"question": "..."}` |
| POST | `/api/import` | 导入订单 CSV，body `{"csv": "..."}` |
| POST | `/api/reset` | 重置演示数据 |

CSV 列：`order_no, address, node, window_start, window_end, weight, volume, temp_type`

---

## 五、答辩演示脚本（约 3 分钟）

1. 打开首页 → 指出 6 个 KPI（里程、碳排、准点率、车辆数、装载率、完成时间）。
2. 点「方案对比」→ 说明最快与低碳方案的取舍（10.6 km/14.6 分 vs 8.28 km/15.4 分）。
3. 点「路况预测」→ 说明 LSTM 输入输出与 MAE，指出当前最堵的 5 条路段。
4. 点「智能问答」→ 问“为什么这样排线”，展示 DeepSeek 解释（或本地降级回答）。
5. 切换「预测时刻」到 18:00，重新生成 → 观察晚高峰下里程与超时变化。
6. 点「导入订单」粘贴两行 CSV → 再生成方案，展示动态插单能力。

---

## 六、示例订单文件

| 文件 | 条数 | 用途 |
|---|---|---|
| `示例订单.csv` | 5 | 最小验证，快速确认导入流程 |
| `sample_orders_batch.csv` | 20 | 覆盖 20 个站点与全天时窗，适合批量导入演示 |

两个文件均为 UTF-8（带 BOM），可直接用 Excel 打开或在平台里导入。

## 七、如何替换成真实数据

| 模块 | 替换方式 |
|---|---|
| 路网 | 用高德/百度路网导出替换 `data/road_network.json`（保持 nodes/edges 字段） |
| 路况 | 把真实逐小时车速写入 `data/traffic.csv`（edge_id, hour_index, speed）后重跑 `tools.train_lstm` |
| 订单 | 调用 `/api/import` 或直接写 SQLite `orders` 表 |
| 大模型 | 设置 `DEEPSEEK_API_KEY`，或改 `core/llm.py` 的 `API_URL` 与 `MODEL` |
| 数据库 | 把 `core/db.py` 的 SQLite 换成 MySQL（SQL 基本兼容，需改连接与自增语法） |

---

## 八、常见问题

| 问题 | 解决 |
|---|---|
| 提示找不到 `data/lstm_weights.npz` | 先执行 `python -m tools.train_lstm` |
| 端口被占用 | `python app.py 8001` |
| 页面空白 | 用 `python app.py` 启动，不要直接双击 `index.html`（需要后端 API） |
| 问答返回固定话术 | 未设置 `DEEPSEEK_API_KEY`，属正常降级 |
| 中文字体显示异常 | 浏览器端渲染，与终端编码无关 |

## 九、v2 新增功能（补齐 SRS 缺口）

| 模块 | 新增能力 | 入口 |
|---|---|---|
| F4 调度 | **动态插单**：插入订单后立即重算，并显示里程/成本/碳排/超时的变化量 | 顶栏「插单」 |
| F6 评估 | **成本核算**：油费 + 折旧 + 人工，KPI 增加「总成本」，路线卡显示成本构成 | 顶部 KPI |
| F6 评估 | **结果导出**：路线明细、订单清单导出 CSV（Excel 可直接打开） | 顶栏「导出路线」/「管理 → 导出订单」 |
| F6 跟踪 | **轨迹回放**：模拟 GPS 沿路线移动，地图红点动画，自动检测偏离并列出告警 | 右侧「轨迹回放」 |
| F2 预测 | **3 小时滚动预测**：展示未来三个时段的平均车速趋势 | 右侧「路况预测」 |
| F7 管理 | **参数配置**：碳排系数、油价、油耗、人工、折旧、服务时长、超时权重、发车时刻 | 「管理 → 参数配置」 |
| F7 管理 | **订单管理**：查看全部订单、单条删除 | 「管理 → 订单」 |
| F7 管理 | **操作日志**：导入/插单/删除/改配置/生成方案全记录 | 「管理 → 操作日志」 |
| F7 管理 | **数据字典**：温控、车型、订单状态、种别码统一展示 | 「管理 → 数据字典」 |
| F7 管理 | **司机绩效**：按司机统计单量、里程、准点率、成本 | 「管理 → 司机绩效」 |
| F7 管理 | **客户档案**：按客户聚合订单数与累计重量 | 「管理 → 客户档案」 |

### 新增接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | /api/settings | 读取系统参数 |
| POST | /api/settings | 保存系统参数 |
| POST | /api/insert | 动态插单并重算 |
| POST | /api/delete_order | 删除单条订单 |
| GET | /api/logs | 操作日志 |
| GET | /api/customers | 客户档案 |
| GET | /api/drivers | 司机绩效 |
| GET | /api/track?vehicle=V1 | 轨迹回放数据与告警 |
| GET | /api/export/routes | 导出路线 CSV |
| GET | /api/export/orders | 导出订单 CSV |

### 成本模型

`
油费 = 里程 × 油耗(L/km) × 油价
折旧 = 里程 × 折旧(元/km)
人工 = 每车每天固定人工
总成本 = 油费 + 折旧 + 人工
`

参数均可在「管理 → 参数配置」中修改，保存后重新生成方案即生效。
