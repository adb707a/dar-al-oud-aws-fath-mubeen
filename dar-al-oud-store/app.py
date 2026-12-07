"""Dar Al-Oud online store.

A small Flask shop: product catalog, cart, checkout and an orders page.
All settings come from environment variables (see .env.example). A .env file
next to this script is loaded too, without overriding variables already set.
"""
import logging
import os
import re
import secrets
import socket
from decimal import Decimal
from functools import wraps

import pymysql
from dotenv import load_dotenv
from flask import (Flask, Response, abort, flash, g, redirect, render_template,
                   request, send_from_directory, session, url_for)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("dar-al-oud")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

app = Flask(__name__)

secret = os.environ.get("SECRET_KEY")
if not secret:
    secret = secrets.token_hex(32)
    log.warning("SECRET_KEY is not set. Using a random key: carts will be lost "
                "whenever the app restarts or a customer reaches a different server.")
app.secret_key = secret

DB_CONFIG = {
    "host": os.environ.get("DB_HOST", "localhost"),
    "port": int(os.environ.get("DB_PORT", "3306")),
    "user": os.environ.get("DB_USER", "store"),
    "password": os.environ.get("DB_PASSWORD", ""),
    "database": os.environ.get("DB_NAME", "store"),
    "charset": "utf8mb4",
    "cursorclass": pymysql.cursors.DictCursor,
    "connect_timeout": 5,
    "autocommit": False,
}
if os.environ.get("DB_SSL_CA"):
    # Encrypt the database connection and verify the server certificate
    DB_CONFIG.update(ssl_ca=os.environ["DB_SSL_CA"], ssl_verify_cert=True,
                     ssl_verify_identity=True)

IMAGE_BASE_URL = os.environ.get("IMAGE_BASE_URL", "/images").rstrip("/")
IMAGE_DIR = os.environ.get("IMAGE_DIR", os.path.join(BASE_DIR, "images"))
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")
SERVER_NAME = socket.gethostname()
LANG_NAMES = {"en": "English", "ar": "العربية", "id": "Bahasa Indonesia", "ms": "Bahasa Melayu",
              "tr": "Türkçe", "ur": "اردو", "bn": "বাংলা", "fr": "Français"}
LANG_CODE = re.compile(r"^[a-z]{2,3}(-[A-Za-z]{2,4})?$")
CATEGORY_ORDER = ("FIELD(category, 'Oud oils', 'Bakhoor', 'Perfumes', 'Dates', "
                  "'Gift sets', 'Accessories'), category")


# ---------- database ----------

def get_db():
    if "db" not in g:
        g.db = pymysql.connect(**DB_CONFIG)
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query(sql, args=None, one=False):
    with get_db().cursor() as cur:
        cur.execute(sql, args)
        rows = cur.fetchall()
    return (rows[0] if rows else None) if one else rows


@app.errorhandler(pymysql.err.OperationalError)
def db_unavailable(exc):
    log.error("Database unavailable: %s", exc)
    return render_template("error.html", title="We'll be right back",
                           message="The store is temporarily unavailable. Please try again in a minute."), 503


@app.errorhandler(404)
def not_found(_exc):
    return render_template("error.html", title="Page not found",
                           message="We couldn't find that page."), 404


# ---------- helpers ----------

@app.context_processor
def inject_globals():
    cart = session.get("cart", {})
    return {
        "cart_count": sum(cart.values()),
        "server_name": SERVER_NAME,
        "image_url": lambda name: f"{IMAGE_BASE_URL}/{name}",
    }


def cart_lines():
    cart = session.get("cart", {})
    if not cart:
        return [], Decimal("0")
    ids = [int(pid) for pid in cart]
    placeholders = ",".join(["%s"] * len(ids))
    products = query(f"SELECT * FROM products WHERE id IN ({placeholders})", ids)
    lines, total = [], Decimal("0")
    for p in sorted(products, key=lambda p: p["name"]):
        qty = cart[str(p["id"])]
        subtotal = p["price_sar"] * qty
        total += subtotal
        lines.append({"product": p, "qty": qty, "subtotal": subtotal})
    return lines, total


def description_languages():
    """Languages that have at least one translated description (English is always available)."""
    try:
        rows = query("SELECT DISTINCT lang FROM product_descriptions ORDER BY lang")
    except pymysql.err.ProgrammingError:  # table not created yet (older database)
        return []
    return [r["lang"] for r in rows if r["lang"] != "en"]


def translated_description(product_id, lang):
    if lang == "en":
        return None
    try:
        row = query("SELECT description FROM product_descriptions WHERE product_id = %s AND lang = %s",
                    (product_id, lang), one=True)
    except pymysql.err.ProgrammingError:
        return None
    return row["description"] if row else None


def admin_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not ADMIN_PASSWORD:
            abort(404)
        auth = request.authorization
        if not auth or not secrets.compare_digest(auth.password or "", ADMIN_PASSWORD):
            return Response("Login required", 401, {"WWW-Authenticate": 'Basic realm="Dar Al-Oud admin"'})
        return view(*args, **kwargs)
    return wrapper


# ---------- routes ----------

@app.route("/health")
def health():
    return {"status": "ok", "server": SERVER_NAME}


@app.route("/images/<path:filename>")
def images(filename):
    return send_from_directory(IMAGE_DIR, filename, max_age=86400)


@app.route("/")
def index():
    category = request.args.get("category")
    categories = [r["category"] for r in query(
        f"SELECT DISTINCT category FROM products ORDER BY {CATEGORY_ORDER}")]
    if category:
        products = query("SELECT * FROM products WHERE category = %s ORDER BY name", (category,))
    else:
        products = query(f"SELECT * FROM products ORDER BY {CATEGORY_ORDER}, name")
    return render_template("index.html", products=products, categories=categories, current=category)


@app.route("/product/<int:product_id>")
def product(product_id):
    p = query("SELECT * FROM products WHERE id = %s", (product_id,), one=True)
    if not p:
        abort(404)
    lang = session.get("lang", "en")
    description = translated_description(product_id, lang)
    languages = description_languages()
    return render_template("product.html", p=p, description=description or p["description"],
                           translated=description is not None, lang=lang,
                           languages=(["en"] + languages) if languages else [],
                           lang_names=LANG_NAMES)


@app.route("/lang/<code>")
def set_language(code):
    if not LANG_CODE.match(code):
        abort(404)
    session["lang"] = code
    return redirect(request.referrer or url_for("index"))


@app.route("/cart/add/<int:product_id>", methods=["POST"])
def cart_add(product_id):
    p = query("SELECT id, name, stock FROM products WHERE id = %s", (product_id,), one=True)
    if not p:
        abort(404)
    try:
        qty = int(request.form.get("qty", 1))
    except (TypeError, ValueError):
        qty = 1
    qty = max(1, min(qty, 10))
    cart = session.get("cart", {})
    key = str(product_id)
    cart[key] = min(cart.get(key, 0) + qty, p["stock"])
    session["cart"] = cart
    flash(f"Added {p['name']} to your cart.")
    return redirect(request.referrer or url_for("index"))


@app.route("/cart/remove/<int:product_id>", methods=["POST"])
def cart_remove(product_id):
    cart = session.get("cart", {})
    cart.pop(str(product_id), None)
    session["cart"] = cart
    return redirect(url_for("cart"))


@app.route("/cart")
def cart():
    lines, total = cart_lines()
    return render_template("cart.html", lines=lines, total=total)


@app.route("/checkout", methods=["GET", "POST"])
def checkout():
    lines, total = cart_lines()
    if not lines:
        return redirect(url_for("index"))
    if request.method == "GET":
        return render_template("checkout.html", lines=lines, total=total)

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    country = request.form.get("country", "").strip()
    if not (name and email and country):
        flash("Please fill in your name, email and country.")
        return render_template("checkout.html", lines=lines, total=total), 400

    db = get_db()
    try:
        with db.cursor() as cur:
            for line in lines:
                updated = cur.execute(
                    "UPDATE products SET stock = stock - %s WHERE id = %s AND stock >= %s",
                    (line["qty"], line["product"]["id"], line["qty"]))
                if not updated:
                    raise ValueError(f"Sorry, {line['product']['name']} is out of stock.")
            cur.execute("INSERT INTO orders (customer_name, email, country, total_sar, status) "
                        "VALUES (%s, %s, %s, %s, 'pending')", (name, email, country, total))
            order_id = cur.lastrowid
            cur.executemany(
                "INSERT INTO order_items (order_id, product_id, quantity, unit_price_sar) VALUES (%s, %s, %s, %s)",
                [(order_id, l["product"]["id"], l["qty"], l["product"]["price_sar"]) for l in lines])
        db.commit()
    except ValueError as exc:
        db.rollback()
        flash(str(exc))
        return redirect(url_for("cart"))
    except Exception:
        db.rollback()
        raise

    session.pop("cart", None)
    session["orders"] = (session.get("orders", []) + [order_id])[-10:]
    log.info("Order %s placed: %s SAR from %s", order_id, total, country)
    return redirect(url_for("order_confirmation", order_id=order_id))


@app.route("/order/<int:order_id>")
def order_confirmation(order_id):
    if order_id not in session.get("orders", []):
        abort(404)
    order = query("SELECT * FROM orders WHERE id = %s", (order_id,), one=True)
    if not order:
        abort(404)
    items = query("SELECT oi.*, p.name FROM order_items oi JOIN products p ON p.id = oi.product_id "
                  "WHERE oi.order_id = %s", (order_id,))
    return render_template("confirmation.html", order=order, items=items)


@app.route("/admin/orders")
@admin_required
def admin_orders():
    orders = query("SELECT * FROM orders ORDER BY created_at DESC, id DESC LIMIT 50")
    stats = query("SELECT COUNT(*) AS n, COALESCE(SUM(total_sar), 0) AS revenue FROM orders", one=True)
    return render_template("admin_orders.html", orders=orders, stats=stats)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")), debug=False)
