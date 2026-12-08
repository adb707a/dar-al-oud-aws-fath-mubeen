/* دار العود — اختبار الأداء (واجهة الويب) */
(function () {
  "use strict";

  const MODES = {
    1: { total: [100, 1000, 600], dur: [15, 40, 20], rate: [10, 35] },
    2: { total: [1500, 10000, 4500], dur: [45, 180, 90], rate: [45, 85] },
    3: { total: [20, 80, 50], dur: [1, 5, 3], rate: null },
  };

  const $ = (id) => document.getElementById(id);
  const totalSlider = $("totalSlider");
  const durSlider = $("durSlider");
  const totalVal = $("totalVal");
  const durVal = $("durVal");
  const rateBadge = $("rateBadge");

  let currentMode = 1;
  let running = false;
  let pollTimer = null;

  // ------------------------------------------------------------------
  // أدوات
  // ------------------------------------------------------------------
  function clamp(v, lo, hi) { return Math.min(hi, Math.max(lo, v)); }

  function fmtRate(r) {
    const x = Math.round(r * 10) / 10;
    return Number.isInteger(x) ? String(x) : x.toFixed(1);
  }

  function rateTone(rate, cfg) {
    if (!cfg.rate) return "";
    const [rmin, rmax] = cfg.rate;
    const f = (rate - rmin) / (rmax - rmin);
    if (f < 0.5) return "low";
    if (f < 0.85) return "mid";
    return "high";
  }

  // ------------------------------------------------------------------
  // ربط الشريطين (حدود ديناميكية تمنع الأرقام المتناقضة)
  // ------------------------------------------------------------------
  function sync(changed) {
    const cfg = MODES[currentMode];
    let T = clamp(+totalSlider.value, cfg.total[0], cfg.total[1]);
    let D = clamp(+durSlider.value, cfg.dur[0], cfg.dur[1]);

    if (cfg.rate) {
      const [rmin, rmax] = cfg.rate;
      if (changed === "total") {
        const dmin = Math.max(cfg.dur[0], Math.ceil(T / rmax));
        const dmax = Math.min(cfg.dur[1], Math.floor(T / rmin));
        durSlider.min = dmin;
        durSlider.max = dmax;
        D = clamp(D, dmin, dmax);
      } else {
        const tmin = Math.max(cfg.total[0], Math.ceil(D * rmin));
        const tmax = Math.min(cfg.total[1], Math.floor(D * rmax));
        totalSlider.min = tmin;
        totalSlider.max = tmax;
        T = clamp(T, tmin, tmax);
      }
    } else {
      totalSlider.min = cfg.total[0];
      totalSlider.max = cfg.total[1];
      durSlider.min = cfg.dur[0];
      durSlider.max = cfg.dur[1];
    }

    totalSlider.value = T;
    durSlider.value = D;
    totalVal.textContent = T;
    durVal.textContent = D;

    const rate = T / D;
    rateBadge.textContent = fmtRate(rate) + " طلب/ثانية";
    rateBadge.className = "rate-badge" + (rateTone(rate, cfg) ? " " + rateTone(rate, cfg) : "");
  }

  function resetMode(mode) {
    const cfg = MODES[mode];
    totalSlider.min = cfg.total[0];
    totalSlider.max = cfg.total[1];
    durSlider.min = cfg.dur[0];
    durSlider.max = cfg.dur[1];
    totalSlider.value = cfg.total[2];
    durSlider.value = cfg.dur[2];
    // تعيين كلا الشريطين ثم مزامنة كاملة
    sync("total");
    sync("duration");
  }

  totalSlider.addEventListener("input", () => sync("total"));
  durSlider.addEventListener("input", () => sync("duration"));

  // ------------------------------------------------------------------
  // التبويبات
  // ------------------------------------------------------------------
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (running) return;
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      currentMode = +btn.dataset.mode;
      resetMode(currentMode);
    });
  });

  // ------------------------------------------------------------------
  // البدء / الإيقاف
  // ------------------------------------------------------------------
  function setRunning(v) {
    running = v;
    totalSlider.disabled = v;
    durSlider.disabled = v;
    document.querySelectorAll(".tab").forEach((b) => (b.disabled = v));
    $("startBtn").disabled = v;
    $("stopBtn").disabled = !v;
  }

  $("startBtn").addEventListener("click", async () => {
    if (running) return;
    const total = +totalSlider.value;
    const duration = +durSlider.value;
    setRunning(true);
    resetKpis(true);
    try {
      const r = await fetch("/api/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: currentMode, total, duration }),
      });
      const res = await r.json();
      if (!res.ok) {
        setRunning(false);
        showStatus(res.error || "تعذّر بدء الاختبار");
        return;
      }
      showStatus(null);
      pollNow();
    } catch (e) {
      setRunning(false);
      showStatus("تعذّر الاتصال بالخادم المحلي");
    }
  });

  $("stopBtn").addEventListener("click", async () => {
    await fetch("/api/stop", { method: "POST" });
  });

  // ------------------------------------------------------------------
  // شريط الحالة (عبر شريط التقدم)
  // ------------------------------------------------------------------
  function showStatus(msg) {
    const el = $("status");
    if (msg) {
      el.textContent = msg;
      el.classList.remove("hidden");
    } else {
      el.textContent = "";
      el.classList.add("hidden");
    }
  }

  // ------------------------------------------------------------------
  // بطاقات الأرقام + الجدول
  // ------------------------------------------------------------------
  function resetKpis(full) {
    ["kpiRate", "kpiOk", "kpiAvg", "kpiRps", "kpiFail", "kpiMax"].forEach((id) => {
      $(id).textContent = "—";
      $(id).className = "kpi-value";
    });
    $("progressFill").style.width = "0%";
    if (full) {
      $("rows").innerHTML = "";
      $("empty").style.display = "block";
    }
  }

  function render(s) {
    const done = s.done || 0;
    const ok = s.ok || 0;
    const fail = (s.fail || 0) + (s.errors || 0) + (s.timeouts || 0);
    const pct = done ? (ok / done) * 100 : 0;

    const elRate = $("kpiRate");
    elRate.textContent = done ? pct.toFixed(1) + "%" : "—";
    elRate.className = "kpi-value " + (done ? (pct >= 99 ? "ok" : "bad") : "");

    $("kpiOk").textContent = done ? ok + " / " + done : "—";
    $("kpiAvg").textContent = done ? s.avg_ms + " ms" : "—";
    $("kpiRps").textContent = done && s.elapsed > 0 ? fmtRate(done / s.elapsed) : "—";
    $("kpiFail").textContent = done ? String(fail) : "—";
    $("kpiFail").className = "kpi-value " + (fail > 0 ? "bad" : "ok");
    $("kpiMax").textContent = done ? s.max_ms + " ms" : "—";

    // التقدم
    const target = s.target || 0;
    const prog = target > 0 ? Math.min(100, (done / target) * 100) : 0;
    $("progressFill").style.width = prog + "%";

    // الجدول
    const ps = s.per_second || {};
    const keys = Object.keys(ps).map(Number).sort((a, b) => a - b);
    const rows = $("rows");
    rows.innerHTML = "";
    if (keys.length) {
      $("empty").style.display = "none";
      keys.forEach((sec) => {
        const [cnt, ms, okn] = ps[sec];
        const avg = cnt ? Math.round(ms / cnt) : 0;
        const tr = document.createElement("tr");
        const tds = [sec + 1, cnt, avg, okn];
        const tdsHTML = tds.map((v, i) => {
          if (i === 3) {
            return '<td class="' + (okn === cnt ? "suc" : "err") + '">' + okn + "</td>";
          }
          return "<td>" + v + "</td>";
        }).join("");
        tr.innerHTML = tdsHTML;
        rows.appendChild(tr);
      });
    } else {
      $("empty").style.display = "block";
    }
  }

  // ------------------------------------------------------------------
  // الاستطلاع
  // ------------------------------------------------------------------
  async function pollNow() {
    try {
      const r = await fetch("/api/state");
      const st = await r.json();
      if (st.snapshot) render(st.snapshot);
      if (st.running) {
        setRunning(true);
      } else if (running) {
        // اكتمل الاختبار
        setRunning(false);
        showStatus(null);
      }
    } catch (e) { /* تجاهل */ }
  }

  pollTimer = setInterval(pollNow, 600);

  // ------------------------------------------------------------------
  // الإعدادات
  // ------------------------------------------------------------------
  async function openSettings() {
    const r = await fetch("/api/settings");
    const s = await r.json();
    $("url1").value = s["1"] || "";
    $("url2").value = s["2"] || "";
    $("url3").value = s["3"] || "";
    $("settingsModal").classList.remove("hidden");
  }
  $("settingsBtn").addEventListener("click", openSettings);
  $("closeSettings").addEventListener("click", () => $("settingsModal").classList.add("hidden"));
  $("saveSettings").addEventListener("click", async () => {
    await fetch("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        "1": $("url1").value.trim(),
        "2": $("url2").value.trim(),
        "3": $("url3").value.trim(),
      }),
    });
    $("settingsModal").classList.add("hidden");
  });
  $("settingsModal").addEventListener("click", (e) => {
    if (e.target === $("settingsModal")) $("settingsModal").classList.add("hidden");
  });

  // ------------------------------------------------------------------
  // نبض القلب + الإيقاف عند الإغلاق
  // ------------------------------------------------------------------
  setInterval(() => {
    try { fetch("/api/heartbeat"); } catch (e) { /* تجاهل */ }
  }, 3000);

  window.addEventListener("beforeunload", () => {
    try { navigator.sendBeacon("/api/shutdown"); } catch (e) { /* تجاهل */ }
  });

  // تهيئة
  resetMode(1);
  pollNow();
})();
