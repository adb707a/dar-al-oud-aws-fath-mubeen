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
# "Who is it for?" — people only (no occasions). Each person maps to the
# product categories the assistant should prefer for them.
# ---------------------------------------------------------------------------
OCCASIONS = {
    "parents": {
        "ar": "الوالدان", "id": "Orang tua", "tr": "Anne baba", "en": "Parents",
        "categories": ["Oud oils", "Dates", "Accessories"],
    },
    "relatives": {
        "ar": "الأقارب", "id": "Kerabat", "tr": "Akrabalar", "en": "Relatives",
        "categories": ["Dates", "Gift sets", "Perfumes"],
    },
    "friends": {
        "ar": "الأصدقاء", "id": "Teman", "tr": "Arkadaşlar", "en": "Friends",
        "categories": ["Perfumes", "Accessories", "Gift sets"],
    },
    "formal": {
        "ar": "إهداء رسمي", "id": "Hadiah resmi", "tr": "Resmi hediye", "en": "Formal gift",
        "categories": ["Gift sets", "Oud oils", "Accessories"],
    },
    "self": {
        "ar": "لنفسي", "id": "Untuk diri sendiri", "tr": "Kendim için", "en": "For myself",
        "categories": ["Perfumes", "Oud oils", "Accessories"],
    },
}

# ---------------------------------------------------------------------------
# Elegant reason text (Modern Standard Arabic + translations). The reason
# names the product, stays within budget, and mentions the country naturally
# (ease of carrying / shipping).
# ---------------------------------------------------------------------------
REASON_OPENERS = {
    "ar": {
        "parents": "هدية تليق بمقام الوالدين",
        "relatives": "هدية تليق بالأقارب وتقرّب القلوب",
        "friends": "اختيار أنيق يقدّره الأصدقاء",
        "formal": "هدية رسمية تليق بمقام الإهداء",
        "self": "خيار مميز تستحقه لنفسك",
    },
    "en": {
        "parents": "A gift worthy of your parents",
        "relatives": "A gift that honours your relatives",
        "friends": "An elegant pick friends will appreciate",
        "formal": "A formal gift suited to the occasion",
        "self": "A special treat for yourself",
    },
    "id": {
        "parents": "Hadiah yang layak untuk orang tua Anda",
        "relatives": "Hadiah yang pantas untuk kerabat",
        "friends": "Pilihan elegan yang disukai teman",
        "formal": "Hadiah resmi yang pantas",
        "self": "Pilihan istimewa untuk diri sendiri",
    },
    "tr": {
        "parents": "Anne babanıza yakışan bir hediye",
        "relatives": "Akrabalarınıza yakışan bir hediye",
        "friends": "Arkadaşların beğeneceği zarif bir seçim",
        "formal": "Resmi bir hediye",
        "self": "Kendiniz için özel bir seçim",
    },
}

OVER_BUDGET_MESSAGES = {
    "ar": "ميزانيتك ({budget} ريالاً) أدنى من أقل سعر لدينا ({cheapest} ريالاً). أقرب ما لدينا:",
    "en": "Your budget ({budget} SAR) is below our lowest price ({cheapest} SAR). The closest we have:",
    "id": "Anggaran Anda ({budget} SAR) di bawah harga terendah kami ({cheapest} SAR). Yang paling mendekati:",
    "tr": "Bütçeniz ({budget} SAR) en düşük fiyatımızın ({cheapest} SAR) altında. En yakın seçenek:",
}


def build_reason(lang, product, occasion_key, country, budget):
    name = product["name_ar"] if lang == "ar" else product["name"]
    price = product["price_sar"]
    occ = OCCASIONS.get(occasion_key, OCCASIONS["self"])
    opener = REASON_OPENERS.get(lang, REASON_OPENERS["en"]).get(occasion_key, "")
    c = (country or "").strip()

    if lang == "ar":
        country_part = f"، وميسّر الحمل والشحن إلى {c}" if c else ""
        return (f"{opener} — نرشّح لك {name} ({price:.0f} ريالاً)، "
                f"ضمن ميزانيتك ({budget:.0f} ريالاً){country_part}.")
    if lang == "en":
        country_part = f", easy to carry and ship to {c}" if c else ""
        return (f"{opener} — we suggest {name} ({price:.0f} SAR), "
                f"within your {budget:.0f} SAR budget{country_part}.")
    if lang == "id":
        country_part = f", mudah dibawa dan dikirim ke {c}" if c else ""
        return (f"{opener} — kami sarankan {name} ({price:.0f} SAR), "
                f"sesuai anggaran Anda {budget:.0f} SAR{country_part}.")
    country_part = f", {c} adresine taşıması ve gönderimi kolay" if c else ""
    return (f"{opener} — {name} ({price:.0f} SAR) öneriyoruz, "
            f"{budget:.0f} SAR bütçeniz dahilinde{country_part}.")

# ---------------------------------------------------------------------------
# Free luxury gift wrap + greeting card (at the store's expense). The card
# message is an elegant dedication generated per recipient and per language.
# ---------------------------------------------------------------------------
GIFT_CARD_MESSAGES = {
    "ar": {
        "parents": "إلى أعزّ الناس، بكلّ الحبّ والامتنان.",
        "relatives": "إلى أقاربنا الأعزاء، بكلّ المودّة والتقدير.",
        "friends": "إلى صديقٍ عزيز، بصدق المحبّة وصفاء الودّ.",
        "formal": "مع أطيب التمنيّات وأصدق التحايا.",
        "self": "إهداءٌ لنفسي، عن استحقاق.",
    },
    "en": {
        "parents": "To my dearest, with all my love and gratitude.",
        "relatives": "To our dear relatives, with warm affection.",
        "friends": "To a dear friend, with heartfelt wishes.",
        "formal": "With our best wishes and warmest regards.",
        "self": "A gift to myself, well deserved.",
    },
    "id": {
        "parents": "Untuk yang tersayang, dengan penuh cinta dan terima kasih.",
        "relatives": "Untuk kerabat terkasih, dengan penuh kasih.",
        "friends": "Untuk sahabat, dengan doa yang tulus.",
        "formal": "Dengan salam hangat dan harapan terbaik.",
        "self": "Hadiah untuk diri sendiri, pantas didapat.",
    },
    "tr": {
        "parents": "En sevdiklerime, sevgi ve minnetle.",
        "relatives": "Değerli akrabalarımıza, içten sevgilerle.",
        "friends": "Sevgili bir dosta, en içten dileklerle.",
        "formal": "En iyi dileklerimizle.",
        "self": "Kendime bir hediye, hak edilmiş.",
    },
}

WRAP_NOTES = {
    "ar": "التغليف الفاخر وبطاقة الإهداء مجانيّان على حساب المتجر، دون أيّ تغيير في أسعار المنتجات.",
    "en": "Luxury gift wrap and the greeting card are complimentary, at the store's expense — product prices are unchanged.",
    "id": "Bungkus mewah dan kartu ucapan gratis, ditanggung toko — harga produk tidak berubah.",
    "tr": "Lüks hediye paketi ve kart ücretsizdir, mağaza karşılar — ürün fiyatları değişmez.",
}

# Budgets at/above this value trigger a complete multi-item gift bundle.
BUNDLE_THRESHOLD = 400.0
BUNDLE_MIN = 2
BUNDLE_MAX = 4


def build_bundle(budget, occasion_key):
    """Build a complete gift bundle of 2–4 distinct products that fit the
    recipient and total close to (but never above) the budget."""
    preferred = OCCASIONS.get(occasion_key, OCCASIONS["self"])["categories"]
    candidates = [p for p in CATALOG if p["price_sar"] <= budget]

    bundle, total = [], 0.0
    used_ids, used_cats = set(), set()

    # Pass 1: one premium item per preferred category (diversity + fit).
    for cat in preferred:
        options = sorted(
            [p for p in candidates if p["category"] == cat and p["id"] not in used_ids],
            key=lambda p: -p["price_sar"],
        )
        for p in options:
            if len(bundle) >= BUNDLE_MAX:
                break
            if total + p["price_sar"] <= budget:
                bundle.append(p)
                total += p["price_sar"]
                used_ids.add(p["id"])
                used_cats.add(cat)
                break

    # Pass 2: fill the remaining budget with items from other categories.
    fill = sorted(
        [p for p in candidates if p["id"] not in used_ids and p["category"] not in used_cats],
        key=lambda p: -p["price_sar"],
    )
    for p in fill:
        if len(bundle) >= BUNDLE_MAX:
            break
        if total + p["price_sar"] <= budget:
            bundle.append(p)
            total += p["price_sar"]
            used_ids.add(p["id"])

    # Pass 3: if we still don't have enough items, relax the diversity rule.
    if len(bundle) < BUNDLE_MIN:
        extra = sorted(
            [p for p in candidates if p["id"] not in used_ids],
            key=lambda p: -p["price_sar"],
        )
        for p in extra:
            if len(bundle) >= BUNDLE_MAX:
                break
            if total + p["price_sar"] <= budget:
                bundle.append(p)
                total += p["price_sar"]
                used_ids.add(p["id"])

    return bundle, total


def build_bundle_reason(lang, bundle, total, occasion_key, country, budget):
    n = len(bundle)
    occ = OCCASIONS.get(occasion_key, OCCASIONS["self"])
    occ_label = occ.get(lang, occ["en"])
    c = (country or "").strip()

    if lang == "ar":
        country_part = f"، وميسّر الحمل والشحن إلى {c}" if c else ""
        return (f"اخترنا لك طقم هدايا متكاملًا من {n} منتجات يناسب {occ_label} — "
                f"بإجمالي {total:.0f} ريالاً ضمن ميزانيتك ({budget:.0f} ريالاً){country_part}.")
    if lang == "en":
        country_part = f", easy to carry and ship to {c}" if c else ""
        return (f"We curated a complete {n}-piece gift set for {occ_label} — "
                f"{total:.0f} SAR in total, within your {budget:.0f} SAR budget{country_part}.")
    if lang == "id":
        country_part = f", mudah dibawa dan dikirim ke {c}" if c else ""
        return (f"Kami merangkai {n} produk hadiah lengkap untuk {occ_label} — "
                f"total {total:.0f} SAR, sesuai anggaran Anda {budget:.0f} SAR{country_part}.")
    country_part = f", {c} adresine taşıması ve gönderimi kolay" if c else ""
    return (f"{occ_label} için {n} parçalık eksiksiz bir hediye seti seçtik — "
            f"toplam {total:.0f} SAR, {budget:.0f} SAR bütçeniz dahilinde{country_part}.")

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
    "ar": "أعتذر، لا أستطيع الإجابة عن هذا الطلب؛ فأنا هنا لمساعدتك في اختيار هدية من متجر دار العود فقط.",
    "en": "I'm sorry, I can only help you choose a gift from Dar Al-Oud's catalog.",
    "id": "Maaf, saya hanya dapat membantu memilih hadiah dari katalog Dar Al-Oud.",
    "tr": "Üzgünüm, yalnızca Dar Al-Oud kataloğundan hediye seçmenize yardımcı olabilirim.",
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
def recommend_local(budget, occasion_key, lang, country=""):
    occ = OCCASIONS.get(occasion_key, OCCASIONS["self"])
    preferred = occ["categories"]

    def category_rank(cat):
        return preferred.index(cat) if cat in preferred else len(preferred)

    affordable = [p for p in CATALOG if p["price_sar"] <= budget]

    if not affordable:
        # Budget is below the cheapest product: explain politely and offer the
        # closest (cheapest) options instead of inventing anything.
        nearest = sorted(CATALOG, key=lambda p: p["price_sar"])[:4]
        cheapest = nearest[0]["price_sar"]
        msg = OVER_BUDGET_MESSAGES.get(lang, OVER_BUDGET_MESSAGES["en"]).format(
            budget=f"{budget:.0f}", cheapest=f"{cheapest:.0f}")
        return {
            "over_budget": True,
            "message": msg,
            "top": nearest[0],
            "alternatives": nearest[1:4],
            "reason": build_reason(lang, nearest[0], occasion_key, country, budget),
            "occasion": occasion_key,
            "occasion_label": occ.get(lang, occ["en"]),
            "budget": budget,
        }

    # Best value = within the upper half of the budget (>= 50%) and matching
    # the person's preferred categories. Avoid suggesting a trivial 45 SAR
    # item when the budget allows a much better match in the 150–300 range.
    threshold = budget * 0.5

    def value_band(p):
        return 0 if p["price_sar"] >= threshold else 1

    ranked = sorted(
        affordable,
        key=lambda p: (category_rank(p["category"]), value_band(p), -p["price_sar"]),
    )
    top = ranked[0]
    return {
        "over_budget": False,
        "top": top,
        "alternatives": ranked[1:4],
        "reason": build_reason(lang, top, occasion_key, country, budget),
        "occasion": occasion_key,
        "occasion_label": occ.get(lang, occ["en"]),
        "budget": budget,
    }


def recommend_bedrock(budget, country, occasion_key, lang):
    import boto3  # lazy import — local mode never needs it

    client = boto3.client("bedrock-runtime", region_name=BEDROCK_REGION)
    occ = OCCASIONS.get(occasion_key, OCCASIONS["self"])
    system = (
        "You are the gift advisor for the Dar Al-Oud store. Recommend gifts "
        "ONLY from the provided catalog JSON. Never invent a product or a price. "
        "Rules: (1) every suggested item MUST cost <= the customer's budget; "
        "(2) prefer the best value close to the budget, not the cheapest item; "
        "(3) prefer categories that suit the recipient; "
        "(4) consider the country for ease of carrying/shipping. "
        'Reply with JSON only: {"ids": [product ids], "reason": "one short sentence"}.'
    )
    catalog_json = json.dumps(CATALOG, ensure_ascii=False)
    messages = [{"role": "user", "content": [{"text": (
        f"Budget SAR: {budget}, recipient: {occ['en']}, country: {country}, "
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
    top = chosen[0]
    return {"top": top, "alternatives": chosen[1:4], "occasion": occasion_key,
            "occasion_label": occ["en"], "budget": budget,
            "reason": build_reason(lang, top, occasion_key, country, budget),
            "over_budget": False}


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
    wrap = bool(data.get("wrap"))

    if lang not in BLOCKED_MESSAGES:
        lang = "ar"

    # Guardrails stay active in the background: they scan every free-text
    # input (the API "query" field and the visible "country" field) so an
    # out-of-scope request is politely refused even without a notes field.
    guard_inputs = f"{free_text} {country}".strip()
    if guard_inputs and guardrail_triggered(guard_inputs):
        return jsonify({"blocked": True, "guardrail": True,
                        "message": BLOCKED_MESSAGES[lang]})

    try:
        budget = float(budget)
    except (TypeError, ValueError):
        budget = 300.0
    budget = max(1.0, min(budget, 100000.0))

    occasion = occasion if occasion in OCCASIONS else "self"

    # Single-product recommendation (local engine or Bedrock).
    if AI_MODE == "bedrock":
        try:
            rec = recommend_bedrock(budget, country, occasion, lang)
        except Exception:
            rec = recommend_local(budget, occasion, lang, country)
    else:
        rec = recommend_local(budget, occasion, lang, country)

    # Large budgets get a complete multi-item gift bundle (2–4 products).
    if not rec.get("over_budget") and budget >= BUNDLE_THRESHOLD:
        bundle, total = build_bundle(budget, occasion)
        if len(bundle) >= BUNDLE_MIN:
            rec = {
                "mode": "bundle",
                "bundle": bundle,
                "bundle_total": round(total, 2),
                "reason": build_bundle_reason(lang, bundle, total, occasion, country, budget),
                "occasion": occasion,
                "occasion_label": OCCASIONS[occasion].get(lang, OCCASIONS[occasion]["en"]),
                "budget": budget,
            }
        else:
            rec["mode"] = "single"
    else:
        rec["mode"] = "single"

    # Free luxury gift wrap + greeting card (prices are never changed).
    rec["wrap"] = wrap
    if wrap:
        rec["gift_card"] = GIFT_CARD_MESSAGES.get(lang, GIFT_CARD_MESSAGES["en"]).get(
            occasion, "")
        rec["wrap_note"] = WRAP_NOTES.get(lang, WRAP_NOTES["en"])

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
WIDGET_TAG = '<script src="/ai/widget.js?v=5"></script>'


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
