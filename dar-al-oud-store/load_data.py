"""Loads store.sql into a MySQL database.

WARNING: store.sql drops and recreates all four store tables (products,
orders, order_items and product_descriptions). Run this once on an empty
database, never on a live store.

Uses the same settings as the app (DB_HOST, DB_PORT, DB_USER, DB_PASSWORD,
DB_NAME, DB_SSL_CA), from environment variables or a .env file. Use a
database user that can create tables.

    python load_data.py --yes
"""
import os
import sys

import pymysql
from dotenv import load_dotenv
from pymysql.constants import CLIENT

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

if "--yes" not in sys.argv:
    sys.exit("This replaces all store tables. Re-run with --yes to continue.")

config = {
    "host": os.environ.get("DB_HOST", "localhost"),
    "port": int(os.environ.get("DB_PORT", "3306")),
    "user": os.environ.get("DB_USER", "store"),
    "password": os.environ.get("DB_PASSWORD", ""),
    "database": os.environ.get("DB_NAME", "store"),
    "charset": "utf8mb4",
    "client_flag": CLIENT.MULTI_STATEMENTS,
    "connect_timeout": 10,
}
if os.environ.get("DB_SSL_CA"):
    config.update(ssl_ca=os.environ["DB_SSL_CA"], ssl_verify_cert=True, ssl_verify_identity=True)

sql_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "store.sql")
with open(sql_path, encoding="utf-8") as f:
    sql = f.read()

conn = pymysql.connect(**config)
with conn.cursor() as cur:
    cur.execute(sql)
    while cur.nextset():
        pass
    conn.commit()
    cur.execute("SELECT (SELECT COUNT(*) FROM products), (SELECT COUNT(*) FROM orders)")
    products, orders = cur.fetchone()
conn.close()
print(f"Loaded {products} products and {orders} orders into {config['database']} on {config['host']}.")
