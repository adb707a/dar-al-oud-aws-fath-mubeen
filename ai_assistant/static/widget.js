/* ==========================================================================
 * Dar Al-Oud — floating gift advisor widget (v3)
 * Fully isolated inside a Shadow DOM; hardcoded solid colors; Arabic (RTL) is
 * the default language. Injected via Nginx sub_filter or served locally.
 *
 *  - Floating button: "اختر هديتك" with an elegant gift icon
 *  - Popup: "مستشار الهدايا", people-only "لمن الهدية؟", budget, country,
 *    optional preferences, and a reason line in elegant Modern Standard Arabic
 *  - Guardrails stay active in the background (badge only when triggered)
 * ========================================================================== */
(function () {
  "use strict";

  if (window.__daiWidgetLoaded) return;
  window.__daiWidgetLoaded = true;

  var BASE = "/ai/";
  var scripts = document.getElementsByTagName("script");
  for (var i = 0; i < scripts.length; i++) {
    var m = /^(.*\/)widget\.js(\?.*)?$/.exec(scripts[i].getAttribute("src") || "");
    if (m) { BASE = m[1]; break; }
  }
  var RECOMMEND_URL = BASE + "api/recommend";
  var CART_ADD_URL = "/cart/add/";   // the ORIGINAL store route (same origin)

  /* --- translations (Arabic is the default, elegant MSA) ------------------- */
  var I18N = {
    ar: {
      dir: "rtl", fab: "اختر هديتك", title: "مستشار الهدايا",
      budget: "الميزانية (ريال سعودي)", occasion: "لمن الهدية؟", country: "بلد الإهداء",
      submit: "اقترح هدية",
      resultTitle: "ترشيحنا لك", add: "أضف إلى السلة", added: "أُضيف إلى السلة بنجاح ✓",
      blocked: "أعتذر، لا أستطيع الإجابة عن هذا الطلب؛ فأنا هنا لمساعدتك في اختيار هدية من متجر دار العود فقط.",
      guardrail: "تم تفعيل الحماية",
      budgetPh: "مثال: 300", countryPh: "مثال: إندونيسيا", sar: "ر.س",
      wrapLabel: "تغليف فاخر مع بطاقة إهداء مجانية (على حساب المتجر)",
      addBundle: "أضف الباقة كاملة إلى السلة", bundleTotal: "المجموع الكلي",
      addedBundle: "أُضيفت الباقة كاملة إلى السلة ✓",
      occasions: { parents: "الوالدان", relatives: "الأقارب", friends: "الأصدقاء", formal: "إهداء رسمي", self: "لنفسي" }
    },
    en: {
      dir: "ltr", fab: "Choose your gift", title: "Gift Advisor",
      budget: "Budget (SAR)", occasion: "Who is it for?", country: "Recipient's country",
      submit: "Suggest a gift",
      resultTitle: "Our pick for you", add: "Add to cart", added: "Added to cart ✓",
      blocked: "I'm sorry, I can only help you choose a gift from Dar Al-Oud's catalog.",
      guardrail: "Guardrail Active",
      budgetPh: "e.g. 300", countryPh: "e.g. Indonesia", sar: "SAR",
      wrapLabel: "Luxury gift wrap with a free greeting card (at the store's expense)",
      addBundle: "Add the whole bundle to cart", bundleTotal: "Bundle total",
      addedBundle: "Whole bundle added to cart ✓",
      occasions: { parents: "Parents", relatives: "Relatives", friends: "Friends", formal: "Formal gift", self: "For myself" }
    },
    id: {
      dir: "ltr", fab: "Pilih hadiah Anda", title: "Penasihat Hadiah",
      budget: "Anggaran (SAR)", occasion: "Untuk siapa?", country: "Negara penerima",
      submit: "Sarankan hadiah",
      resultTitle: "Pilihan kami untuk Anda", add: "Tambah ke keranjang", added: "Ditambahkan ke keranjang ✓",
      blocked: "Maaf, saya hanya dapat membantu memilih hadiah dari katalog Dar Al-Oud.",
      guardrail: "Guardrail Aktif",
      budgetPh: "mis. 300", countryPh: "mis. Indonesia", sar: "SAR",
      wrapLabel: "Bungkus mewah dengan kartu ucapan gratis (ditanggung toko)",
      addBundle: "Tambah seluruh paket ke keranjang", bundleTotal: "Total paket",
      addedBundle: "Seluruh paket ditambahkan ke keranjang ✓",
      occasions: { parents: "Orang tua", relatives: "Kerabat", friends: "Teman", formal: "Hadiah resmi", self: "Untuk diri sendiri" }
    },
    tr: {
      dir: "ltr", fab: "Hediyenizi seçin", title: "Hediye Danışmanı",
      budget: "Bütçe (SAR)", occasion: "Kimin için?", country: "Alıcının ülkesi",
      submit: "Hediye öner",
      resultTitle: "Sizin için seçimimiz", add: "Sepete ekle", added: "Sepete eklendi ✓",
      blocked: "Üzgünüm, yalnızca Dar Al-Oud kataloğundan hediye seçmenize yardımcı olabilirim.",
      guardrail: "Guardrail Aktif",
      budgetPh: "örn. 300", countryPh: "örn. Endonezya", sar: "SAR",
      wrapLabel: "Ücretsiz tebrik kartıyla lüks hediye paketi (mağaza karşılar)",
      addBundle: "Tüm seti sepete ekle", bundleTotal: "Set toplamı",
      addedBundle: "Tüm set sepete eklendi ✓",
      occasions: { parents: "Anne baba", relatives: "Akrabalar", friends: "Arkadaşlar", formal: "Resmi hediye", self: "Kendim için" }
    }
  };

  var LANG = "ar";
  var t = function () { return I18N[LANG] || I18N.ar; };

  /* --- isolated stylesheet (Shadow DOM scope, hardcoded solid colors) ------- */
  var CSS = [
    ":host { all: initial; }",
    "* { box-sizing: border-box; }",
    "button { font-family: inherit; }",
    ".fab {",
    "  position: fixed; bottom: calc(16px + env(safe-area-inset-bottom)); left: 20px; z-index: 2147483647;",
    "  display: inline-flex; align-items: center; gap: 10px;",
    "  background: #2b1d14; border: 2px solid #b8892a; border-radius: 999px;",
    "  padding: 12px 20px; cursor: pointer;",
    "  font-family: system-ui, -apple-system, 'Segoe UI', Tahoma, sans-serif;",
    "  font-size: 15px; font-weight: 700; color: #ffffff; opacity: 1;",
    "  box-shadow: 0 8px 24px rgba(0,0,0,0.3); pointer-events: auto; transform: translateZ(0);",
    "  transition: border-color .15s ease, box-shadow .15s ease, background .15s ease;",
    "}",
    ".fab:hover { border-color: #e2b95c; background: #3a2a1c; box-shadow: 0 8px 30px rgba(0,0,0,0.42); }",
    ".fab-icon { width: 22px; height: 22px; color: #b8892a; flex: 0 0 auto; }",
    ".fab-icon svg { display: block; width: 100%; height: 100%; }",
    ".popup {",
    "  position: fixed; bottom: calc(80px + env(safe-area-inset-bottom)); left: 20px; z-index: 2147483647;",
    "  width: 370px; max-width: calc(100vw - 24px); max-height: 80vh;",
    "  display: flex; flex-direction: column;",
    "  background: #fbf8f3; border: 1px solid #d8cbb8; border-radius: 14px;",
    "  box-shadow: 0 16px 40px rgba(0,0,0,0.28); overflow: hidden; transform: translateZ(0); overscroll-behavior: contain;",
    "  font-family: system-ui, -apple-system, 'Segoe UI', Tahoma, sans-serif;",
    "  color: #2b1d14; pointer-events: auto;",
    "}",
    ".head { display: flex; align-items: center; justify-content: space-between; gap: 8px;",
    "  padding: 12px 14px; background: #2b1d14; color: #ffffff; flex: 0 0 auto; }",
    ".head-title { font-size: 15px; font-weight: 700; display: flex; align-items: center; gap: 8px; color: #ffffff; }",
    ".head-icon { width: 18px; height: 18px; color: #b8892a; }",
    ".head-icon svg { display: block; width: 100%; height: 100%; }",
    ".close { background: none; border: 0; color: #ffffff; cursor: pointer; font-size: 24px; line-height: 1; padding: 0 4px; }",
    ".close:hover { color: #b8892a; }",
    ".body { padding: 14px; overflow-y: auto; flex: 1 1 auto; -webkit-overflow-scrolling: touch; scrollbar-width: thin; overscroll-behavior: contain; }",
    ".langs { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }",
    ".langs button { background: #ffffff; color: #2b1d14; border: 1px solid #cbbba5; border-radius: 999px;",
    "  padding: 5px 11px; font-size: 12.5px; cursor: pointer; }",
    ".langs button.active { background: #2b1d14; color: #ffffff; border-color: #2b1d14; }",
    ".form { display: grid; gap: 10px; }",
    ".form label { display: grid; gap: 4px; font-size: 13px; font-weight: 700; color: #2b1d14; }",
    ".form input, .form select { width: 100%; padding: 9px 11px; border: 1px solid #cbbba5; border-radius: 8px;",
    "  font-size: 15px; font-family: inherit; color: #2b1d14; background: #ffffff; }",
    ".form input:focus, .form select:focus { outline: 2px solid #b8892a; outline-offset: 0; }",
    ".form label.wrap-row { display: flex; align-items: flex-start; gap: 8px; cursor: pointer; }",
    ".form label.wrap-row input { width: 16px; height: 16px; margin: 2px 0 0; accent-color: #b8892a; }",
    ".form label.wrap-row span { line-height: 1.5; }",
    ".submit { background: #2b1d14; color: #ffffff; border: 2px solid #b8892a; border-radius: 8px;",
    "  padding: 11px 18px; font-size: 15px; font-family: inherit; font-weight: 700; cursor: pointer; }",
    ".submit:hover { background: #3a2a1c; }",
    ".results { margin-top: 14px; display: grid; gap: 12px; }",
    ".result-title { font-size: 14px; font-weight: 700; margin: 0; color: #2b1d14; }",
    ".reason { font-size: 13px; color: #2b1d14; background: #ffffff; border: 1px solid #d8cbb8;",
    "  border-radius: 8px; padding: 9px 11px; margin: 0; line-height: 1.6; }",
    ".note { font-size: 13px; color: #7a6a5d; margin: 0; line-height: 1.5; }",
    ".card { display: flex; gap: 10px; align-items: center; background: #ffffff;",
    "  border: 1px solid #d8cbb8; border-radius: 12px; padding: 10px; }",
    ".card img { width: 64px; height: 64px; border-radius: 8px; object-fit: cover; flex: 0 0 auto; background: #ffffff; }",
    ".card-info { min-width: 0; flex: 1 1 auto; }",
    ".card-name { font-size: 13.5px; font-weight: 700; margin: 0 0 1px; color: #2b1d14; }",
    ".card-sub { color: #7a6a5d; font-size: 12px; margin: 0; }",
    ".card-price { color: #b8892a; font-weight: 700; font-size: 14px; margin: 2px 0 6px; }",
    ".add { background: #2b1d14; color: #ffffff; border: 0; border-radius: 8px;",
    "  padding: 7px 12px; font-size: 13px; font-family: inherit; cursor: pointer; font-weight: 700; }",
    ".add:hover { background: #3a2a1c; } .add:disabled { opacity: 0.6; cursor: default; }",
    ".bundle-bar { display: flex; align-items: center; justify-content: space-between; gap: 8px;",
    "  background: #ffffff; border: 1px solid #d8cbb8; border-radius: 10px; padding: 10px 12px; }",
    ".bundle-total { font-size: 13.5px; font-weight: 700; color: #b8892a; }",
    ".add-bundle { background: #b8892a; color: #ffffff; border: 0; border-radius: 8px;",
    "  padding: 8px 12px; font-size: 13px; font-family: inherit; cursor: pointer; font-weight: 700; }",
    ".add-bundle:hover { background: #a07625; } .add-bundle:disabled { opacity: 0.6; cursor: default; }",
    ".wrap-box { background: #fff4dc; border: 1px solid #f0d9a0; border-radius: 10px; padding: 10px 12px; margin-top: 4px; }",
    ".wrap-title { font-size: 13px; font-weight: 700; color: #2b1d14; margin: 0 0 6px; }",
    ".wrap-card { font-size: 14px; font-style: italic; color: #2b1d14; margin: 0 0 6px; line-height: 1.6; }",
    ".wrap-note { font-size: 12px; color: #7a6a5d; margin: 0; }",
    ".badge { display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 700;",
    "  background: #fff4dc; border: 1px solid #f0d9a0; color: #b8892a; }",
    ".blocked { background: #fff4dc; border: 1px solid #f0d9a0; border-radius: 8px; padding: 12px 14px; font-size: 13.5px; color: #2b1d14; }",
    ".toast { position: fixed; bottom: 20px; left: 50%; transform: translateX(-50%); z-index: 2147483647;",
    "  background: #2b1d14; color: #ffffff; padding: 10px 18px; border-radius: 999px; font-size: 14px;",
    "  font-family: inherit; box-shadow: 0 8px 24px rgba(0,0,0,0.3); opacity: 0; transition: opacity .2s ease; }",
    ".toast.show { opacity: 1; }",
    ".popup[dir='rtl'] { text-align: right; }",
    ".popup[dir='rtl'] .card { text-align: right; }",
    "@media (max-width: 420px) { .popup { left: 12px; width: calc(100vw - 24px); } .fab { left: 12px; } }"
  ].join("\n");

  var GIFT_SVG =
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">' +
    '<rect x="3" y="7" width="18" height="4"/>' +
    '<path d="M5 11v9h14v-9"/>' +
    '<path d="M12 7v13"/>' +
    '<path d="M12 7c-4 0-5.5-3.2-3.4-3.2C10.8 3.8 12 7 12 7z"/>' +
    '<path d="M12 7c4 0 5.5-3.2 3.4-3.2C13.2 3.8 12 7 12 7z"/>' +
    '</svg>';

  /* --- Shadow DOM host ----------------------------------------------------- */
  var host = document.createElement("div");
  host.setAttribute("id", "dai-widget-host");
  host.style.cssText = "all:initial; position:fixed; z-index:2147483647; pointer-events:none;";
  document.body.appendChild(host);

  var shadow = host.attachShadow({ mode: "open" });

  var styleEl = document.createElement("style");
  styleEl.textContent = CSS;
  shadow.appendChild(styleEl);

  function el(tag, cls, html) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (html !== undefined) e.innerHTML = html;
    return e;
  }

  /* --- floating button ----------------------------------------------------- */
  var fab = el("button", "fab");
  fab.type = "button";
  fab.innerHTML = '<span class="fab-icon">' + GIFT_SVG + "</span>" +
                  '<span class="fab-label">' + t().fab + "</span>";
  shadow.appendChild(fab);

  /* --- popup --------------------------------------------------------------- */
  var popup = el("div", "popup");
  popup.style.display = "none";
  shadow.appendChild(popup);

  var toastEl = el("div", "toast");
  shadow.appendChild(toastEl);

  function toast(msg) {
    toastEl.textContent = msg;
    toastEl.classList.add("show");
    setTimeout(function () { toastEl.classList.remove("show"); }, 2200);
  }

  function buildPopup() {
    var tt = t();
    var occOptions = "";
    for (var k in tt.occasions) {
      occOptions += '<option value="' + k + '">' + tt.occasions[k] + "</option>";
    }
    var langButtons = "";
    var langOrder = ["ar", "en", "id", "tr"];
    var langNames = { ar: "العربية", en: "English", id: "Indonesia", tr: "Türkçe" };
    langOrder.forEach(function (code) {
      langButtons += '<button type="button" data-lang="' + code + '"' +
                     (code === LANG ? ' class="active"' : "") + ">" +
                     langNames[code] + "</button>";
    });

    popup.setAttribute("dir", tt.dir);
    popup.innerHTML =
      '<div class="head">' +
      '  <span class="head-title"><span class="head-icon">' + GIFT_SVG + "</span>" + tt.title + "</span>" +
      '  <button type="button" class="close" aria-label="close">&times;</button>' +
      "</div>" +
      '<div class="body">' +
      '  <div class="langs">' + langButtons + "</div>" +
      '  <form class="form" id="dai-form">' +
      '    <label>' + tt.budget + ' <input type="number" id="dai-budget" min="1" placeholder="' + tt.budgetPh + '" required></label>' +
      '    <label>' + tt.occasion + ' <select id="dai-occasion">' + occOptions + "</select></label>" +
      '    <label>' + tt.country + ' <input type="text" id="dai-country" placeholder="' + tt.countryPh + '"></label>' +
      '    <label class="wrap-row"><input type="checkbox" id="dai-wrap"><span>' + tt.wrapLabel + "</span></label>" +
      '    <button type="submit" class="submit">' + tt.submit + "</button>" +
      "  </form>" +
      '  <div class="results" id="dai-results"></div>' +
      "</div>";

    popup.querySelector(".close").addEventListener("click", closePopup);
    popup.querySelectorAll(".langs button").forEach(function (b) {
      b.addEventListener("click", function () {
        LANG = b.getAttribute("data-lang");
        buildPopup();
      });
    });
    popup.querySelector("#dai-form").addEventListener("submit", onRecommend);
  }

  // Smoothly lock the background page scroll while the advisor is open, without
  // the "frozen"/jumpy feel of `overflow: hidden`. We keep the current scroll
  // position (position:fixed + top:-scrollY) and restore it on close, so the
  // page never jumps or gets stuck. The popup itself stays scrollable via its
  // own .body (overflow-y:auto + overscroll-behavior:contain).
  var _scrollY = 0;
  function openPopup() {
    buildPopup();
    popup.style.display = "flex";
    _scrollY = window.pageYOffset || document.documentElement.scrollTop || 0;
    document.body.style.position = "fixed";
    document.body.style.top = "-" + _scrollY + "px";
    document.body.style.width = "100%";
  }
  function closePopup() {
    popup.style.display = "none";
    document.body.style.position = "";
    document.body.style.top = "";
    document.body.style.width = "";
    window.scrollTo(0, _scrollY);
  }

  fab.addEventListener("click", function () {
    if (popup.style.display === "none") openPopup();
    else closePopup();
  });

  /* --- recommend ----------------------------------------------------------- */
  function onRecommend(e) {
    e.preventDefault();
    var tt = t();
    var results = popup.querySelector("#dai-results");
    results.innerHTML = '<p class="result-title" style="color:#7a6a5d">…</p>';

    var payload = {
      budget: popup.querySelector("#dai-budget").value,
      occasion: popup.querySelector("#dai-occasion").value,
      country: popup.querySelector("#dai-country").value,
      lang: LANG,
      wrap: popup.querySelector("#dai-wrap").checked
    };

    fetch(RECOMMEND_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    })
      .then(function (r) { return r.json(); })
      .then(function (data) { renderResults(data, tt); })
      .catch(function () {
        results.innerHTML = '<p style="color:#7a6a5d">Error. Is the assistant running?</p>';
      });
  }

  function productCard(p, tt) {
    var primary = (LANG === "ar") ? p.name_ar : p.name;
    var secondary = (LANG === "ar") ? p.name : p.name_ar;
    var secondaryDir = (LANG === "ar") ? "" : ' dir="rtl"';
    var card = el("div", "card");
    card.innerHTML =
      '<img src="/images/' + p.image + '" alt="' + primary + '" loading="lazy">' +
      '<div class="card-info">' +
      '  <p class="card-name">' + primary + "</p>" +
      '  <p class="card-sub"' + secondaryDir + ">" + secondary + "</p>" +
      '  <p class="card-price">' + tt.sar + " " + p.price_sar.toFixed(2) + "</p>" +
      '  <button type="button" class="add" data-id="' + p.id + '">' + tt.add + "</button>" +
      "</div>";
    card.querySelector(".add").addEventListener("click", function () {
      var btn = this;
      btn.disabled = true;
      btn.textContent = "…";
      addToCart(p.id, function (ok) {
        if (ok) { toast(tt.added); btn.textContent = "✓"; }
        else { btn.textContent = tt.add; btn.disabled = false; }
      });
    });
    return card;
  }

  function renderResults(data, tt) {
    var results = popup.querySelector("#dai-results");
    if (data.blocked) {
      results.innerHTML =
        '<div class="blocked"><span class="badge">🛡️ ' + tt.guardrail + "</span>" +
        "<p>" + data.message + "</p></div>";
      return;
    }
    var html = '<p class="result-title">' + tt.resultTitle + "</p>";
    if (data.over_budget) {
      html += '<p class="note">' + data.message + "</p>";
    }
    if (data.reason) {
      html += '<p class="reason">' + data.reason + "</p>";
    }
    results.innerHTML = html;

    if (data.mode === "bundle" && data.bundle && data.bundle.length) {
      data.bundle.forEach(function (p) { results.appendChild(productCard(p, tt)); });
      var bundleBar = el("div", "bundle-bar");
      bundleBar.innerHTML =
        '<span class="bundle-total">' + tt.bundleTotal + ": " + tt.sar + " " +
        data.bundle_total.toFixed(2) + "</span>" +
        '<button type="button" class="add-bundle">' + tt.addBundle + "</button>";
      bundleBar.querySelector(".add-bundle").addEventListener("click", function () {
        var btn = this;
        btn.disabled = true;
        btn.textContent = "…";
        var ids = data.bundle.map(function (p) { return p.id; });
        addBundleToCart(ids, function (ok) {
          if (ok) { toast(tt.addedBundle); btn.textContent = "✓"; }
          else { btn.textContent = tt.addBundle; btn.disabled = false; }
        });
      });
      results.appendChild(bundleBar);
    } else {
      var list = [data.top].concat(data.alternatives || []);
      list.forEach(function (p) { if (p) results.appendChild(productCard(p, tt)); });
    }

    if (data.wrap && data.gift_card) {
      var wrapBox = el("div", "wrap-box");
      wrapBox.innerHTML =
        '<p class="wrap-title">🎁 ' + tt.wrapLabel + "</p>" +
        '<p class="wrap-card" dir="auto">' + data.gift_card + "</p>" +
        '<p class="wrap-note">' + data.wrap_note + "</p>";
      results.appendChild(wrapBox);
    }
  }

  /* --- add to the ORIGINAL store cart (same origin, same session) ---------- */
  function addToCart(productId, cb) {
    fetch(CART_ADD_URL + productId, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: "qty=1"
    })
      .then(function (r) { cb(r.ok || r.redirected); })
      .catch(function () { cb(false); });
  }

  /* --- add a whole bundle sequentially (preserves the session cookie) ------ */
  function addBundleToCart(ids, cb) {
    var i = 0;
    function next() {
      if (i >= ids.length) { cb(true); return; }
      fetch(CART_ADD_URL + ids[i], {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: "qty=1"
      })
        .then(function () { i++; next(); })
        .catch(function () { cb(false); });
    }
    next();
  }

  window.__daiWidget = {
    getFab: function () { return fab; },
    getPopup: function () { return popup; },
    getShadow: function () { return shadow; },
    getHost: function () { return host; }
  };
})();
