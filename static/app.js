const COLORS = ["#2563eb", "#16a34a", "#f59e0b", "#db2777", "#7c3aed", "#0891b2"];
const SVG_NS = "http://www.w3.org/2000/svg";
const state = { plan: null, net: null, proj: null, trackTimer: null, trackIdx: 0, trackPoints: [] };

async function getJSON(url, opts) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    let msg = `${url} -> ${res.status}`;
    try {
      const j = await res.json();
      if (j && j.error) msg = j.error;
    } catch (e) { /* 忽略非 JSON 响应 */ }
    throw new Error(msg);
  }
  return res.json();
}

function el(tag, attrs = {}, text = "") {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text) node.textContent = text;
  return node;
}

/* ---------------- 地图 ---------------- */
function projection(net) {
  const lngs = net.nodes.map(n => n.lng), lats = net.nodes.map(n => n.lat);
  const minLng = Math.min(...lngs), maxLng = Math.max(...lngs);
  const minLat = Math.min(...lats), maxLat = Math.max(...lats);
  const W = 900, H = 620, pad = 54;
  return (lng, lat) => [
    pad + (lng - minLng) / (maxLng - minLng) * (W - 2 * pad),
    H - pad - (lat - minLat) / (maxLat - minLat) * (H - 2 * pad),
  ];
}

function drawMap(net, plan) {
  const svg = document.getElementById("map");
  svg.innerHTML = "";
  const P = projection(net);
  state.proj = P;
  const pos = {};
  net.nodes.forEach(n => { pos[n.id] = P(n.lng, n.lat); });

  // 底图道路（含快速路）
  const roadLabels = new Set();
  net.edges.forEach(e => {
    if (!pos[e.u] || !pos[e.v]) return;
    const [x1, y1] = pos[e.u], [x2, y2] = pos[e.v];
    const express = e.id.startsWith("X");
    svg.appendChild(el("line", {
      x1, y1, x2, y2,
      stroke: express ? "#bfdbfe" : "#dbe3ee",
      "stroke-width": express ? 4 : 3,
      "stroke-dasharray": express ? "8 6" : "0",
      "stroke-linecap": "round",
    }));
    // 道路名只标一次
    if (e.road && !roadLabels.has(e.road)) {
      roadLabels.add(e.road);
      svg.appendChild(el("text", {
        x: (x1 + x2) / 2, y: (y1 + y2) / 2 - 4,
        "font-size": 9, fill: "#9aa7b8", "text-anchor": "middle",
        stroke: "#ffffff", "stroke-width": 2.5, "paint-order": "stroke",
      }, e.road));
    }
  });

  // 地标节点
  net.nodes.forEach(n => {
    const [x, y] = pos[n.id];
    const isDepot = n.id === "N00";
    svg.appendChild(el("circle", {
      cx: x, cy: y, r: isDepot ? 8 : 4.2,
      fill: isDepot ? "#111827" : "#7c8ba1", stroke: "#fff", "stroke-width": 1.5,
    }));
    const idx = net.nodes.indexOf(n);
    svg.appendChild(el("text", {
      x: x + (isDepot ? 10 : 7),
      y: y + (isDepot ? -9 : (idx % 2 === 0 ? -5 : 13)),
      "font-size": isDepot ? 11.5 : 9,
      fill: isDepot ? "#111827" : "#64748b",
      "font-weight": isDepot ? "600" : "400",
      stroke: "#ffffff", "stroke-width": 2.5, "paint-order": "stroke",
    }, isDepot ? "配送中心" : n.name));
  });

  // 车辆路线
  (plan.routes || []).forEach((r, i) => {
    const color = COLORS[i % COLORS.length];
    const pts = (r.geometry || []).map(([lng, lat]) => P(lng, lat).join(",")).join(" ");
    svg.appendChild(el("polyline", {
      points: pts, fill: "none", stroke: color, "stroke-width": 3.4,
      "stroke-linejoin": "round", "stroke-linecap": "round", opacity: 0.9,
    }));
    (r.stops || []).forEach(s => {
      const [x, y] = P(s.lng, s.lat);
      const c = el("circle", { cx: x, cy: y, r: 6, fill: "#fff", stroke: color, "stroke-width": 2.4 });
      c.appendChild(el("title", {}, `${r.plate} · ${s.order_no} · 预计 ${s.arrive}`));
      svg.appendChild(c);
    });
  });

  // 比例尺
  const lngs = net.nodes.map(n => n.lng);
  const spanKm = (Math.max(...lngs) - Math.min(...lngs)) * 96;
  const pxPerKm = (900 - 108) / spanKm;
  const barKm = 2;
  const barPx = barKm * pxPerKm;
  const bx = 54, by = 592;
  svg.appendChild(el("line", { x1: bx, y1: by, x2: bx + barPx, y2: by, stroke: "#64748b", "stroke-width": 3 }));
  svg.appendChild(el("line", { x1: bx, y1: by - 5, x2: bx, y2: by + 5, stroke: "#64748b", "stroke-width": 2 }));
  svg.appendChild(el("line", { x1: bx + barPx, y1: by - 5, x2: bx + barPx, y2: by + 5, stroke: "#64748b", "stroke-width": 2 }));
  svg.appendChild(el("text", { x: bx + barPx / 2, y: by - 10, "font-size": 10, fill: "#64748b", "text-anchor": "middle" }, `${barKm} km`));

  // 轨迹标记
  svg.appendChild(el("circle", { id: "trackMarker", cx: -100, cy: -100, r: 9, fill: "#dc2626", stroke: "#fff", "stroke-width": 3 }));
}

function renderLegend(plan) {
  document.getElementById("legend").innerHTML = (plan.routes || []).map((r, i) =>
    `<span><i style="background:${COLORS[i % COLORS.length]}"></i>${r.plate}（${r.order_count} 单）</span>`
  ).join("");
}

/* ---------------- KPI ---------------- */
function renderKPIs(m) {
  const items = [
    ["总里程", m.total_km, "km"],
    ["总成本", m.total_cost, "元"],
    ["总碳排放", m.total_co2, "kg"],
    ["准点率", m.on_time_rate, "%"],
    ["派出车辆", m.vehicle_count, "辆"],
    ["平均装载率", m.load_rate, "%"],
    ["最晚完成", m.last_finish, ""],
  ];
  document.getElementById("kpis").innerHTML = items.map(([label, value, unit]) => `
    <div class="kpi"><div class="label">${label}</div>
      <div class="value">${value}<small> ${unit || ""}</small></div></div>`).join("");
}

/* ---------------- 路线 ---------------- */
function renderRoutes(plan) {
  const box = document.getElementById("tab-routes");
  box.innerHTML = (plan.routes || []).map((r, i) => {
    const color = COLORS[i % COLORS.length];
    const loadPct = Math.min(100, r.load_kg / r.cap_kg * 100);
    const badge = r.late_count > 0
      ? `<span class="pill bad">超时 ${r.late_count} 单</span>`
      : `<span class="pill">准点</span>`;
    const c = r.cost || {};
    return `
    <div class="route" style="border-left:4px solid ${color}">
      <div class="route-head"><b>${r.plate} · ${r.driver || ""}</b>${badge}</div>
      <div class="route-meta">
        <span>${r.order_count} 单</span><span>${r.distance_km} km</span>
        <span>${r.co2_kg} kg CO₂</span><span>${c.total || 0} 元</span>
        <span>完成 ${r.finish}</span>
      </div>
      <div class="bar"><i style="width:${loadPct}%"></i></div>
      <div class="route-meta"><span>载重 ${r.load_kg} / ${r.cap_kg} kg（${loadPct.toFixed(0)}%）</span>
        <span>油费 ${c.fuel || 0} · 折旧 ${c.depreciation || 0} · 人工 ${c.labor || 0}</span></div>
      <ol class="stops">
        ${r.stops.map(s => `<li class="${s.late ? "late" : ""}">${s.order_no} · ${s.address}
          <span style="color:#94a3b8">（${s.window} 到达 ${s.arrive}）</span></li>`).join("")}
      </ol>
    </div>`;
  }).join("") || "<p class='hint'>暂无路线，请点击「生成调度方案」。</p>";
}

/* ---------------- 方案对比 ---------------- */
function renderAlternatives(plan) {
  const box = document.getElementById("tab-alts");
  const alts = plan.alternatives || [];
  if (!alts.length) { box.innerHTML = "<p class='hint'>暂无方案，请先点「生成调度方案」。</p>"; return; }
  const od = plan.od ? `${plan.od.from} → ${plan.od.to}` : "同一 OD";
  const minCo2 = Math.min(...alts.map(a => a.co2_kg));
  const bestIdx = alts.findIndex(a => a.co2_kg === minCo2);
  box.innerHTML = alts.map((a, i) => `
    <div class="alt ${i === bestIdx ? "best" : ""}">
      <h4>${a.name}${i === bestIdx ? " · 低碳最优" : ""}</h4>
      <div class="nums">
        <span>时间 <b>${a.minutes}</b> 分</span>
        <span>距离 <b>${a.distance_km}</b> km</span>
        <span>碳排 <b>${a.co2_kg}</b> kg</span>
        <span>节点 <b>${a.path.length}</b> 个</span>
      </div>
    </div>`).join("") +
    `<p class="hint">同一 OD（${od}）下的三种偏好方案。最快方案优先走快速路，距离更长但用时最短；低碳方案优先走普通路网，距离与碳排最低。</p>`;
}

/* ---------------- 路况预测 ---------------- */
function renderForecast(plan) {
  const box = document.getElementById("tab-forecast");
  const f = plan.forecast || {};
  const slow = f.slow_edges || [];
  const series = f.series || [];
  const maxSlow = Math.max(...slow.map(s => f.avg_speed || 1), 1);
  box.innerHTML = `
    <div class="route">
      <div class="route-head"><b>LSTM 预测（${String(f.hour).padStart(2, "0")}:00 起）</b></div>
      <div class="route-meta"><span>平均 ${f.avg_speed} km/h</span>
        <span>最慢 ${f.min_speed}</span><span>最快 ${f.max_speed}</span></div>
    </div>
    <table>
      <tr><th>未来时段</th><th>平均速度</th><th>趋势</th></tr>
      ${series.map(s => `<tr><td>${String(s.hour).padStart(2, "0")}:00</td><td>${s.avg_speed} km/h</td>
        <td><div class="bar"><i style="width:${Math.min(100, s.avg_speed / 70 * 100)}%"></i></div></td></tr>`).join("")}
    </table>
    <h4 style="font-size:13px;margin:12px 0 4px">当前最拥堵的 5 条路段</h4>
    <table>
      <tr><th>路段</th><th>预测速度</th><th>程度</th></tr>
      ${slow.map(([eid, v]) => `<tr><td>${eid}</td><td>${v.toFixed(1)} km/h</td>
        <td><div class="bar"><i style="width:${Math.min(100, v / maxSlow * 100)}%"></i></div></td></tr>`).join("")}
    </table>
    <p class="hint">单层 LSTM（隐藏 16），输入近 6 小时车速与时刻特征；验证集 MAE ≈ 2 km/h，优于“上一时刻外推”基线。</p>`;
}

/* ---------------- 轨迹回放 ---------------- */
function renderTrackPanel(plan) {
  const box = document.getElementById("tab-track");
  const routes = plan.routes || [];
  box.innerHTML = `
    <div class="track-bar">
      <select id="trackVehicle">${routes.map(r => `<option value="${r.vehicle_id}">${r.plate}（${r.driver || ""}）</option>`).join("")}</select>
      <button id="trackPlay" class="primary">开始回放</button>
      <button id="trackStop">停止</button>
    </div>
    <div class="track-status" id="trackStatus">选择车辆后点「开始回放」，地图上的红点会沿路线移动。</div>
    <div id="trackAlerts"></div>`;
  document.getElementById("trackPlay").onclick = () => startTrack();
  document.getElementById("trackStop").onclick = () => stopTrack();
}

async function startTrack() {
  stopTrack();
  const vid = document.getElementById("trackVehicle").value;
  const status = document.getElementById("trackStatus");
  status.textContent = "加载轨迹…";
  try {
    const data = await getJSON(`/api/track?vehicle=${encodeURIComponent(vid)}`);
    if (data.error) { status.textContent = data.error; return; }
    state.trackPoints = data.points || [];
    state.trackIdx = 0;
    const alerts = data.alerts || [];
    document.getElementById("trackAlerts").innerHTML = alerts.length
      ? alerts.map(a => `<div class="alert-item">⚠ ${a.t} 分钟：${a.type}，${a.detail}</div>`).join("")
      : `<div class="ok-item">✓ 全程未检测到路线偏移</div>`;
    const marker = document.getElementById("trackMarker");
    if (!state.trackPoints.length) { status.textContent = "无轨迹数据"; return; }
    const P = state.proj;
    state.trackTimer = setInterval(() => {
      const p = state.trackPoints[state.trackIdx];
      if (!p) { stopTrack(); status.textContent = "回放结束"; return; }
      const [x, y] = P(p.lng, p.lat);
      marker.setAttribute("cx", x);
      marker.setAttribute("cy", y);
      status.textContent = `已行驶 ${p.t} 分钟` + (p.deviation > 0 ? `，当前偏离 ${p.deviation} km` : "，轨迹正常");
      state.trackIdx += 1;
    }, 60);
  } catch (e) {
    status.textContent = "加载失败：" + e.message;
  }
}

function stopTrack() {
  if (state.trackTimer) clearInterval(state.trackTimer);
  state.trackTimer = null;
  const marker = document.getElementById("trackMarker");
  if (marker) { marker.setAttribute("cx", -100); marker.setAttribute("cy", -100); }
}

/* ---------------- 调度与问答 ---------------- */
async function runDispatch() {
  const btn = document.getElementById("runBtn");
  btn.disabled = true; btn.textContent = "计算中…";
  try {
    const hour = Number(document.getElementById("hourSel").value);
    const plan = await getJSON("/api/dispatch", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ hour: 7 * 24 + hour }),
    });
    applyPlan(plan);
  } catch (e) {
    alert("生成失败：" + e.message);
  } finally {
    btn.disabled = false; btn.textContent = "生成调度方案";
  }
}

function applyPlan(plan) {
  state.plan = plan;
  state.net = plan.network;
  // 插单弹窗的站点下拉框按当前路网填充
  const insNode = document.getElementById("insNode");
  if (insNode && plan.network) {
    const cur = insNode.value || "N25";
    insNode.innerHTML = plan.network.nodes
      .map(n => `<option value="${n.id}">${n.id} ${n.name}</option>`).join("");
    insNode.value = plan.network.nodes.some(n => n.id === cur) ? cur : "N25";
  }
  renderKPIs(plan.metrics);
  drawMap(plan.network, plan);
  renderLegend(plan);
  renderRoutes(plan);
  renderAlternatives(plan);
  renderForecast(plan);
  renderTrackPanel(plan);
  document.getElementById("explain").textContent = plan.explain || "（暂无解释）";
}

async function ask() {
  const q = document.getElementById("askInput").value.trim();
  if (!q) return;
  const box = document.getElementById("answer");
  box.textContent = "思考中…";
  try {
    const r = await getJSON("/api/ask", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: q }),
    });
    box.textContent = r.answer;
  } catch (e) { box.textContent = "提问失败：" + e.message; }
}

/* ---------------- 导入 ---------------- */
function readAsText(file, enc) {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(r.result);
    r.onerror = reject;
    r.readAsText(file, enc);
  });
}

function initImportModal() {
  const modal = document.getElementById("importModal");
  document.getElementById("importBtn").onclick = () => modal.classList.remove("hidden");
  document.getElementById("importCancel").onclick = () => modal.classList.add("hidden");

  document.getElementById("csvFile").onchange = async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    let text = await readAsText(file, "utf-8");
    if (text.indexOf("\ufffd") >= 0) text = await readAsText(file, "gbk");
    document.getElementById("csvText").value = text.replace(/^\ufeff/, "");
  };

  document.getElementById("undoImport").onclick = async () => {
    const out = document.getElementById("importResult");
    out.textContent = "正在撤销…";
    try {
      const r = await getJSON("/api/undo_import", { method: "POST", body: "{}" });
      out.textContent = r.message || `已删除 ${r.deleted} 条订单`;
      if (r.deleted > 0) setTimeout(() => { modal.classList.add("hidden"); runDispatch(); }, 700);
    } catch (e) { out.textContent = "撤销失败：" + e.message; }
  };

  document.getElementById("importSubmit").onclick = async () => {
    const csv = document.getElementById("csvText").value;
    const out = document.getElementById("importResult");
    out.textContent = "导入中…";
    try {
      const r = await getJSON("/api/import", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ csv }),
      });
      if (r.ok > 0) {
        out.textContent = `成功导入 ${r.ok} 条订单，正在重新生成方案…`;
        setTimeout(() => { modal.classList.add("hidden"); runDispatch(); }, 800);
      } else {
        out.textContent = "导入失败：" + (r.errors.length
          ? r.errors.slice(0, 5).map(e => `第 ${e.row} 行 — ${e.reason}`).join("\n")
          : "未解析到任何数据");
      }
      if (r.ok > 0 && r.errors.length) {
        out.textContent += `\n另有 ${r.errors.length} 行失败：\n` +
          r.errors.slice(0, 5).map(e => `第 ${e.row} 行 — ${e.reason}`).join("\n");
      }
    } catch (e) {
      out.textContent = "导入失败：" + e.message + "\n请确认服务已启动（run.bat）。";
    }
  };
}

/* ---------------- 插单 ---------------- */
function initInsertModal() {
  const modal = document.getElementById("insertModal");
  document.getElementById("insertBtn").onclick = () => modal.classList.remove("hidden");
  document.getElementById("insertCancel").onclick = () => modal.classList.add("hidden");
  document.getElementById("insertSubmit").onclick = async () => {
    const out = document.getElementById("insertResult");
    out.textContent = "重算中…";
    const body = {
      order_no: document.getElementById("insNo").value.trim(),
      node: document.getElementById("insNode").value.trim(),
      window_start: document.getElementById("insStart").value.trim(),
      window_end: document.getElementById("insEnd").value.trim(),
      weight: Number(document.getElementById("insWeight").value),
      volume: Number(document.getElementById("insVolume").value),
      temp_type: Number(document.getElementById("insTemp").value),
      address: document.getElementById("insAddr").value.trim(),
    };
    try {
      const r = await getJSON("/api/insert", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const d = r.diff || {};
      out.textContent = "插单成功，方案已重算\n" +
        `里程 ${d.total_km >= 0 ? "+" : ""}${d.total_km} km，成本 ${d.total_cost >= 0 ? "+" : ""}${d.total_cost} 元，` +
        `碳排 ${d.total_co2 >= 0 ? "+" : ""}${d.total_co2} kg，超时 ${d.late_count >= 0 ? "+" : ""}${d.late_count} 单`;
      applyPlan(r.plan);
      setTimeout(() => modal.classList.add("hidden"), 1500);
    } catch (e) {
      out.textContent = "插单失败：" + e.message;
    }
  };
}

/* ---------------- 管理 ---------------- */
const MANAGE_RENDERERS = {
  async orders() {
    const { orders } = await getJSON("/api/orders");
    return `<table><tr><th>订单号</th><th>站点</th><th>时窗</th><th>重量</th><th>状态</th><th></th></tr>
      ${orders.map(o => `<tr><td>${o.order_no}</td><td>${o.node}</td>
        <td>${fmt(o.window_start)}-${fmt(o.window_end)}</td><td>${o.weight} kg</td><td>${o.status}</td>
        <td><button class="btn-sm" data-del="${o.order_no}">删除</button></td></tr>`).join("")}
      </table><p class="hint">共 ${orders.length} 条订单。</p>`;
  },
  async settings() {
    const s = await getJSON("/api/settings");
    const fields = [
      ["co2_per_km", "碳排放系数 kg/km"], ["fuel_price", "油价 元/L"],
      ["fuel_per_km", "百公里油耗换算 L/km"], ["labor_per_vehicle", "人工 元/车/天"],
      ["depreciation_per_km", "折旧 元/km"], ["service_min", "每站服务 分钟"],
      ["late_penalty", "超时惩罚权重"], ["departure_hour", "默认发车小时"],
    ];
    return `<div class="form-grid">${fields.map(([k, label]) =>
      `<label>${label} <input id="set_${k}" value="${s[k]}"></label>`).join("")}</div>
      <button id="saveSettings" class="primary">保存配置</button>
      <p class="hint">修改后重新生成方案即可生效；碳排系数与成本参数会影响 KPI。</p>`;
  },
  async logs() {
    const { logs } = await getJSON("/api/logs");
    return `<table><tr><th>时间</th><th>操作人</th><th>操作</th><th>详情</th></tr>
      ${logs.map(l => `<tr><td>${l.created_at}</td><td>${l.operator}</td><td>${l.action}</td><td>${l.detail || ""}</td></tr>`).join("")}
      </table>`;
  },
  async dict() {
    return `<table>
      <tr><th>字典</th><th>取值</th><th>说明</th></tr>
      <tr><td>温控类型</td><td>0 / 1 / 2</td><td>常温 / 冷藏 / 冷冻</td></tr>
      <tr><td>车辆类型</td><td>van / truck / cold</td><td>厢货 / 货车 / 冷链车</td></tr>
      <tr><td>订单状态</td><td>待调度 / 已调度 / 已完成 / 已作废</td><td>订单生命周期</td></tr>
      <tr><td>种别码</td><td>1~9</td><td>关键字/标识符/整型/浮点/字符/字符串/运算符/界符/预处理</td></tr>
      </table>`;
  },
  async drivers() {
    const { drivers } = await getJSON("/api/drivers");
    return `<table><tr><th>司机</th><th>车牌</th><th>订单</th><th>里程</th><th>准点率</th><th>成本</th></tr>
      ${drivers.map(d => `<tr><td>${d.driver}</td><td>${d.plate}</td><td>${d.orders}</td>
        <td>${d.km} km</td><td>${d.on_time_rate}%</td><td>${d.cost} 元</td></tr>`).join("")}</table>`;
  },
  async customers() {
    const { customers } = await getJSON("/api/customers");
    return `<table><tr><th>客户</th><th>电话</th><th>订单数</th><th>累计重量</th></tr>
      ${customers.map(c => `<tr><td>${c.contact}</td><td>${c.phone}</td><td>${c.order_count}</td>
        <td>${(c.total_weight || 0).toFixed(1)} kg</td></tr>`).join("")}</table>`;
  },
};

function fmt(min) {
  const m = Math.round(min);
  return String(Math.floor(m / 60)).padStart(2, "0") + ":" + String(m % 60).padStart(2, "0");
}

async function showManage(tab) {
  document.querySelectorAll(".mtab").forEach(b => b.classList.toggle("active", b.dataset.mtab === tab));
  const body = document.getElementById("manageBody");
  body.innerHTML = "<p class='hint'>加载中…</p>";
  body.innerHTML = await MANAGE_RENDERERS[tab]();
  if (tab === "orders") {
    body.querySelectorAll("[data-del]").forEach(btn => btn.onclick = async () => {
      const no = btn.getAttribute("data-del");
      if (!confirm(`删除订单 ${no}？`)) return;
      await getJSON("/api/delete_order", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ order_no: no }),
      });
      showManage("orders");
      runDispatch();
    });
  }
  if (tab === "settings") {
    document.getElementById("saveSettings").onclick = async () => {
      const data = {};
      ["co2_per_km", "fuel_price", "fuel_per_km", "labor_per_vehicle",
        "depreciation_per_km", "service_min", "late_penalty", "departure_hour"]
        .forEach(k => data[k] = document.getElementById("set_" + k).value);
      await getJSON("/api/settings", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
      alert("配置已保存，重新生成方案后生效");
      runDispatch();
    };
  }
}

function initManageModal() {
  const modal = document.getElementById("manageModal");
  document.getElementById("manageBtn").onclick = () => { modal.classList.remove("hidden"); showManage("orders"); };
  document.getElementById("manageClose").onclick = () => modal.classList.add("hidden");
  document.querySelectorAll(".mtab").forEach(b => b.onclick = () => showManage(b.dataset.mtab));
  document.getElementById("exportOrders").onclick = () => { window.location = "/api/export/orders"; };
  document.getElementById("resetBtn").onclick = async () => {
    if (!confirm("确定恢复 30 条演示订单？将清空当前所有订单和方案。")) return;
    await getJSON("/api/reset", { method: "POST", body: "{}" });
    modal.classList.add("hidden");
    runDispatch();
  };
}

/* ---------------- 初始化 ---------------- */
function initTabs() {
  document.querySelectorAll(".tab").forEach(tab => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach(t => t.classList.remove("active"));
      document.querySelectorAll(".tab-body").forEach(b => b.classList.add("hidden"));
      tab.classList.add("active");
      document.getElementById("tab-" + tab.dataset.tab).classList.remove("hidden");
    });
  });
}

document.addEventListener("DOMContentLoaded", () => {
  initTabs();
  initImportModal();
  initInsertModal();
  initManageModal();
  document.getElementById("runBtn").onclick = runDispatch;
  document.getElementById("exportBtn").onclick = () => { window.location = "/api/export/routes"; };
  document.getElementById("askBtn").onclick = ask;
  document.getElementById("askInput").addEventListener("keydown", e => { if (e.key === "Enter") ask(); });
  runDispatch();
});
