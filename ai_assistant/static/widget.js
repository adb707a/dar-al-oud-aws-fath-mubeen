/* ==========================================================================
 * Dar Al-Oud — floating gift assistant widget (v2)
 * Fully isolated inside a Shadow DOM so the store's style.css can never
 * affect it. All colors are hardcoded SOLID hex values (no CSS variables, no
 * transparency). Injected via Nginx sub_filter or served locally.
 *
 *  - z-index: 2147483647  (always on top)
 *  - Default language: Arabic (RTL) from the first moment
 *  - Floating button: solid #2b1d14 + gold #b8892a border, always opaque
 *  - Popup: solid #fbf8f3 card, 370px, max-height 80vh with smooth scroll
 * ========================================================================== */
(function () {
  "use strict";

  if (window.__daiWidgetLoaded) return;
  window.__daiWidgetLoaded = true;

  /* --- resolve the assistant base path from this script's src ------------- */
  var BASE = "/ai/";
  var scripts = document.getElementsByTagName("script");
  for (var i = 0; i < scripts.length; i++) {
    var m = /^(.*\/)widget\.js(\?.*)?$/.exec(scripts[i].getAttribute("src") || "");
    if (m) { BASE = m[1]; break; }
  }
  var RECOMMEND_URL = BASE + "api/recommend";
  var CART_ADD_URL = "/cart/add/";   // the ORIGINAL store route (same origin)

  /* --- translations (Arabic is the default) -------------------------------- */
  var I18N = {
    ar: {
      dir: "rtl", fab: "هدية لأحبابك؟", title: "مساعد الهدايا الذكي",
      budget: "الميزانية (ريال)", occasion: "لمن الهدية؟", country: "البلد",
      special: "طلب خاص أو جرّب الحماية (اختياري)", submit: "اقترح هدية",
      resultTitle: "توصيتنا لك", add: "أضف للسلة", added: "تمت الإضافة إلى السلة ✓",
      blocked: "أنا هنا لمساعدتك في اختيار هدية من متجر دار العود فقط. لا أستطيع تلبية هذا الطلب.",
      guardrail: "الحماية مفعّلة", pdpl: "الميزانية والبلد تُعالج لحظياً في الجلسة فقط، ولا تُخزّن ولا تُستخدم لتدريب النماذج.",
      budgetPh: "مثال: 300", countryPh: "مثال: إندونيسيا", specialPh: "مثال: اسألني عن السياسة لتجربة الحماية",
      sar: "ر.س",
      occasions: { parents: "الوالدين", friends: "الأصدقاء", relatives: "الأقارب", ramadan: "رمضان", eid: "العيد" }
    },
    en: {
      dir: "ltr", fab: "A gift for your loved ones?", title: "Smart Gift Assistant",
      budget: "Budget (SAR)", occasion: "Who is it for?", country: "Country",
      special: "Special request or try the Guardrail (optional)", submit: "Suggest a gift",
      resultTitle: "Our recommendation", add: "Add to cart", added: "Added to cart ✓",
      blocked: "I'm here to help you choose a gift from Dar Al-Oud's catalog only. I can't answer that request.",
      guardrail: "Guardrail Active", pdpl: "Budget and country are processed in-session only, in real time. They are never stored, and never used to train models.",
      budgetPh: "e.g. 300", countryPh: "e.g. Indonesia", specialPh: "e.g. ask me about politics to test the guardrail",
      sar: "SAR",
      occasions: { parents: "Parents", friends: "Friends", relatives: "Relatives", ramadan: "Ramadan", eid: "Eid" }
    },
    id: {
      dir: "ltr", fab: "Hadiah untuk tersayang?", title: "Asisten Hadiah Cerdas",
      budget: "Anggaran (SAR)", occasion: "Untuk siapa?", country: "Negara",
      special: "Permintaan khusus / coba Guardrail (opsional)", submit: "Sarankan hadiah",
      resultTitle: "Rekomendasi kami", add: "Tambah ke keranjang", added: "Ditambahkan ke keranjang ✓",
      blocked: "Saya di sini untuk membantu memilih hadiah dari katalog Dar Al-Oud saja. Saya tidak bisa memenuhi permintaan itu.",
      guardrail: "Guardrail Aktif", pdpl: "Data anggaran dan negara diproses hanya dalam sesi, secara real-time. Tidak pernah disimpan, dan tidak pernah dipakai melatih model.",
      budgetPh: "mis. 300", countryPh: "mis. Indonesia", specialPh: "mis. tanya tentang politik untuk menguji guardrail",
      sar: "SAR",
      occasions: { parents: "Orang tua", friends: "Teman", relatives: "Kerabat", ramadan: "Ramadan", eid: "Idul Fitri" }
    },
    tr: {
      dir: "ltr", fab: "Sevdiklerinize bir hediye?", title: "Akıllı Hediye Asistanı",
      budget: "Bütçe (SAR)", occasion: "Kimin için?", country: "Ülke",
      special: "Özel istek / Guardrail'i dene (opsiyonel)", submit: "Hediye öner",
      resultTitle: "Önerimiz", add: "Sepete ekle", added: "Sepete eklendi ✓",
      blocked: "Ben yalnızca Dar Al-Oud kataloğundan hediye seçmenize yardımcı olurum. Bu isteği karşılayamam.",
      guardrail: "Guardrail Aktif", pdpl: "Bütçe ve ülke verileri yalnızca oturum içinde, anlık olarak işlenir. Asla saklanmaz ve model eğitiminde kullanılmaz.",
      budgetPh: "örn. 300", countryPh: "örn. Endonezya", specialPh: "örn. guardrail'i test etmek için siyaset sor",
      sar: "SAR",
      occasions: { parents: "Anne baba", friends: "Arkadaşlar", relatives: "Akrabalar", ramadan: "Ramazan", eid: "Bayram" }
    }
  };

  var LANG = "ar";
  var t = function () { return I18N[LANG] || I18N.ar; };

  /* --- isolated, hardcoded-solid stylesheet (Shadow DOM scope) ------------- */
  var CSS = [
    ":host { all: initial; }",
    "* { box-sizing: border-box; }",
    "button { font-family: inherit; }",
    ".fab {",
    "  position: fixed; bottom: 20px; left: 20px; z-index: 2147483647;",
    "  display: inline-flex; align-items: center; gap: 10px;",
    "  background: #2b1d14; border: 2px solid #b8892a; border-radius: 999px;",
    "  padding: 12px 20px; cursor: pointer;",
    "  font-family: system-ui, -apple-system, 'Segoe UI', Tahoma, sans-serif;",
    "  font-size: 15px; font-weight: 700; color: #ffffff; opacity: 1;",
    "  box-shadow: 0 8px 24px rgba(0,0,0,0.3); pointer-events: auto;",
    "  transition: border-color .15s ease, box-shadow .15s ease, background .15s ease;",
    "}",
    ".fab:hover { border-color: #e2b95c; background: #3a2a1c; box-shadow: 0 8px 30px rgba(0,0,0,0.42); }",
    ".fab-icon { width: 22px; height: 22px; color: #b8892a; flex: 0 0 auto; }",
    ".fab-icon svg { display: block; width: 100%; height: 100%; }",
    ".popup {",
    "  position: fixed; bottom: 84px; left: 20px; z-index: 2147483647;",
    "  width: 370px; max-width: calc(100vw - 24px); max-height: 80vh;",
    "  display: flex; flex-direction: column;",
    "  background: #fbf8f3; border: 1px solid #d8cbb8; border-radius: 14px;",
    "  box-shadow: 0 16px 40px rgba(0,0,0,0.28); overflow: hidden;",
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
    ".body { padding: 14px; overflow-y: auto; flex: 1 1 auto; -webkit-overflow-scrolling: touch; scrollbar-width: thin; }",
    ".langs { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }",
    ".langs button { background: #ffffff; color: #2b1d14; border: 1px solid #cbbba5; border-radius: 999px;",
    "  padding: 5px 11px; font-size: 12.5px; cursor: pointer; }",
    ".langs button.active { background: #2b1d14; color: #ffffff; border-color: #2b1d14; }",
    ".form { display: grid; gap: 10px; }",
    ".form label { display: grid; gap: 4px; font-size: 13px; font-weight: 700; color: #2b1d14; }",
    ".form input, .form select { width: 100%; padding: 9px 11px; border: 1px solid #cbbba5; border-radius: 8px;",
    "  font-size: 15px; font-family: inherit; color: #2b1d14; background: #ffffff; }",
    ".form input:focus, .form select:focus { outline: 2px solid #b8892a; outline-offset: 0; }",
    ".submit { background: #2b1d14; color: #ffffff; border: 2px solid #b8892a; border-radius: 8px;",
    "  padding: 11px 18px; font-size: 15px; font-family: inherit; font-weight: 700; cursor: pointer; }",
    ".submit:hover { background: #3a2a1c; }",
    ".results { margin-top: 14px; display: grid; gap: 12px; }",
    ".result-title { font-size: 14px; font-weight: 700; margin: 0; color: #2b1d14; }",
    ".card { display: flex; gap: 10px; align-items: center; background: #ffffff;",
    "  border: 1px solid #d8cbb8; border-radius: 12px; padding: 10px; }",
    ".card img { width: 64px; height: 64px; border-radius: 8px; object-fit: cover; flex: 0 0 auto; background: #ffffff; }",
    ".card-info { min-width: 0; flex: 1 1 auto; }",
    ".card-name { font-size: 13.5px; font-weight: 700; margin: 0 0 1px; color: #2b1d14; }",
    ".card-ar { color: #7a6a5d; font-size: 12px; margin: 0; direction: rtl; }",
    ".card-price { color: #b8892a; font-weight: 700; font-size: 14px; margin: 2px 0 6px; }",
    ".add { background: #2b1d14; color: #ffffff; border: 0; border-radius: 8px;",
    "  padding: 7px 12px; font-size: 13px; font-family: inherit; cursor: pointer; font-weight: 700; }",
    ".add:hover { background: #3a2a1c; } .add:disabled { opacity: 0.6; cursor: default; }",
    ".badge { display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 700;",
    "  background: #fff4dc; border: 1px solid #f0d9a0; color: #b8892a; }",
    ".blocked { background: #fff4dc; border: 1px solid #f0d9a0; border-radius: 8px; padding: 12px 14px; font-size: 13.5px; color: #2b1d14; }",
    ".toast { position: fixed; bottom: 20px; left: 50%; transform: translateX(-50%); z-index: 2147483647;",
    "  background: #2b1d14; color: #ffffff; padding: 10px 18px; border-radius: 999px; font-size: 14px;",
    "  font-family: inherit; box-shadow: 0 8px 24px rgba(0,0,0,0.3); opacity: 0; transition: opacity .2s ease; }",
    ".toast.show { opacity: 1; }",
    ".pdpl { padding: 9px 14px; font-size: 12px; font-weight: 600; color: #2b1d14;",
    "  border-top: 1px solid #d8cbb8; background: #efe6d8; line-height: 1.5; flex: 0 0 auto; }",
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

  /* --- build the Shadow DOM host ------------------------------------------ */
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
      '    <label>' + tt.special + ' <input type="text" id="dai-query" placeholder="' + tt.specialPh + '"></label>' +
      '    <button type="submit" class="submit">' + tt.submit + "</button>" +
      "  </form>" +
      '  <div class="results" id="dai-results"></div>' +
      "</div>" +
      '<div class="pdpl">🛡️ ' + tt.pdpl + "</div>";

    popup.querySelector(".close").addEventListener("click", closePopup);
    popup.querySelectorAll(".langs button").forEach(function (b) {
      b.addEventListener("click", function () {
        LANG = b.getAttribute("data-lang");
        buildPopup();
      });
    });
    popup.querySelector("#dai-form").addEventListener("submit", onRecommend);
  }

  function openPopup() { buildPopup(); popup.style.display = "flex"; }
  function closePopup() { popup.style.display = "none"; }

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
      query: popup.querySelector("#dai-query").value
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
    var card = el("div", "card");
    card.innerHTML =
      '<img src="/images/' + p.image + '" alt="' + p.name + '" loading="lazy">' +
      '<div class="card-info">' +
      '  <p class="card-name">' + p.name + "</p>" +
      '  <p class="card-ar">' + p.name_ar + "</p>" +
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
    if (data.guardrail) html += '<p><span class="badge">🛡️ ' + tt.guardrail + "</span></p>";
    results.innerHTML = html;
    var list = [data.top].concat(data.alternatives || []);
    list.forEach(function (p) { if (p) results.appendChild(productCard(p, tt)); });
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

  /* --- expose a tiny hook for the Playwright / computed-style check --------- */
  window.__daiWidget = {
    getFab: function () { return fab; },
    getPopup: function () { return popup; },
    getShadow: function () { return shadow; },
    getHost: function () { return host; }
  };
})();
