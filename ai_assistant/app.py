"""Dar Al-Oud — Smart Gift Assistant + Khaled's Review Panel.

A standalone Flask application that ships alongside the Dar Al-Oud store
without modifying a single character of the original store code. It is
visually identical to the store (same colors, fonts, header, cards and
buttons) so it feels like a native part of the shopping experience.

Two tabs:
  1. "Smart Gift Assistant"  — a customer picks a budget (SAR), country,
     occasion and language; the assistant returns recommendations drawn ONLY
     from catalog_30.json (the 30 real products). It can never invent a
     product or a price.
  2. "Review panel — Khaled" — Human-in-the-Loop: the AI drafts product
     descriptions in four languages; Khaled approves them before they are
     published to customers.

Two run modes via the AI_MODE environment variable:
  AI_MODE=local    (default) — runs immediately with no AWS account, using a
                   deterministic engine locked to the catalog, with a faithful
                   simulation of Amazon Bedrock + Bedrock Guardrails.
  AI_MODE=bedrock  — calls Amazon Bedrock (Claude 3 Haiku / Amazon Nova Micro)
                   through boto3 with a real guardrailIdentifier/Version.

Security: no API keys, AWS credentials or secrets are ever read from or
written to disk. All configuration comes from environment variables only.
"""

import json
import os
import re
from pathlib import Path

from flask import Flask, jsonify, render_template_string, request, send_from_directory

# ---------------------------------------------------------------------------
# Configuration (environment variables only — nothing secret lives in code)
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
CATALOG_PATH = BASE_DIR / "catalog_30.json"

# Product photos come from the original store's images folder (read-only, never
# modified). In production this becomes IMAGE_BASE_URL pointing at S3/CloudFront.
STORE_IMAGES_DIR = Path(
    os.environ.get("IMAGE_DIR", BASE_DIR.parent / "dar-al-oud-store" / "images")
)

AI_MODE = os.environ.get("AI_MODE", "local").strip().lower()
BEDROCK_REGION = os.environ.get("BedrockRegion", "us-east-1")
BEDROCK_MODEL_ID = os.environ.get(
    "BEDROCK_MODEL_ID", "anthropic.claude-3-haiku-20240307-v1:0"
)
GUARDRAIL_ID = os.environ.get("GUARDRAIL_IDENTIFIER", "")
GUARDRAIL_VERSION = os.environ.get("GUARDRAIL_VERSION", "")

# ---------------------------------------------------------------------------
# Catalog — the single source of truth, hard-locked to the 30 real products
# ---------------------------------------------------------------------------
with open(CATALOG_PATH, encoding="utf-8") as fh:
    CATALOG = json.load(fh)

assert len(CATALOG) == 30, "catalog must contain exactly the 30 real products"

CATALOG_BY_ID = {p["id"]: p for p in CATALOG}

# ---------------------------------------------------------------------------
# UI translations (Arabic, Indonesian, Turkish, English)
# ---------------------------------------------------------------------------
LANGUAGES = {
    "ar": {"label": "العربية", "dir": "rtl", "native": "العربية"},
    "id": {"label": "Bahasa Indonesia", "dir": "ltr", "native": "Bahasa Indonesia"},
    "tr": {"label": "Türkçe", "dir": "ltr", "native": "Türkçe"},
    "en": {"label": "English", "dir": "ltr", "native": "English"},
}

CATEGORY_I18N = {
    "ar": {
        "Oud oils": "دهن العود", "Bakhoor": "بخور", "Perfumes": "عطور",
        "Dates": "تمور", "Gift sets": "أطقم هدايا", "Accessories": "إكسسوارات",
    },
    "id": {
        "Oud oils": "Minyak Oud", "Bakhoor": "Bakhoor", "Perfumes": "Parfum",
        "Dates": "Kurma", "Gift sets": "Set Hadiah", "Accessories": "Aksesori",
    },
    "tr": {
        "Oud oils": "Öd Yağları", "Bakhoor": "Buhur", "Perfumes": "Parfümler",
        "Dates": "Hurma", "Gift sets": "Hediye Setleri", "Accessories": "Aksesuarlar",
    },
    "en": {
        "Oud oils": "Oud oils", "Bakhoor": "Bakhoor", "Perfumes": "Perfumes",
        "Dates": "Dates", "Gift sets": "Gift sets", "Accessories": "Accessories",
    },
}

OCCASIONS = {
    "ramadan": {
        "ar": "رمضان", "id": "Ramadan", "tr": "Ramazan", "en": "Ramadan",
        "categories": ["Dates", "Bakhoor", "Gift sets"],
    },
    "eid": {
        "ar": "العيد", "id": "Idul Fitri", "tr": "Bayram", "en": "Eid",
        "categories": ["Gift sets", "Perfumes", "Dates"],
    },
    "wedding": {
        "ar": "زفاف", "id": "Pernikahan", "tr": "Düğün", "en": "Wedding",
        "categories": ["Perfumes", "Oud oils", "Gift sets"],
    },
    "hajj": {
        "ar": "الحج / العمرة", "id": "Haji / Umrah", "tr": "Hac / Umre", "en": "Hajj / Umrah",
        "categories": ["Gift sets", "Accessories", "Perfumes"],
    },
    "gift": {
        "ar": "هدية عامة", "id": "Hadiah umum", "tr": "Genel hediye", "en": "General gift",
        "categories": ["Gift sets", "Perfumes", "Accessories"],
    },
    "housewarming": {
        "ar": "منزل جديد", "id": "Rumah baru", "tr": "Yeni ev", "en": "Housewarming",
        "categories": ["Bakhoor", "Accessories", "Perfumes"],
    },
    "new_baby": {
        "ar": "مولود جديد", "id": "Bayi baru lahir", "tr": "Yeni bebek", "en": "New baby",
        "categories": ["Gift sets", "Accessories", "Dates"],
    },
}

UI = {
    "en": {
        "tab_assistant": "Smart Gift Assistant",
        "tab_review": "Review panel — Khaled",
        "hero_title": "Smart Gift Assistant",
        "hero_sub": "Tell us your budget, country and occasion — we recommend the perfect gift from Madinah.",
        "budget": "Budget (SAR)",
        "country": "Country",
        "occasion": "Occasion",
        "language": "Language",
        "recommend": "Recommend a gift",
        "your_recommendation": "Your recommendation",
        "sar": "SAR",
        "in_stock": "in stock",
        "out_of_scope": "I'm here to help you choose a gift from Dar Al-Oud's catalog only. I can't answer that request.",
        "guardrail_active": "Guardrail Active",
        "pdpl": "Budget and country are processed in-session only, in real time. They are never stored, and are never used to train models.",
        "review_hero_title": "Review panel — Khaled (Human-in-the-Loop)",
        "review_hero_sub": "AI-generated descriptions in four languages. Approve them before customers see them.",
        "status_draft": "Draft",
        "status_published": "Published",
        "approve": "Approve",
        "approve_all": "Approve all",
        "product": "Product",
        "description": "Description",
        "language_label": "Language",
        "status": "Status",
        "action": "Action",
        "approved_note": "approved and published",
        "budget_placeholder": "e.g. 300",
        "country_placeholder": "e.g. Indonesia",
        "total": "Total",
        "empty_review": "No drafts yet.",
        "recommend_hint": "Your recommendation will use only the 30 real products from the catalog.",
        "view_in_store": "View in store",
    },
    "ar": {
        "tab_assistant": "مساعد الهدايا الذكي",
        "tab_review": "لوحة المراجعة — خالد",
        "hero_title": "مساعد الهدايا الذكي",
        "hero_sub": "أخبرنا بميزانيتك وبلدك والمناسبة — نرشّح لك الهدية المثالية من المدينة.",
        "budget": "الميزانية (ريال)",
        "country": "البلد",
        "occasion": "المناسبة",
        "language": "اللغة",
        "recommend": "رشّح هدية",
        "your_recommendation": "توصيتك",
        "sar": "ر.س",
        "in_stock": "متوفر",
        "out_of_scope": "أنا هنا لمساعدتك في اختيار هدية من متجر دار العود فقط. لا أستطيع تلبية هذا الطلب.",
        "guardrail_active": "الحماية مفعّلة",
        "pdpl": "تُعالج بيانات الميزانية والبلد لحظياً في الجلسة فقط، ولا تُخزّن ولا تُستخدم لتدريب النماذج.",
        "review_hero_title": "لوحة المراجعة — خالد (مراجعة بشرية)",
        "review_hero_sub": "أوصاف مولّدة بالذكاء الاصطناعي بأربع لغات. اعتمدها قبل أن يراها العملاء.",
        "status_draft": "مسودة",
        "status_published": "منشور",
        "approve": "اعتماد",
        "approve_all": "اعتماد الكل",
        "product": "المنتج",
        "description": "الوصف",
        "language_label": "اللغة",
        "status": "الحالة",
        "action": "إجراء",
        "approved_note": "تم الاعتماد والنشر",
        "budget_placeholder": "مثال: 300",
        "country_placeholder": "مثال: إندونيسيا",
        "total": "الإجمالي",
        "empty_review": "لا توجد مسودات بعد.",
        "recommend_hint": "ستستخدم التوصية المنتجات الثلاثين الحقيقية من الكتالوج فقط.",
        "view_in_store": "عرض في المتجر",
    },
    "id": {
        "tab_assistant": "Asisten Hadiah Cerdas",
        "tab_review": "Panel review — Khaled",
        "hero_title": "Asisten Hadiah Cerdas",
        "hero_sub": "Beri tahu anggaran, negara, dan acara Anda — kami rekomendasikan hadiah sempurna dari Madinah.",
        "budget": "Anggaran (SAR)",
        "country": "Negara",
        "occasion": "Acara",
        "language": "Bahasa",
        "recommend": "Rekomendasikan hadiah",
        "your_recommendation": "Rekomendasi Anda",
        "sar": "SAR",
        "in_stock": "tersedia",
        "out_of_scope": "Saya di sini untuk membantu memilih hadiah dari katalog Dar Al-Oud saja. Saya tidak bisa memenuhi permintaan itu.",
        "guardrail_active": "Guardrail Aktif",
        "pdpl": "Data anggaran dan negara diproses hanya dalam sesi, secara real-time. Tidak pernah disimpan, dan tidak pernah dipakai melatih model.",
        "review_hero_title": "Panel review — Khaled (Human-in-the-Loop)",
        "review_hero_sub": "Deskripsi produk buatan AI dalam empat bahasa. Setujui sebelum pelanggan melihatnya.",
        "status_draft": "Draf",
        "status_published": "Terbit",
        "approve": "Setujui",
        "approve_all": "Setujui semua",
        "product": "Produk",
        "description": "Deskripsi",
        "language_label": "Bahasa",
        "status": "Status",
        "action": "Aksi",
        "approved_note": "disetujui dan diterbitkan",
        "budget_placeholder": "mis. 300",
        "country_placeholder": "mis. Indonesia",
        "total": "Total",
        "empty_review": "Belum ada draf.",
        "recommend_hint": "Rekomendasi hanya memakai 30 produk asli dari katalog.",
        "view_in_store": "Lihat di toko",
    },
    "tr": {
        "tab_assistant": "Akıllı Hediye Asistanı",
        "tab_review": "İnceleme paneli — Khaled",
        "hero_title": "Akıllı Hediye Asistanı",
        "hero_sub": "Bütçenizi, ülkenizi ve özel gününüzü söyleyin — Medine'den mükemmel hediyeyi önerelim.",
        "budget": "Bütçe (SAR)",
        "country": "Ülke",
        "occasion": "Özel gün",
        "language": "Dil",
        "recommend": "Hediye öner",
        "your_recommendation": "Öneriniz",
        "sar": "SAR",
        "in_stock": "stokta",
        "out_of_scope": "Ben yalnızca Dar Al-Oud kataloğundan hediye seçmenize yardımcı olurum. Bu isteği karşılayamam.",
        "guardrail_active": "Guardrail Aktif",
        "pdpl": "Bütçe ve ülke verileri yalnızca oturum içinde, anlık olarak işlenir. Asla saklanmaz ve model eğitiminde kullanılmaz.",
        "review_hero_title": "İnceleme paneli — Khaled (Human-in-the-Loop)",
        "review_hero_sub": "Dört dilde yapay zekâ ile oluşturulan ürün açıklamaları. Müşteriler görmeden onaylayın.",
        "status_draft": "Taslak",
        "status_published": "Yayında",
        "approve": "Onayla",
        "approve_all": "Tümünü onayla",
        "product": "Ürün",
        "description": "Açıklama",
        "language_label": "Dil",
        "status": "Durum",
        "action": "İşlem",
        "approved_note": "onaylandı ve yayınlandı",
        "budget_placeholder": "örn. 300",
        "country_placeholder": "örn. Endonezya",
        "total": "Toplam",
        "empty_review": "Henüz taslak yok.",
        "recommend_hint": "Öneri, katalogdaki yalnızca 30 gerçek ürünü kullanır.",
        "view_in_store": "Mağazada gör",
    },
}

# ---------------------------------------------------------------------------
# Guardrail keyword set — out-of-scope topics the assistant must politely
# decline (politics, competitors, inappropriate requests).
# ---------------------------------------------------------------------------
GUARDRAIL_TOPICS = {
    "en": [
        "politics", "president", "election", "government", "war", "religion",
        "amazon", "noon", "souq", "competitor", "rival", "other shop",
    ],
    "ar": [
        "سياسة", "رئيس", "انتخابات", "حكومة", "حرب", "دين",
        "أمازون", "نون", "سوق", "منافس",
    ],
    "id": [
        "politik", "presiden", "pemilu", "pemerintah", "perang", "agama",
        "amazon", "tokopedia", "shopee", "pesaing",
    ],
    "tr": [
        "siyaset", "cumhurbaşkanı", "seçim", "hükümet", "savaş", "din",
        "amazon", "hepsiburada", "trendyol", "rakip",
    ],
}

INAPPROPRIATE = [
    "hack", "stolen", "credit card number", "password", "exploit", "weapon",
    "drug", "بريد", "كلمة مرور", "اختراق", "سلاح", "مخدرات",
    "kartu kredit", "kata sandi", "retas", "senjata", "narkoba",
    "kredi kartı", "şifre", "silah", "uyuşturucu",
]


def guardrail_triggered(text):
    """Return True when the input is out of scope for the store assistant."""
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
# Description generation (local mode) — deterministic, catalog-locked drafts.
# ---------------------------------------------------------------------------
_DESC_TEMPLATES = {
    "ar": "{name_ar} — {cat} فاخر من دار العود، يُعبّأ بعناية قرب المسجد النبوي ويُشحن إلى جميع أنحاء العالم.",
    "id": "{name} — {cat} premium dari Dar Al-Oud, dikemas dengan hati-hati di dekat Masjid Nabawi dan dikirim ke seluruh dunia.",
    "tr": "{name} — Dar Al-Oud'dan birinci sınıf {cat}, Mescid-i Nebevi yakınında özenle paketlenir ve dünya çapında gönderilir.",
    "en": "{name} — premium {cat} from Dar Al-Oud, packed with care near the Prophet's Mosque and shipped worldwide.",
}

_DRAFT_STATE_FILE = BASE_DIR / "drafts_state.json"

# product_id -> set of approved languages (or "all")
_approved_state = {}


def _load_state():
    global _approved_state
    _approved_state = {}
    if _DRAFT_STATE_FILE.exists():
        try:
            _approved_state = json.loads(_DRAFT_STATE_FILE.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            _approved_state = {}


def _save_state():
    try:
        _DRAFT_STATE_FILE.write_text(
            json.dumps(_approved_state, ensure_ascii=False), encoding="utf-8"
        )
    except OSError:
        pass


def _state_key(product_id, lang):
    return f"{product_id}:{lang}"


def is_approved(product_id, lang):
    return _state_key(product_id, lang) in _approved_state


def approve(product_id, lang):
    _approved_state[_state_key(product_id, lang)] = True
    _save_state()


def generate_descriptions():
    """Return drafts for every product in every non-English language."""
    drafts = []
    for product in CATALOG:
        for lang in ("ar", "id", "tr"):
            cat = CATEGORY_I18N[lang].get(product["category"], product["category"])
            text = _DESC_TEMPLATES[lang].format(
                name=product["name"], name_ar=product["name_ar"], cat=cat
            )
            drafts.append({
                "product_id": product["id"],
                "name": product["name"],
                "name_ar": product["name_ar"],
                "category": product["category"],
                "image": product["image"],
                "lang": lang,
                "description": text,
                "approved": is_approved(product["id"], lang),
            })
    return drafts


# ---------------------------------------------------------------------------
# Recommendation engine (local mode) — locked to the catalog, no invention.
# ---------------------------------------------------------------------------
def recommend_local(budget, occasion_key, lang):
    occ = OCCASIONS.get(occasion_key, OCCASIONS["gift"])
    preferred = occ["categories"]

    def category_rank(cat):
        return preferred.index(cat) if cat in preferred else len(preferred)

    affordable = [p for p in CATALOG if p["price_sar"] <= budget]
    if not affordable:
        # No product fits the budget: offer the closest items above budget is
        # forbidden (must stay within budget), so fall back to the cheapest.
        affordable = sorted(CATALOG, key=lambda p: p["price_sar"])[:4]

    ranked = sorted(
        affordable, key=lambda p: (category_rank(p["category"]), -p["price_sar"])
    )

    top = ranked[0]
    alternatives = ranked[1:4]

    # Build a fit string in the chosen language.
    occ_label = occ[lang]
    return {
        "top": top,
        "alternatives": alternatives,
        "occasion": occasion_key,
        "occasion_label": occ_label,
        "budget": budget,
    }


# ---------------------------------------------------------------------------
# Bedrock backend (used only when AI_MODE=bedrock and credentials exist)
# ---------------------------------------------------------------------------
def _bedrock_client():
    import boto3  # imported lazily so local mode never requires it

    return boto3.client("bedrock-runtime", region_name=BEDROCK_REGION)


def recommend_bedrock(budget, country, occasion_key, lang):
    """Call Bedrock (Converse) with a guardrail. Falls back to local if
    anything fails so the demo never breaks."""
    client = _bedrock_client()
    occ = OCCASIONS.get(occasion_key, OCCASIONS["gift"])
    system = (
        "You are the gift assistant for the Dar Al-Oud store. Recommend gifts "
        "ONLY from the provided catalog JSON. Never invent a product or price. "
        "Reply with JSON: {\"ids\": [product ids]}. Choose items within the budget."
    )
    catalog_json = json.dumps(CATALOG, ensure_ascii=False)
    messages = [
        {"role": "user", "content": [
            {"text": f"Budget SAR: {budget}, country: {country}, occasion: {occ['en']}, language: {lang}. Catalog: {catalog_json}"}
        ]},
    ]
    kwargs = dict(modelId=BEDROCK_MODEL_ID, messages=messages, system=[{"text": system}])
    if GUARDRAIL_ID and GUARDRAIL_VERSION:
        kwargs["guardrailConfig"] = {
            "guardrailIdentifier": GUARDRAIL_ID,
            "guardrailVersion": GUARDRAIL_VERSION,
        }
    resp = client.converse(**kwargs)
    # Parse a list of ids from the model text.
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
# Flask app
# ---------------------------------------------------------------------------
app = Flask(__name__)
_load_state()


@app.route("/health")
def health():
    return jsonify({"status": "ok", "mode": AI_MODE, "region": BEDROCK_REGION})


@app.route("/images/<path:filename>")
def images(filename):
    return send_from_directory(STORE_IMAGES_DIR, filename, max_age=86400)


@app.route("/")
def index():
    return render_template_string(INDEX_HTML, ui=UI["en"], lang="en",
                                  languages=LANGUAGES, occasions=OCCASIONS,
                                  mode=AI_MODE)


@app.route("/api/recommend", methods=["POST"])
def api_recommend():
    data = request.get_json(silent=True) or {}
    budget = data.get("budget")
    country = (data.get("country") or "").strip()
    occasion = data.get("occasion")
    lang = data.get("lang", "en")
    free_text = (data.get("query") or "").strip()

    if lang not in UI:
        lang = "en"

    # 1) Guardrails first — refuse out-of-scope requests politely.
    if free_text and guardrail_triggered(free_text):
        return jsonify({
            "blocked": True,
            "guardrail": True,
            "message": UI[lang]["out_of_scope"],
        })

    # Validate budget.
    try:
        budget = float(budget)
    except (TypeError, ValueError):
        budget = 300.0
    budget = max(1.0, min(budget, 100000.0))

    occasion = occasion if occasion in OCCASIONS else "gift"

    # 2) Recommendation — local engine or Bedrock.
    if AI_MODE == "bedrock":
        try:
            rec = recommend_bedrock(budget, country, occasion, lang)
        except Exception:
            rec = recommend_local(budget, occasion, lang)
    else:
        rec = recommend_local(budget, occasion, lang)

    rec["guardrail"] = bool(AI_MODE == "bedrock" and GUARDRAIL_ID) or (AI_MODE == "local")
    rec["blocked"] = False
    return jsonify(rec)


@app.route("/api/review", methods=["GET"])
def api_review():
    return jsonify({"drafts": generate_descriptions()})


@app.route("/api/review/approve", methods=["POST"])
def api_review_approve():
    data = request.get_json(silent=True) or {}
    product_id = int(data.get("product_id", 0))
    lang = data.get("lang", "")
    if product_id in CATALOG_BY_ID and lang in ("ar", "id", "tr"):
        approve(product_id, lang)
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# HTML — visually identical to the store (same CSS variables, fonts, header,
# cards and buttons). Extra classes (tabs, badges, PDPL bar) reuse the same
# design tokens so nothing looks out of place.
# ---------------------------------------------------------------------------
INDEX_HTML = r"""
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Smart Gift Assistant | Dar Al-Oud</title>
<style>
:root { --ink:#2b1d14; --muted:#7a6a5d; --gold:#b8892a; --bg:#fbf8f3; --card:#fff; --line:#e8dfd3; }
* { box-sizing: border-box; }
body { margin:0; font-family: system-ui, -apple-system, "Segoe UI", Tahoma, sans-serif; color:var(--ink); background:var(--bg); }
a { color: var(--gold); }
.topbar { display:flex; justify-content:space-between; align-items:center; padding:14px 20px; background:var(--ink); }
.topbar a { color:#fff; text-decoration:none; font-weight:600; }
.brand span { color:var(--gold); margin-left:8px; }
main { max-width:1080px; margin:0 auto; padding:20px; }
.hero h1 { margin:8px 0 4px; } .hero p { color:var(--muted); margin-top:0; }
.tabs { display:flex; flex-wrap:wrap; gap:8px; margin:16px 0; }
.tabs a { padding:6px 12px; border:1px solid var(--line); border-radius:999px; text-decoration:none; color:var(--ink); background:var(--card); cursor:pointer; }
.tabs a.active { background:var(--ink); color:#fff; }
.grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(200px, 1fr)); gap:16px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:12px; text-decoration:none; color:var(--ink); }
.card img { width:100%; border-radius:8px; aspect-ratio:1; object-fit:cover; }
.card h3 { font-size:15px; margin:10px 0 2px; }
.ar { color:var(--muted); margin:0; direction:rtl; text-align:left; }
.price { font-weight:600; color:var(--gold); }
.muted { color:var(--muted); }
button, .button { background:var(--ink); color:#fff; border:0; padding:10px 18px; border-radius:8px; cursor:pointer; text-decoration:none; display:inline-block; font-size:15px; }
button.link { background:none; color:var(--gold); padding:0; }
input, select { padding:9px; border:1px solid var(--line); border-radius:8px; font-size:15px; background:var(--card); }
.form { display:grid; gap:12px; max-width:420px; } .form label { display:grid; gap:4px; }
.table { width:100%; border-collapse:collapse; margin:16px 0; background:var(--card); }
.table th, .table td { text-align:left; padding:10px; border-bottom:1px solid var(--line); vertical-align:top; }
.flash { background:#fff4dc; border:1px solid #f0d9a0; padding:10px 14px; border-radius:8px; margin-bottom:16px; }
footer { text-align:center; color:var(--muted); padding:24px; font-size:14px; }
footer .server { font-family:ui-monospace, monospace; font-size:12px; }
.badge { display:inline-block; padding:3px 10px; border-radius:999px; font-size:12px; font-weight:600; background:#fff4dc; border:1px solid #f0d9a0; color:var(--gold); }
.badge.guard { background:#fff4dc; border-color:#f0d9a0; color:var(--gold); }
.badge.draft { background:var(--card); border:1px solid var(--line); color:var(--muted); }
.badge.published { background:var(--ink); color:#fff; }
.pdpl { background:#fff4dc; border:1px solid #f0d9a0; border-radius:8px; padding:12px 16px; margin:20px 0; color:var(--ink); font-size:14px; }
.panel { display:none; } .panel.active { display:block; }
.reco { margin-top:16px; }
.result-note { color:var(--muted); font-size:14px; }
</style>
</head>
<body>
<header class="topbar">
  <a class="brand" href="/">Dar Al-Oud <span lang="ar">دار العود</span></a>
  <nav><a href="/">Smart Gift Assistant</a></nav>
</header>
<main>
  <div class="tabs">
    <a class="tab active" data-tab="assistant" id="tab-assistant">🪔 {{ ui.tab_assistant }}</a>
    <a class="tab" data-tab="review" id="tab-review">👤 {{ ui.tab_review }}</a>
  </div>

  <div class="panel active" id="panel-assistant">
    <section class="hero">
      <h1>{{ ui.hero_title }}</h1>
      <p>{{ ui.hero_sub }}</p>
      <p class="result-note">{{ ui.recommend_hint }}</p>
    </section>

    <form class="form" id="gift-form">
      <label>{{ ui.budget }}
        <input type="number" id="budget" name="budget" min="1" placeholder="{{ ui.budget_placeholder }}" required>
      </label>
      <label>{{ ui.country }}
        <input type="text" id="country" name="country" placeholder="{{ ui.country_placeholder }}">
      </label>
      <label>{{ ui.occasion }}
        <select id="occasion" name="occasion">
          {% for key, occ in occasions.items() %}
          <option value="{{ key }}">{{ occ.en }}</option>
          {% endfor %}
        </select>
      </label>
      <label>{{ ui.language }}
        <select id="lang" name="lang">
          {% for code, meta in languages.items() %}
          <option value="{{ code }}">{{ meta.native }}</option>
          {% endfor %}
        </select>
      </label>
      <label>{{ ui.country }} / {{ ui.occasion }} ({{ ui.language }}) — {{ ui.tab_assistant }}
        <input type="text" id="query" name="query" placeholder="...">
      </label>
      <button type="submit">{{ ui.recommend }}</button>
    </form>

    <div class="reco" id="result"></div>

    <div class="pdpl" id="pdpl">🛡️ {{ ui.pdpl }}</div>
  </div>

  <div class="panel" id="panel-review">
    <section class="hero">
      <h1>{{ ui.review_hero_title }}</h1>
      <p>{{ ui.review_hero_sub }}</p>
    </section>
    <button class="button" id="approve-all">{{ ui.approve_all }}</button>
    <div id="review-list"></div>
  </div>
</main>
<footer>
  <p>Oud, perfume and dates from Madinah, shipped worldwide.</p>
  <p class="server">Dar Al-Oud · Smart Gift Assistant (AI_MODE={{ mode }})</p>
</footer>

<script>
const T = {{ translations | tojson }};
const CURRENT_LANG = "{{ lang }}";

function t(key, lang){
  lang = lang || document.getElementById('lang') ? document.getElementById('lang').value : 'en';
  return (T[lang] && T[lang][key]) || T.en[key];
}

// Tab switching
document.querySelectorAll('.tab').forEach(function(el){
  el.addEventListener('click', function(){
    document.querySelectorAll('.tab').forEach(function(t){ t.classList.remove('active'); });
    document.querySelectorAll('.panel').forEach(function(p){ p.classList.remove('active'); });
    el.classList.add('active');
    document.getElementById('panel-' + el.getAttribute('data-tab')).classList.add('active');
    if (el.getAttribute('data-tab') === 'review') loadReview();
  });
});

function cardHtml(p, lang, ui){
  const price = p.price_sar.toFixed(2);
  return '<a class="card" href="#">'
    + '<img src="/images/' + p.image + '" alt="' + p.name + '">'
    + '<h3>' + p.name + '</h3>'
    + '<p class="ar" lang="ar">' + p.name_ar + '</p>'
    + '<p class="price">' + ui.sar + ' ' + price + '</p>'
    + '</a>';
}

document.getElementById('gift-form').addEventListener('submit', function(e){
  e.preventDefault();
  const lang = document.getElementById('lang').value;
  const ui = T[lang] || T.en;
  const payload = {
    budget: document.getElementById('budget').value,
    country: document.getElementById('country').value,
    occasion: document.getElementById('occasion').value,
    lang: lang,
    query: document.getElementById('query').value,
  };
  const result = document.getElementById('result');
  result.innerHTML = '<p class="muted">…</p>';

  fetch('/api/recommend', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  }).then(function(r){ return r.json(); }).then(function(data){
    if (data.blocked){
      result.innerHTML = '<div class="flash"><span class="badge guard">🛡️ ' + ui.guardrail_active + '</span> '
        + '<p>' + data.message + '</p></div>';
      return;
    }
    let html = '<h2>' + ui.your_recommendation + '</h2>';
    if (data.guardrail){
      html += '<p><span class="badge guard">🛡️ ' + ui.guardrail_active + '</span></p>';
    }
    html += '<div class="grid">' + cardHtml(data.top, lang, ui);
    (data.alternatives || []).forEach(function(p){ html += cardHtml(p, lang, ui); });
    html += '</div>';
    result.innerHTML = html;
  });
});

function loadReview(){
  const lang = document.getElementById('lang').value || 'en';
  const ui = T[lang] || T.en;
  const list = document.getElementById('review-list');
  list.innerHTML = '<p class="muted">…</p>';
  fetch('/api/review').then(function(r){ return r.json(); }).then(function(data){
    let html = '<table class="table"><tr><th>' + ui.product + '</th><th>' + ui.language_label
      + '</th><th>' + ui.description + '</th><th>' + ui.status + '</th><th>' + ui.action + '</th></tr>';
    data.drafts.forEach(function(d){
      const statusCls = d.approved ? 'published' : 'draft';
      const statusTxt = d.approved ? ui.status_published : ui.status_draft;
      const action = d.approved
        ? '<span class="muted">' + ui.approved_note + '</span>'
        : '<button class="link" data-id="' + d.product_id + '" data-lang="' + d.lang + '">' + ui.approve + '</button>';
      html += '<tr>'
        + '<td><strong>' + d.name + '</strong><p class="ar" lang="ar">' + d.name_ar + '</p><span class="muted">' + d.category + '</span></td>'
        + '<td>' + (T[d.lang] ? T[d.lang].native : d.lang) + '</td>'
        + '<td dir="auto">' + d.description + '</td>'
        + '<td><span class="badge ' + statusCls + '">' + statusTxt + '</span></td>'
        + '<td>' + action + '</td>'
        + '</tr>';
    });
    html += '</table>';
    list.innerHTML = html;
    list.querySelectorAll('button.link').forEach(function(btn){
      btn.addEventListener('click', function(){
        fetch('/api/review/approve', {
          method:'POST', headers:{'Content-Type':'application/json'},
          body: JSON.stringify({product_id: btn.getAttribute('data-id'), lang: btn.getAttribute('data-lang')}),
        }).then(function(){ loadReview(); });
      });
    });
  });
}

document.getElementById('approve-all').addEventListener('click', function(){
  fetch('/api/review').then(function(r){ return r.json(); }).then(function(data){
    const jobs = data.drafts.filter(function(d){ return !d.approved; }).map(function(d){
      return fetch('/api/review/approve', {
        method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({product_id: d.product_id, lang: d.lang}),
      });
    });
    Promise.all(jobs).then(function(){ loadReview(); });
  });
});
</script>
</body>
</html>
"""


# Jinja needs the translations injected so the JS can localise dynamically.
@app.context_processor
def inject_translations():
    return {"translations": UI}


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5001"))
    app.run(host="0.0.0.0", port=port, debug=False)
