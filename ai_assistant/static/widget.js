/* ==========================================================================
 * Dar Al-Oud — floating gift assistant widget
 * Injected into the store via Nginx sub_filter (or locally). No store code is
 * modified. Adds a small floating gift button; clicking it opens a ~360px
 * popup that recommends gifts from the 30 real products and can add them
 * directly to the store's cart.
 * ========================================================================== */
(function () {
  "use strict";

  if (window.__daiWidgetLoaded) return;
  window.__daiWidgetLoaded = true;

  /* --- resolve the assistant base path from this script's src ----------- */
  var BASE = "/ai/";
  var scripts = document.getElementsByTagName("script");
  for (var i = 0; i < scripts.length; i++) {
    var m = /^(.*\/)widget\.js(\?.*)?$/.exec(scripts[i].getAttribute("src") || "");
    if (m) { BASE = m[1]; break; }
  }
  var RECOMMEND_URL = BASE + "api/recommend";
  var CART_ADD_URL = "/cart/add/";   // the ORIGINAL store route (same origin)

  /* --- translations ------------------------------------------------------ */
  var I18N = {
    ar: {
      dir: "rtl", fab: "هدية لأحبابك؟", title: "مساعد الهدايا الذكي",
      budget: "الميزانية (ريال)", occasion: "لمن الهدية؟", country: "البلد",
      special: "طلب خاص أو جرّب الحماية (اختياري)", submit: "رشّح هدية",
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
      special: "Special request or try the Guardrail (optional)", submit: "Recommend a gift",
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
      special: "Permintaan khusus / coba Guardrail (opsional)", submit: "Rekomendasikan hadiah",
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

  /* --- small helpers ------------------------------------------------------ */
  var GIFT_SVG =
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">' +
    '<rect x="3" y="7" width="18" height="4"/>' +
    '<path d="M5 11v9h14v-9"/>' +
    '<path d="M12 7v13"/>' +
    '<path d="M12 7c-4 0-5.5-3.2-3.4-3.2C10.8 3.8 12 7 12 7z"/>' +
    '<path d="M12 7c4 0 5.5-3.2 3.4-3.2C13.2 3.8 12 7 12 7z"/>' +
    '</svg>';

  function el(tag, cls, html) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (html !== undefined) e.innerHTML = html;
    return e;
  }

  var toastEl;
  function toast(msg) {
    if (!toastEl) {
      toastEl = el("div", "dai-toast");
      document.body.appendChild(toastEl);
    }
    toastEl.textContent = msg;
    toastEl.classList.add("dai-show");
    setTimeout(function () { toastEl.classList.remove("dai-show"); }, 2200);
  }

  /* --- inject the isolated stylesheet ------------------------------------ */
  var link = document.createElement("link");
  link.rel = "stylesheet";
  link.href = BASE + "widget.css";
  document.head.appendChild(link);

  /* --- floating button ---------------------------------------------------- */
  var fab = el("button", "dai-fab");
  fab.type = "button";
  fab.innerHTML = '<span class="dai-fab-icon">' + GIFT_SVG + '</span>' +
                  '<span class="dai-fab-label">' + t().fab + '</span>';
  document.body.appendChild(fab);

  /* --- popup -------------------------------------------------------------- */
  var popup = el("div", "dai-popup");
  popup.style.display = "none";
  document.body.appendChild(popup);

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
                     (code === LANG ? ' class="dai-active"' : "") + ">" +
                     langNames[code] + "</button>";
    });

    popup.setAttribute("dir", tt.dir);
    popup.innerHTML =
      '<div class="dai-head">' +
      '  <span class="dai-head-title"><span class="dai-head-icon">' + GIFT_SVG + "</span>" + tt.title + "</span>" +
      '  <button type="button" class="dai-close" aria-label="close">&times;</button>' +
      "</div>" +
      '<div class="dai-body">' +
      '  <div class="dai-langs">' + langButtons + "</div>" +
      '  <form class="dai-form" id="dai-form">' +
      '    <label>' + tt.budget + ' <input type="number" id="dai-budget" min="1" placeholder="' + tt.budgetPh + '" required></label>' +
      '    <label>' + tt.occasion + ' <select id="dai-occasion">' + occOptions + "</select></label>" +
      '    <label>' + tt.country + ' <input type="text" id="dai-country" placeholder="' + tt.countryPh + '"></label>' +
      '    <label>' + tt.special + ' <input type="text" id="dai-query" placeholder="' + tt.specialPh + '"></label>' +
      '    <button type="submit" class="dai-submit">' + tt.submit + "</button>" +
      "  </form>" +
      '  <div class="dai-results" id="dai-results"></div>' +
      "</div>" +
      '<div class="dai-pdpl">🛡️ ' + tt.pdpl + "</div>";

    popup.querySelector(".dai-close").addEventListener("click", closePopup);
    popup.querySelectorAll(".dai-langs button").forEach(function (b) {
      b.addEventListener("click", function () {
        LANG = b.getAttribute("data-lang");
        buildPopup();
      });
    });
    popup.querySelector("#dai-form").addEventListener("submit", onRecommend);
  }

  function openPopup() {
    buildPopup();
    popup.style.display = "flex";
  }
  function closePopup() { popup.style.display = "none"; }

  fab.addEventListener("click", function () {
    if (popup.style.display === "none") openPopup();
    else closePopup();
  });

  /* --- recommend ---------------------------------------------------------- */
  function onRecommend(e) {
    e.preventDefault();
    var tt = t();
    var results = popup.querySelector("#dai-results");
    results.innerHTML = '<p class="dai-result-title" style="color:var(--dai-muted)">…</p>';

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
        results.innerHTML = '<p style="color:var(--dai-muted)">Error. Is the assistant running?</p>';
      });
  }

  function productCard(p, tt) {
    var card = el("div", "dai-card");
    card.innerHTML =
      '<img src="/images/' + p.image + '" alt="' + p.name + '" loading="lazy">' +
      '<div class="dai-card-info">' +
      '  <p class="dai-card-name">' + p.name + "</p>" +
      '  <p class="dai-card-ar">' + p.name_ar + "</p>" +
      '  <p class="dai-card-price">' + tt.sar + " " + p.price_sar.toFixed(2) + "</p>" +
      '  <button type="button" class="dai-add" data-id="' + p.id + '">' + tt.add + "</button>" +
      "</div>";
    card.querySelector(".dai-add").addEventListener("click", function () {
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
        '<div class="dai-blocked"><span class="dai-badge">🛡️ ' + tt.guardrail + "</span>" +
        "<p>" + data.message + "</p></div>";
      return;
    }
    var html = '<p class="dai-result-title">' + tt.resultTitle + "</p>";
    if (data.guardrail) html += '<p><span class="dai-badge">🛡️ ' + tt.guardrail + "</span></p>";
    results.innerHTML = html;
    var list = [data.top].concat(data.alternatives || []);
    list.forEach(function (p) {
      if (p) results.appendChild(productCard(p, tt));
    });
  }

  /* --- add to the ORIGINAL store cart (same origin, same session) --------- */
  function addToCart(productId, cb) {
    fetch(CART_ADD_URL + productId, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: "qty=1"
    })
      .then(function (r) { cb(r.ok || r.redirected); })
      .catch(function () { cb(false); });
  }

  buildPopup();
})();
