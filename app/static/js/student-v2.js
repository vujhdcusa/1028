/* 學生端 v2 共用外殼（2026-11-11，邏輯參考設計示範 _design-demo/student-v2/common.js）
   - 帳號選單：字體大小滑桿（14–24px）、外觀（淺色／深色／跟系統）、玻璃效果滑桿、折射開關。
   - 手機（≤720px）：主選單改成底部浮動分頁列，往下捲縮成一顆。
   - 設定只存在這台瀏覽器的 localStorage；全部包在函式裡，不留全域變數。
   - 所有登入後頁面都載入；教職員版型（.topbar）只插外觀、折射、玻璃效果（字體與特效用版型自己的按鈕）。 */
(function () {
  "use strict";
  var root = document.documentElement;
  if (root.getAttribute("data-ui") !== "student-v2") { return; }
  root.classList.add("sv2-js");

  function get(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }
  function set(key, value) { try { localStorage.setItem(key, value); } catch (e) { /* 私密視窗等情況存不了，畫面照常 */ } }

  var mq = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  var isChromium = !!(navigator.userAgentData && navigator.userAgentData.brands &&
    navigator.userAgentData.brands.some(function (b) { return /Chromium/.test(b.brand); }));
  var FS_DEFAULT = 16;
  var GLASS_DEFAULT = 40;

  function applyTheme() {
    var t = get("ui-theme") || "auto";
    root.setAttribute("data-theme", t === "auto" ? (mq && mq.matches ? "dark" : "light") : t);
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) { meta.setAttribute("content", root.getAttribute("data-theme") === "dark" ? "#1f1b17" : "#f1ebe2"); }
  }
  function applySize() {
    // 舊的「小／中／大」切換已拿掉：清掉它留下的設定，免得和滑桿疊在一起
    root.removeAttribute("data-font-size");
    try { localStorage.removeItem("font-size"); } catch (e) { /* 存不了就算了 */ }
    var v = parseFloat(get("ui-fs"));
    if (v >= 14 && v <= 24) { root.style.fontSize = v + "px"; } else { root.style.removeProperty("font-size"); }
  }
  function applyGlass() {
    var g = get("ui-glass-v");
    var v = g === null ? GLASS_DEFAULT : +g;
    // 精簡特效（perf-guard.js，2026-11-25）：毛玻璃改不透明、折射關閉；不動使用者存的設定，改回全開就恢復
    var lite = root.getAttribute("data-perf") === "lite";
    if (lite) { v = 100; }
    root.style.setProperty("--galpha", (0.2 + 0.8 * v / 100).toFixed(2));
    root.style.setProperty("--gblur", (v >= 100 ? 0 : 8 + v * 0.36).toFixed(0) + "px");
    root.setAttribute("data-glass", v >= 100 ? "solid" : v <= 15 ? "clear" : "std");
    // 使用者自己調過「玻璃效果」就照他選的；沒調過才跟 Windows「透明效果」設定（2026-11-13）
    root.toggleAttribute("data-glass-chosen", g !== null);
    root.classList.toggle("lens", isChromium && !lite && get("ui-lens") !== "off");
  }
  applyTheme(); applySize(); applyGlass();
  document.addEventListener("perfchange", applyGlass);
  if (mq) {
    if (mq.addEventListener) { mq.addEventListener("change", applyTheme); } else if (mq.addListener) { mq.addListener(applyTheme); }
  }

  /* 折射濾鏡：玻璃邊緣把背後內容稍微扭曲（只有 Chromium 會用到） */
  if (isChromium) {
    var ns = "http://www.w3.org/2000/svg";
    var fsvg = document.createElementNS(ns, "svg");
    fsvg.setAttribute("width", "0"); fsvg.setAttribute("height", "0"); fsvg.setAttribute("aria-hidden", "true");
    fsvg.style.position = "absolute";
    fsvg.innerHTML = '<filter id="sv2-lens" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency="0.008 0.012" numOctaves="2" seed="3" result="n"/><feGaussianBlur in="n" stdDeviation="2" result="nb"/><feDisplacementMap in="SourceGraphic" in2="nb" scale="38" xChannelSelector="R" yChannelSelector="G"/></filter>';
    document.body.appendChild(fsvg);
  }

  /* ---------- 帳號選單裡的外觀設定 ---------- */
  function svg(path) { return '<svg viewBox="0 0 24 24" aria-hidden="true">' + path + "</svg>"; }
  var ICON = {
    sun: svg('<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>'),
    moon: svg('<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>'),
    auto: svg('<circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor"/>'),
    lens: svg('<circle cx="12" cy="12" r="8"/><path d="M7.5 10a5 5 0 0 1 4-3.5"/>'),
    flat: svg('<rect x="4" y="4" width="16" height="16" rx="5"/><path d="M4 20L20 4"/>')
  };
  var SLIDERS = {
    "ui-fs": { min: 14, max: 24, step: 0.5, def: FS_DEFAULT, label: "字體大小",
      ticks: [[14, "14px"], [16, "標準"], [18, "18px"], [20, "20px"], [24, "24px"]],
      fmt: function (v) { return v + "px"; }, apply: applySize },
    "ui-glass-v": { min: 0, max: 100, step: 1, def: GLASS_DEFAULT, label: "玻璃效果",
      ticks: [[0, "清透"], [40, "標準"], [75, "霧面"], [100, "不透明"]],
      fmt: function (v) { return v >= 100 ? "不透明" : v + "%"; }, apply: applyGlass }
  };
  function sliderHtml(key) {
    var s = SLIDERS[key];
    var stored = get(key);
    var cur = stored === null || isNaN(+stored) ? s.def : +stored;
    var ticks = s.ticks.map(function (t) {
      return '<button type="button" data-v="' + t[0] + '" style="left:' + ((t[0] - s.min) / (s.max - s.min) * 100) + '%"' +
        (t[0] === s.def ? ' class="is-default"' : "") + ' tabindex="-1">' + t[1] + "</button>";
    }).join("");
    return '<div class="sv2-sld" data-k="' + key + '"><div class="sv2-sld__ticks">' + ticks + "</div>" +
      '<input type="range" min="' + s.min + '" max="' + s.max + '" step="' + s.step + '" value="' + cur + '" aria-label="' + s.label + '" aria-valuetext="' + s.fmt(cur) + '"></div>';
  }
  function segHtml(key, items, disabled) {
    return '<div class="sv2-seg" role="group" data-k="' + key + '">' + items.map(function (it) {
      return '<button type="button" data-v="' + it[0] + '" aria-label="' + it[1] + '" title="' + (disabled ? "這個瀏覽器不支援折射" : it[1]) + '" aria-pressed="false"' + (disabled ? " disabled" : "") + ">" + it[2] + "</button>";
    }).join("") + "</div>";
  }

  var panel = document.getElementById("account-menu-panel");
  // 教職員新版型（staff_shell.html 的 .topbar，2026-11-24）已有自己的「字體大小」「特效」按鈕，
  // 這裡只補外觀、折射、玻璃效果（2026-11-25 使用者發現換版型後清透與深淺色不見了）
  var staffTop = document.querySelector(".topbar");
  if (panel && (staffTop || document.querySelector(".masthead--student, .masthead--app"))) {
    var prefs = document.createElement("div");
    prefs.className = "sv2-prefs";
    var look = '<div class="sv2-row"><div><h4>外觀</h4>' +
      segHtml("ui-theme", [["light", "淺色", ICON.sun], ["dark", "深色", ICON.moon], ["auto", "跟系統", ICON.auto]], false) +
      "</div><div><h4>折射</h4>" +
      segHtml("ui-lens", [["on", "折射開", ICON.lens], ["off", "折射關", ICON.flat]], !isChromium) +
      "</div></div><h4>玻璃效果</h4>" + sliderHtml("ui-glass-v");
    // 2026-11-25 使用者要求：教職員也用同一組（字體滑桿、外觀、折射、玻璃、特效），舊的「小／中／大」按鈕拿掉
    prefs.innerHTML =
      '<h4 id="sv2-fs-title">字體大小</h4>' + sliderHtml("ui-fs") + look +
      // 12-28：管理員在「功能開關」開放時才有「特效」這一組
      (!document.documentElement.hasAttribute("data-effects-menu") ? "" : "<h4>特效</h4>" + segHtml("ui-perf", [["auto", "自動（電腦吃力時自動降低特效）", ICON.auto], ["full", "全開", ICON.lens], ["lite", "精簡（關閉毛玻璃等特效）", ICON.flat]], false));
    var rows = panel.querySelectorAll(".account-menu__row");
    var who = panel.querySelector(".account-menu__who");
    var after = rows.length ? rows[rows.length - 1] : who;
    if (after && after.nextSibling) { panel.insertBefore(prefs, after.nextSibling); } else { panel.insertBefore(prefs, panel.firstChild); }

    function sync() {
      prefs.querySelectorAll(".sv2-seg").forEach(function (seg) {
        var cur = get(seg.dataset.k) || (seg.dataset.k === "ui-theme" || seg.dataset.k === "ui-perf" ? "auto" : "on");
        seg.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.v === cur)); });
      });
    }
    function paint(sl) {
      var r = sl.querySelector("input");
      var s = SLIDERS[sl.dataset.k];
      r.style.setProperty("--p", ((r.value - r.min) / (r.max - r.min) * 100) + "%");
      r.setAttribute("aria-valuetext", s.fmt(+r.value));
      sl.querySelectorAll(".sv2-sld__ticks button").forEach(function (b) { b.classList.toggle("is-on", +b.dataset.v === +r.value); });
      prefs.querySelectorAll(".sv2-sld").forEach(fitTicks);   // 字體一變，兩條滑桿的刻度字寬都會變
    }
    // 刻度字防撞（11-29 使用者：字體調到最小時 18px、20px 不見）：原本用「滑桿窄於 220px 就藏中間刻度」，
    // 但選單寬度會跟字體一起縮放，字變小時其實放得下。改成實際量：全部先顯示，再把撞到旁邊的中間刻度藏起來；
    // 最小、最大、標準與目前選中的刻度永遠顯示。
    function fitTicks(sl) {
      var bs = Array.prototype.slice.call(sl.querySelectorAll(".sv2-sld__ticks button"));
      bs.forEach(function (b) { b.style.visibility = ""; });
      sl.classList.remove("is-tight");
      if (!sl.offsetWidth) { return; }
      var keep = function (b, i) { return i === 0 || i === bs.length - 1 || b.classList.contains("is-default") || b.classList.contains("is-on"); };
      var shown = bs.filter(keep);
      var near = function (a, c) { var p = a.getBoundingClientRect(), q = c.getBoundingClientRect(); return p.left < q.right + 4 && q.left < p.right + 4; };
      // 一定要顯示的刻度彼此撞到（手機＋字體最大時「14px」貼著「標準」）：整排刻度字縮小
      for (var i = 1; i < shown.length; i += 1) { if (near(shown[i - 1], shown[i])) { sl.classList.add("is-tight"); break; } }
      bs.forEach(function (b, i) {
        if (keep(b, i)) { return; }
        var r = b.getBoundingClientRect();
        var hit = shown.some(function (o) { var q = o.getBoundingClientRect(); return r.left < q.right + 4 && q.left < r.right + 4; });
        if (hit) { b.style.visibility = "hidden"; } else { shown.push(b); }
      });
    }
    function refitAll() { prefs.querySelectorAll(".sv2-sld").forEach(fitTicks); }
    window.addEventListener("resize", refitAll);
    // 選單收起來時量不到寬度，打開時再量一次
    document.addEventListener("click", function (event) {
      if (event.target.closest && event.target.closest('[aria-controls="account-menu-panel"]')) { setTimeout(refitAll, 60); }
    });
    // 12-28 大測試 E-04：頂端列的 Aa 鈕＝幫忙點頭像打開帳號選單，焦點放到字體大小滑桿
    var fontOpen = document.querySelector("[data-font-open]");
    var menuBtn = document.querySelector('.account-menu__button[aria-controls="account-menu-panel"]');
    if (fontOpen && menuBtn) {
      fontOpen.addEventListener("click", function (event) {
        event.stopPropagation(); // 不要讓 components.js 以為點到選單外面
        if (menuBtn.getAttribute("aria-expanded") !== "true") { menuBtn.click(); }
        panel.scrollTop = 0;
        prefs.querySelector('.sv2-sld[data-k="ui-fs"] input').focus({ preventScroll: true });
      });
    }
    prefs.addEventListener("click", function (event) {
      event.stopPropagation(); // 不要讓 components.js 以為點到外面而關掉選單
      var b = event.target.closest(".sv2-seg button");
      if (!b || b.disabled) { return; }
      var key = b.parentElement.dataset.k;
      if (key === "ui-perf") { if (window.perfGuard) { window.perfGuard.setMode(b.dataset.v); } set(key, b.dataset.v); }
      else { set(key, b.dataset.v); }
      if (key === "ui-theme") { applyTheme(); } else { applyGlass(); }
      sync();
    });
    prefs.querySelectorAll(".sv2-sld").forEach(function (sl) {
      var r = sl.querySelector("input");
      var key = sl.dataset.k;
      var s = SLIDERS[key];
      paint(sl);
      r.addEventListener("input", function () {
        var range = s.max - s.min;
        for (var i = 0; i < s.ticks.length; i += 1) {
          if (Math.abs(s.ticks[i][0] - r.value) <= range * 0.025) { r.value = s.ticks[i][0]; break; }
        }
        set(key, r.value);
        s.apply();
        paint(sl);
      });
      sl.querySelectorAll(".sv2-sld__ticks button").forEach(function (b) {
        b.addEventListener("click", function () { r.value = b.dataset.v; r.dispatchEvent(new Event("input")); });
      });
    });
    sync();
    document.addEventListener("perfchange", sync);
  }

  /* ---------- 手機底部分頁列：從頂端主選單產生，連結與目前頁完全相同 ---------- */
  var ICONS = {
    "我的五年": '<path d="M4 18c3-8 6 2 9-6s5-4 7-6"/><circle cx="4" cy="18" r="1.6"/><circle cx="20" cy="6" r="1.6"/>',
    "我的資料": '<path d="M3 7h6l2 2h10v10H3z"/>',
    "畢業門檻": '<path d="M2 9l10-5 10 5-10 5z"/><path d="M6 11v5c3 2 9 2 12 0v-5"/>',
    "目標校系": '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="4"/><circle cx="12" cy="12" r="1"/>',
    "備審資料": '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5"/><path d="M10 13h6M10 17h6"/>',
    "我的待辦": '<path d="M9 6h11M9 12h11M9 18h11"/><path d="M4 6l1 1 2-2M4 12l1 1 2-2M4 18l1 1 2-2"/>'
  };
  var nav = document.getElementById("student-mainnav");
  if (nav) {
    var bar = document.createElement("nav");
    bar.className = "sv2-tabbar sv2-glass";
    bar.setAttribute("aria-label", "主要導覽（手機）");
    nav.querySelectorAll("a").forEach(function (a) {
      var label = (a.childNodes[0] && a.childNodes[0].nodeType === 3 ? a.childNodes[0].textContent : a.textContent).trim();
      var tab = document.createElement("a");
      tab.className = "sv2-tab";
      tab.href = a.getAttribute("href");
      if (a.hasAttribute("aria-current")) { tab.setAttribute("aria-current", a.getAttribute("aria-current")); }
      tab.innerHTML = svg(ICONS[label] || "") + "<span></span>";
      tab.querySelector("span").textContent = label;
      var count = a.querySelector(".mainnav__count");
      if (count) {
        var dot = document.createElement("i");
        dot.className = "sv2-dot";
        dot.textContent = count.textContent.trim();
        dot.setAttribute("aria-label", count.getAttribute("aria-label") || "");
        tab.appendChild(dot);
      }
      bar.appendChild(tab);
    });
    document.body.appendChild(bar);
    // 2026-11-28 使用者：動線要簡單，底部列固定顯示五格，往下滑也不縮成圓鈕（原本縮小的做法在 83849cb8）。
  }

  // A1（走查 B 批）：手機分頁列改成單列可左右滑後，目前所在的那一格要自動捲到分頁列中間。
  // 只捲分頁列本身（改它的 scrollLeft），整頁不會跟著捲；開啟「減少動態效果」時不用平滑捲動。
  function centerCurrentSubnavTab() {
    var current = document.querySelector(".subnav a[aria-current], .localnav__row a[aria-current]");
    if (!current) { return; }
    var scroller = current.parentElement;
    while (scroller && scroller.scrollWidth <= scroller.clientWidth + 1) {
      if (scroller.classList && (scroller.classList.contains("subnav") || scroller.classList.contains("localnav__row"))) { return; }
      scroller = scroller.parentElement;
    }
    if (!scroller) { return; }
    var box = scroller.getBoundingClientRect();
    var tab = current.getBoundingClientRect();
    var left = scroller.scrollLeft + (tab.left - box.left) - (box.width - tab.width) / 2;
    var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    scroller.scrollTo({ left: Math.max(0, left), top: 0, behavior: reduce ? "auto" : "smooth" });
  }
  centerCurrentSubnavTab();
})();
