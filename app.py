# -*- coding: utf-8 -*-
"""Web 服务：标准库 http.server 提供 API 与静态页面。

运行：python app.py [端口] [绑定地址]
访问：http://127.0.0.1:8000
"""
import json
import mimetypes
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from core import db, roadnet, service

STATIC = os.path.join(BASE, "static")
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
HOST = sys.argv[2] if len(sys.argv) > 2 else "127.0.0.1"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stdout.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))

    # ---------- 响应工具 ----------
    def send_json(self, obj, status=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_file(self, path):
        if not os.path.isfile(path):
            self.send_error(404, "Not Found")
            return
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_csv(self, text, filename):
        data = "\ufeff".encode("utf-8") + text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length).decode("utf-8") if length else ""

    # ---------- 路由 ----------
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        try:
            if path in ("/", "/index.html"):
                self.send_file(os.path.join(STATIC, "index.html"))
            elif path.startswith("/static/"):
                self.send_file(os.path.join(BASE, path.lstrip("/")))
            elif path == "/api/orders":
                self.send_json({"orders": db.list_orders()})
            elif path == "/api/vehicles":
                self.send_json({"vehicles": db.list_vehicles()})
            elif path == "/api/network":
                self.send_json(roadnet.load_network())
            elif path == "/api/plan":
                self.send_json(db.latest_plan() or {})
            elif path == "/api/settings":
                self.send_json(db.get_settings())
            elif path == "/api/logs":
                self.send_json({"logs": db.list_logs()})
            elif path == "/api/customers":
                self.send_json({"customers": db.list_customers()})
            elif path == "/api/drivers":
                self.send_json({"drivers": service.driver_stats()})
            elif path == "/api/track":
                vid = (query.get("vehicle") or ["V1"])[0]
                self.send_json(service.track(vid))
            elif path == "/api/export/routes":
                text, n = service.export_routes_csv()
                self.send_csv(text, "routes.csv")
            elif path == "/api/export/orders":
                text, n = service.export_orders_csv()
                self.send_csv(text, "orders.csv")
            else:
                self.send_error(404, "Not Found")
        except Exception:
            traceback.print_exc()
            self.send_json({"error": "internal error"}, 500)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            body = self.read_body()
            payload = json.loads(body) if body.strip().startswith("{") else {}
            if path == "/api/dispatch":
                hour = int(payload.get("hour", service.DEMO_HOUR))
                self.send_json(service.run_dispatch(hour_index=hour, operator="调度员"))
            elif path == "/api/ask":
                q = (payload.get("question") or "").strip()
                self.send_json({"answer": service.ask(q) if q else "请输入问题。"})
            elif path == "/api/import":
                text = payload.get("csv") or body
                r = db.import_orders_csv(text)
                db.log_action("调度员", "导入订单", f"成功 {r['ok']} 条，批次 {r.get('batch_no')}")
                self.send_json(r)
            elif path == "/api/undo_import":
                r = db.undo_last_import()
                db.log_action("调度员", "撤销导入", r.get("message", ""))
                self.send_json(r)
            elif path == "/api/insert":
                r = service.insert_order(payload, operator="调度员")
                self.send_json(r)
            elif path == "/api/delete_order":
                no = payload.get("order_no") or ""
                n = db.delete_order(no)
                db.log_action("管理员", "删除订单", f"{no}（{n} 条）")
                self.send_json({"deleted": n})
            elif path == "/api/settings":
                saved = db.save_settings(payload)
                db.log_action("管理员", "修改系统设置", json.dumps(payload, ensure_ascii=False))
                self.send_json(saved)
            elif path == "/api/reset":
                db.init_db(force=True)
                db.log_action("管理员", "重置演示数据", "")
                self.send_json({"ok": True})
            else:
                self.send_error(404, "Not Found")
        except ValueError as e:
            self.send_json({"error": str(e)}, 400)
        except Exception as e:
            traceback.print_exc()
            self.send_json({"error": str(e)}, 500)


def main():
    db.init_db()
    roadnet.load_network()
    print(f"服务已启动： http://{HOST}:{PORT}")
    if HOST == "0.0.0.0":
        print("局域网访问：把上面的 0.0.0.0 换成本机 IPv4 地址，其他设备即可打开")
    print("按 Ctrl+C 停止")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
