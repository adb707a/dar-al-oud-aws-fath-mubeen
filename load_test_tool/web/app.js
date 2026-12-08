/* دار العود — اختبار الأداء (واجهة الويب) */
(function () {
  "use strict";

  // [الأدنى، الموصى به، الأعلى]
  const MODES = {
    1: { total: [100, 600, 1000], dur: [15, 25, 45] },
    2: { total: [1500, 5000, 10000], dur: [45, 90, 180] },
  };

  const $ = (id) => document.getElementById(id);
  const totalSlider = $("totalSlider");
  const durSlider = $("durSlider");
  const totalVal = $("totalVal");
  const durVal = $("durVal");
  const rateBadge = $("rateBadge");
  const totalMin = $("totalMin"), totalMax = $("totalMax"), totalRec = $("totalRec");
  const durMin = $("durMin"), durMax = $("durMax"), durRec = $("durRec");

  let currentMode = 1;
  let running = false;
  let pollTimer = null;

  // ------------------------------------------------------------------
  // أدوات
  // ------------------------------------------------------------------
  function fmtRate(r) {
    const x = Math.round(r * 10) / 10;
    return Number.isInteger(x) ? String(x) : x.toFixed(1);
  }
  function pctOf(arr, rec) {
    return ((rec - arr[0]) / (arr[2] - arr[0])) * 100;
  }

  // ------------------------------------------------------------------
  // الشريطان منفصلان تماماً — نحسب المعدل فقط
  // ------------------------------------------------------------------
  function updateRate() {
    const T = +totalSlider.value, D = +durSlider.value;
    totalVal.textContent = T;
    durVal.textContent = D;
    rateBadge.textContent = fmtRate(T / D) + " طلب/ثانية";
  }

  function updateMarkers() {
    const c = MODES[currentMode];
    totalMin.textContent = "الأدنى " + c.total[0];
    totalMax.textContent = "الأعلى " + c.total[2];
    totalRec.textContent = "الموصى به " + c.total[1];
    totalRec.style.right = pctOf(c.total, c.total[1]) + "%";
    durMin.textContent = "الأدنى " + c.dur[0];
    durMax.textContent = "الأعلى " + c.dur[2];
    durRec.textContent = "الموصى به " + c.dur[1];
    durRec.style.right = pctOf(c.dur, c.dur[1]) + "%";
  }

  function applyMode(mode) {
    const c = MODES[mode];
    totalSlider.min = c.total[0];
    totalSlider.max = c.total[2];
    durSlider.min = c.dur[0];
    durSlider.max = c.dur[2];
    totalSlider.value = c.total[1];
    durSlider.value = c.dur[1];
    updateMarkers();
    updateRate();
  }

  totalSlider.addEventListener("input", updateRate);
  durSlider.addEventListener("input", updateRate);

  // ------------------------------------------------------------------
  // التبويبات
  // ------------------------------------------------------------------
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (running) return;
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      currentMode = +btn.dataset.mode;
      applyMode(currentMode);
    });
  });

  $("recBtn").addEventListener("click", () => {
    if (!running) applyMode(currentMode);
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
        tr.innerHTML =
          "<td>" + (sec + 1) + "</td>" +
          "<td>" + cnt + "</td>" +
          "<td>" + avg + "</td>" +
          '<td class="' + (okn === cnt ? "suc" : "err") + '">' + okn + "</td>";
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
  applyMode(1);
  pollNow();
})();
