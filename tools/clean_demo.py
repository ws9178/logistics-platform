# -*- coding: utf-8 -*-
"""清理演示数据库中的测试订单，恢复到 30 条种子数据。"""
import os
import sqlite3

db = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "logistics.db")
conn = sqlite3.connect(db)
cur = conn.execute("DELETE FROM orders WHERE order_no LIKE 'ORD9%' OR order_no LIKE 'ORD7%'")
conn.commit()
n = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
conn.close()
print(f"已清理 {cur.rowcount} 条测试订单，剩余 {n} 条")
