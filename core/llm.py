# -*- coding: utf-8 -*-
"""DeepSeek 大模型接入：方案解释与问答，未配置 API Key 时自动降级为模板输出。"""
import json
import os
import urllib.request

API_KEY = os.environ.get("DEEPSEEK_API_KEY", "").strip()
API_URL = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-chat"


def _chat(messages, timeout=20):
    body = json.dumps({"model": MODEL, "messages": messages, "temperature": 0.3}).encode("utf-8")
    req = urllib.request.Request(API_URL, data=body, method="POST", headers={
        "Content-Type": "application/json",
        "Authorization": f"Bearer {API_KEY}",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"].strip()


def explain_plan(plan, metrics):
    """用自然语言解释调度方案；无 API Key 或调用失败时走模板。"""
    if API_KEY:
        try:
            prompt = (
                "你是物流调度助手。请用 120 字以内解释以下配送方案为什么合理，"
                "指出成本、时效、碳排放三方面的权衡结果：\n"
                + json.dumps({"metrics": metrics}, ensure_ascii=False)
                + "\n路线概要：" + json.dumps(
                    [{"plate": r["plate"], "orders": r["order_count"], "km": r["distance_km"],
                      "co2": r["co2_kg"], "finish": r["finish"], "late": r["late_count"]}
                     for r in plan["routes"]], ensure_ascii=False)
            )
            return _chat([{"role": "user", "content": prompt}])
        except Exception as e:
            print("DeepSeek 调用失败，降级为模板：", e)
    return _template_explain(plan, metrics)


def _template_explain(plan, metrics):
    routes = plan["routes"]
    total_orders = sum(r["order_count"] for r in routes)
    return (
        f"本次方案共派出 {len(routes)} 辆车，完成 {total_orders} 个订单，"
        f"总里程 {metrics['total_km']} km、总碳排放 {metrics['total_co2']} kg，"
        f"预计最晚 {metrics['last_finish']} 完成。"
        f"车辆平均装载率 {metrics['load_rate']}%，超时订单 {metrics['late_count']} 个。"
        "系统优先把时间窗紧、重量大的订单分配给载重与路线匹配的车辆，"
        "再用 2-opt 调整访问顺序以减少绕行；"
        "相比按订单顺序直送，里程和碳排放都有明显下降。"
    )


def answer(question, context):
    """调度问答：有 Key 时调用大模型，否则用规则匹配回答。"""
    if API_KEY:
        try:
            prompt = ("你是物流调度助手，请基于以下数据用中文回答，控制在 100 字以内。\n"
                      f"数据：{json.dumps(context, ensure_ascii=False)}\n问题：{question}")
            return _chat([{"role": "user", "content": prompt}])
        except Exception as e:
            print("DeepSeek 调用失败，降级为规则回答：", e)
    return _rule_answer(question, context)


def _rule_answer(q, ctx):
    m = ctx.get("metrics", {})
    ql = (q or "").lower()
    if any(k in ql for k in ("碳", "co2", "排放")):
        return f"当前方案总碳排放约 {m.get('total_co2', '-')} kg，平均每公里 {m.get('co2_per_km', '-')} kg。低碳路径通过降低空驶和绕行来减碳。"
    if any(k in ql for k in ("准点", "超时", "准时")):
        return f"当前方案超时订单 {m.get('late_count', 0)} 个，准点率约 {m.get('on_time_rate', '-')}%。"
    if any(k in ql for k in ("为什么", "解释", "理由")):
        return ("方案先用插入法把订单分配到载重合适的车辆，再用 2-opt 优化访问顺序，"
                "因此总里程较短；低碳方案则优先选择通行速度较高、绕行较少的路段。")
    if any(k in ql for k in ("几辆", "车辆", "派车")):
        return f"本次共派出 {m.get('vehicle_count', '-')} 辆车，平均装载率 {m.get('load_rate', '-')}%。"
    return "可以问我：为什么这样排线、碳排放多少、准点率如何、派了几辆车。" + \
           (f" 当前总里程 {m.get('total_km', '-')} km，总碳排 {m.get('total_co2', '-')} kg。")
