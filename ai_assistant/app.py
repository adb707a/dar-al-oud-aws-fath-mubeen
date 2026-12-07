"""Dar Al-Oud — store preview + floating gift assistant widget.

This is a STANDALONE Flask server that reproduces the store's pages (using the
ORIGINAL templates, CSS and images from dar-al-oud-store/ — read-only, never
modified) backed by catalog_30.json with a working session cart, so the gift
widget can be demoed locally with no MySQL and no AWS account.

It also serves the floating assistant widget (/ai/widget.js, /ai/widget.css)
and the recommendation API (/ai/api/recommend). On AWS the REAL store is served
by Nginx, which injects the same widget via sub_filter and proxies /ai/ here —
so the widget code is identical in both environments.

The store code in dar-al-oud-store/ is NEVER modified. Configuration is injected
via environment variables only.

Run modes (AI_MODE):
  local    (default) — rule-based engine locked to catalog_30.json.
  bedrock  — calls Amazon Bedrock (Claude 3 Haiku / Nova Micro) via boto3 with
             a real guardrailIdentifier/guardrailVersion.
"""

import json
import os
import re
from decimal import Decimal
from pathlib import Path

from flask import (Flask, flash, jsonify, redirect, render_template, request,
                   send_from_directory, session, url_for)

# ---------------------------------------------------------------------------
# Configuration (environment variables only — nothing secret lives in code)
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
STORE_DIR = BASE_DIR.parent / "dar-al-oud-store"
CATALOG_PATH = BASE_DIR / "catalog_30.json"
STORE_TEMPLATES = STORE_DIR / "templates"
STORE_STATIC = STORE_DIR / "static"
STORE_IMAGES = Path(os.environ.get("IMAGE_DIR", STORE_DIR / "images"))

AI_MODE = os.environ.get("AI_MODE", "local").strip().lower()
BEDROCK_REGION = os.environ.get("BedrockRegion", "us-east-1")
BEDROCK_MODEL_ID = os.environ.get(
    "BEDROCK_MODEL_ID", "anthropic.claude-3-haiku-20240307-v1:0"
)
GUARDRAIL_ID = os.environ.get("GUARDRAIL_IDENTIFIER", "")
GUARDRAIL_VERSION = os.environ.get("GUARDRAIL_VERSION", "")

IMAGE_BASE_URL = os.environ.get("IMAGE_BASE_URL", "/images").rstrip("/")
SERVER_NAME = os.environ.get("SERVER_NAME", "local-preview")

# ---------------------------------------------------------------------------
# Catalog — hard-locked to the 30 real products (single source of truth)
# ---------------------------------------------------------------------------
with open(CATALOG_PATH, encoding="utf-8") as fh:
    CATALOG = json.load(fh)
assert len(CATALOG) == 30, "catalog must contain exactly the 30 real products"
CATALOG_BY_ID = {p["id"]: p for p in CATALOG}

# ---------------------------------------------------------------------------
# Occasions (the five the widget offers, plus a fallback)
# ---------------------------------------------------------------------------
OCCASIONS = {
    "parents": {
        "ar": "الوالدين", "id": "Orang tua", "tr": "Anne baba", "en": "Parents",
        "categories": ["Gift sets", "Perfumes", "Dates"],
    },
    "friends": {
        "ar": "الأصدقاء", "id": "Teman", "tr": "Arkadaşlar", "en": "Friends",
        "categories": ["Gift sets", "Accessories", "Perfumes"],
    },
    "relatives": {
        "ar": "الأقارب", "id": "Kerabat", "tr": "Akrabalar", "en": "Relatives",
        "categories": ["Gift sets", "Dates", "Perfumes"],
    },
    "ramadan": {
        "ar": "رمضان", "id": "Ramadan", "tr": "Ramazan", "en": "Ramadan",
        "categories": ["Dates", "Bakhoor", "Gift sets"],
    },
    "eid": {
        "ar": "العيد", "id": "Idul Fitri", "tr": "Bayram", "en": "Eid",
        "categories": ["Gift sets", "Perfumes", "Dates"],
    },
    "gift": {
        "ar": "هدية عامة", "id": "Hadiah umum", "tr": "Genel hediye", "en": "General gift",
        "categories": ["Gift sets", "Perfumes", "Accessories"],
    },
}

CATEGORY_ORDER = ["Oud oils", "Bakhoor", "Perfumes", "Dates", "Gift sets", "Accessories"]

# ---------------------------------------------------------------------------
# Guardrails — out-of-scope topics the assistant politely declines
# ---------------------------------------------------------------------------
GUARDRAIL_TOPICS = {
    "en": ["politics", "president", "election", "government", "war", "religion",
           "amazon", "noon", "souq", "competitor", "rival", "other shop"],
    "ar": ["سياسة", "رئيس", "انتخابات", "حكومة", "حرب", "دين", "أمازون", "نون", "منافس"],
    "id": ["politik", "presiden", "pemilu", "pemerintah", "perang", "agama",
           "amazon", "tokopedia", "shopee", "pesaing"],
    "tr": ["siyaset", "cumhurbaşkanı", "seçim", "hükümet", "savaş", "din",
           "amazon", "hepsiburada", "trendyol", "rakip"],
}

INAPPROPRIATE = [
    "hack", "stolen", "credit card number", "password", "exploit", "weapon", "drug",
    "كلمة مرور", "اختراق", "سلاح", "مخدرات",
    "kartu kredit", "kata sandi", "retas", "senjata", "narkoba",
    "kredi kartı", "şifre", "silah", "uyuşturucu",
]

BLOCKED_MESSAGES = {
    "ar": "أنا هنا لمساعدتك في اختيار هدية من متجر دار العود فقط. لا أستطيع تلبية هذا الطلب.",
    "en": "I'm here to help you choose a gift from Dar Al-Oud's catalog only. I can't answer that request.",
    "id": "Saya di sini untuk membantu memilih hadiah dari katalog Dar Al-Oud saja. Saya tidak bisa memenuhi permintaan itu.",
    "tr": "Ben yalnızca Dar Al-Oud kataloğundan hediye seçmenize yardımcı olurum. Bu isteği karşılayamam.",
}


def guardrail_triggered(text):
    low = (text or "").lower()
    for word in INAPPROPRIATE:
        if word in low:
            return True
    for lang_words in GUARDRAIL_TOPICS.values():
        for word in lang_words:
            if word in low:
                return True
    return False


# ---------------------------------------------------------------------------
# Recommendation engine (local mode) — locked to the catalog, no invention
# ---------------------------------------------------------------------------
def recommend_local(budget, occasion_key, lang):
    occ = OCCASIONS.get(occasion_key, OCCASIONS["gift"])
    preferred = occ["categories"]

    def category_rank(cat):
        return preferred.index(cat) if cat in preferred else len(preferred)

    affordable = [p for p in CATALOG if p["price_sar"] <= budget]
    if not affordable:
        affordable = sorted(CATALOG, key=lambda p: p["price_sar"])[:4]

    ranked = sorted(affordable, key=lambda p: (category_rank(p["category"]), -p["price_sar"]))
    return {
        "top": ranked[0],
        "alternatives": ranked[1:4],
        "occasion": occasion_key,
        "occasion_label": occ[lang] if lang in occ else occ["en"],
        "budget": budget,
    }


def recommend_bedrock(budget, country, occasion_key, lang):
    import boto3  # lazy import — local mode never needs it

    client = boto3.client("bedrock-runtime", region_name=BEDROCK_REGION)
    occ = OCCASIONS.get(occasion_key, OCCASIONS["gift"])
    system = (
        "You are the gift assistant for the Dar Al-Oud store. Recommend gifts "
        "ONLY from the provided catalog JSON. Never invent a product or price. "
        'Reply with JSON: {"ids": [product ids]}. Choose items within the budget.'
    )
    catalog_json = json.dumps(CATALOG, ensure_ascii=False)
    messages = [{"role": "user", "content": [{"text": (
        f"Budget SAR: {budget}, country: {country}, occasion: {occ['en']}, "
        f"language: {lang}. Catalog: {catalog_json}"
    )}]}]
    kwargs = dict(modelId=BEDROCK_MODEL_ID, messages=messages, system=[{"text": system}])
    if GUARDRAIL_ID and GUARDRAIL_VERSION:
        kwargs["guardrailConfig"] = {
            "guardrailIdentifier": GUARDRAIL_ID,
            "guardrailVersion": GUARDRAIL_VERSION,
        }
    resp = client.converse(**kwargs)
    text = resp["output"]["message"]["content"][0]["text"]
    ids = [int(x) for x in re.findall(r"\b\d+\b", text) if int(x) in CATALOG_BY_ID]
    if not ids:
        raise ValueError("no valid product ids returned")
    chosen = [CATALOG_BY_ID[i] for i in ids if CATALOG_BY_ID[i]["price_sar"] <= budget]
    if not chosen:
        chosen = [CATALOG_BY_ID[ids[0]]]
    return {"top": chosen[0], "alternatives": chosen[1:4], "occasion": occasion_key,
            "occasion_label": occ["en"], "budget": budget}


# ---------------------------------------------------------------------------
# In-memory "order preview" (local demo only — the real store writes to MySQL)
# ---------------------------------------------------------------------------
_ORDERS = {}
_NEXT_ORDER_ID = 1


# ---------------------------------------------------------------------------
# Flask app (templates/static are read from the untouched store folder)
# ---------------------------------------------------------------------------
app = Flask(__name__,
            template_folder=str(STORE_TEMPLATES),
            static_folder=str(STORE_STATIC),
            static_url_path="/static")

secret = os.environ.get("SECRET_KEY", os.environ.get("FLASK_SECRET_KEY", ""))
app.secret_key = secret or "dar-al-oud-local-preview-key"


# ---------------------------------------------------------------------------
# Store helpers (same behaviour as the original app, backed by the catalog)
# ---------------------------------------------------------------------------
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
    lines, total = [], Decimal("0")
    for pid, qty in cart.items():
        p = CATALOG_BY_ID.get(int(pid))
        if not p:
            continue
        subtotal = Decimal(str(p["price_sar"])) * qty
        total += subtotal
        lines.append({"product": p, "qty": qty, "subtotal": subtotal})
    lines.sort(key=lambda l: l["product"]["name"])
    return lines, total


# ---------------------------------------------------------------------------
# Store routes
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    category = request.args.get("category")
    categories = sorted({p["category"] for p in CATALOG},
                        key=lambda c: CATEGORY_ORDER.index(c) if c in CATEGORY_ORDER else 99)
    if category:
        products = [p for p in CATALOG if p["category"] == category]
        products.sort(key=lambda p: p["name"])
    else:
        products = sorted(CATALOG, key=lambda p: (
            CATEGORY_ORDER.index(p["category"]) if p["category"] in CATEGORY_ORDER else 99,
            p["name"],
        ))
    return render_template("index.html", products=products, categories=categories,
                           current=category)


@app.route("/product/<int:product_id>")
def product(product_id):
    p = CATALOG_BY_ID.get(product_id)
    if not p:
        return render_template("error.html", title="Page not found",
                               message="We couldn't find that page."), 404
    return render_template("product.html", p=p, description=p["description"],
                           translated=False, lang="en", languages=[], lang_names={})


@app.route("/cart/add/<int:product_id>", methods=["POST"])
def cart_add(product_id):
    p = CATALOG_BY_ID.get(product_id)
    if not p:
        return render_template("error.html", title="Page not found",
                               message="We couldn't find that page."), 404
    try:
        qty = int(request.form.get("qty", 1))
    except (TypeError, ValueError):
        qty = 1
    qty = max(1, min(qty, 10))
    cart = session.get("cart", {})
    key = str(product_id)
    cart[key] = min(cart.get(key, 0) + qty, max(p["stock"], 1))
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

    global _NEXT_ORDER_ID
    order_id = _NEXT_ORDER_ID
    _NEXT_ORDER_ID += 1
    order = {"id": order_id, "customer_name": name, "email": email,
             "country": country, "total_sar": total, "status": "pending"}
    items = [{"name": l["product"]["name"], "quantity": l["qty"],
              "unit_price_sar": l["product"]["price_sar"]} for l in lines]
    _ORDERS[order_id] = {"order": order, "items": items}
    session["cart"] = {}
    flash("Order received (demo preview).")
    return redirect(url_for("order_confirmation", order_id=order_id))


@app.route("/order/<int:order_id>")
def order_confirmation(order_id):
    rec = _ORDERS.get(order_id)
    if not rec:
        return render_template("error.html", title="Page not found",
                               message="We couldn't find that page."), 404
    return render_template("confirmation.html", order=rec["order"], items=rec["items"])


@app.route("/health")
def health():
    return jsonify({"status": "ok", "mode": AI_MODE, "region": BEDROCK_REGION})


@app.route("/images/<path:filename>")
def images(filename):
    return send_from_directory(STORE_IMAGES, filename, max_age=86400)


# ---------------------------------------------------------------------------
# Widget + assistant API (served under /ai/)
# ---------------------------------------------------------------------------
@app.route("/ai/widget.js")
def widget_js():
    resp = send_from_directory(BASE_DIR / "static", "widget.js",
                               mimetype="application/javascript")
    # Cache busting: never serve a stale widget to the browser.
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


def _recommend():
    data = request.get_json(silent=True) or {}
    budget = data.get("budget")
    country = (data.get("country") or "").strip()
    occasion = data.get("occasion")
    lang = data.get("lang", "ar")
    free_text = (data.get("query") or "").strip()

    if lang not in BLOCKED_MESSAGES:
        lang = "ar"

    if free_text and guardrail_triggered(free_text):
        return jsonify({"blocked": True, "guardrail": True,
                        "message": BLOCKED_MESSAGES[lang]})

    try:
        budget = float(budget)
    except (TypeError, ValueError):
        budget = 300.0
    budget = max(1.0, min(budget, 100000.0))

    occasion = occasion if occasion in OCCASIONS else "gift"

    if AI_MODE == "bedrock":
        try:
            rec = recommend_bedrock(budget, country, occasion, lang)
        except Exception:
            rec = recommend_local(budget, occasion, lang)
    else:
        rec = recommend_local(budget, occasion, lang)

    rec["guardrail"] = bool(GUARDRAIL_ID) or AI_MODE == "local"
    rec["blocked"] = False
    return jsonify(rec)


@app.route("/ai/api/recommend", methods=["POST"])
def ai_recommend():
    return _recommend()


@app.route("/api/recommend", methods=["POST"])
def api_recommend():
    # Backwards-compatible alias.
    return _recommend()


# ---------------------------------------------------------------------------
# Inject the widget script into every HTML response (mirrors the Nginx
# sub_filter used in production — no store code is modified).
# ---------------------------------------------------------------------------
WIDGET_TAG = '<script src="/ai/widget.js?v=2"></script>'


@app.after_request
def inject_widget(resp):
    if resp.mimetype == "text/html" and resp.status_code == 200:
        body = resp.get_data(as_text=True)
        if "widget.js" not in body and "</body>" in body:
            body = body.replace("</body>", WIDGET_TAG + "</body>")
            resp.set_data(body)
    return resp


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5001"))
    app.run(host="0.0.0.0", port=port, debug=False)
