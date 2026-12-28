/* 自動降低特效（2026-11-25，W10 效能量測的結論）
   - 目的：文書電腦掉格時，自動關掉首頁小人動畫、毛玻璃與折射、側欄收合動畫；一般電腦完全不受影響。背景方塊一律保留動畫（使用者 2026-11-25）。
   - 三種模式（帳號選單 → 外觀 → 特效，存在 localStorage 的 ui-perf）：
       自動（預設）：載入後取樣畫面，持續掉格才降級；全開：永遠不降級；精簡：永遠降級。
   - 降級＝在 <html> 加 data-perf="lite"，樣式在 css/perf-lite.css；毛玻璃由 student-v2.js 聽 perfchange 事件改成不透明。
   - 系統的「減少動態效果」（prefers-reduced-motion）不需要偵測，perf-lite.css 直接尊重。
   - 自動降級的判斷（載入後 1.5 秒開始，分頁在背景就作廢）：
       ① CPU 測速：固定小運算超過 65 毫秒（開發電腦約 20 毫秒，慢約 3 倍以上）→ 一次就降；快的電腦 14 天內不再測。
       ② 靜置取樣 3 秒：15% 以上的格慢於 33 毫秒，或平均每格超過 20 毫秒 → 記一次。
       ③ 第一次捲動取樣 2 秒：6% 以上的格慢於 33 毫秒，或有 2 格以上超過 100 毫秒 → 記一次。
       ②③ 要連續兩次載入都記到才降（核心數 ≤ 4 或記憶體 ≤ 4GB 的電腦一次就降）。降級後 7 天內維持，使用者隨時可在選單改回。 */
(function () {
  "use strict";
  var root = document.documentElement;
  var KEY = "ui-perf", AUTO = "ui-perf-auto", STRIKE = "ui-perf-strike";
  function get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function set(k, v) { try { if (v === null) { localStorage.removeItem(k); } else { localStorage.setItem(k, v); } } catch (e) { /* 存不了就只在這一頁生效 */ } }
  // 12-28：管理員沒開放「特效」設定（<html> 沒有 data-effects-menu）時，不看個人以前選過的，一律自動
  function menuOpen() { return root.hasAttribute("data-effects-menu"); }
  function mode() { var m = menuOpen() ? get(KEY) : null; return m === "full" || m === "lite" ? m : "auto"; }
  function autoLite() { var t = +get(AUTO); return t > 0 && Date.now() - t < 7 * 864e5; }
  // 管理員在「功能開關」打開省效能模式（伺服器在 <html> 加 data-perf-saver）：每一台都用精簡特效，不看個人選擇
  function saver() { return root.hasAttribute("data-perf-saver"); }
  function isLite() { var m = mode(); return saver() || m === "lite" || (m === "auto" && autoLite()); }
  function apply() {
    if (isLite()) { root.setAttribute("data-perf", "lite"); } else { root.removeAttribute("data-perf"); }
    document.dispatchEvent(new Event("perfchange"));
  }
  function markButtons() {
    var cur = mode();
    var buttons = document.querySelectorAll("[data-perf-set]");
    for (var i = 0; i < buttons.length; i++) { buttons[i].setAttribute("aria-pressed", String(buttons[i].getAttribute("data-perf-set") === cur)); }
  }
  document.addEventListener("click", function (event) {
    var b = event.target.closest && event.target.closest("[data-perf-set]");
    if (b) { window.perfGuard.setMode(b.getAttribute("data-perf-set")); }
  });
  document.addEventListener("perfchange", markButtons);
  apply();
  markButtons();
  window.perfGuard = {
    mode: mode,
    setMode: function (m) {
      set(KEY, m === "full" || m === "lite" ? m : null);
      set(AUTO, null); set(STRIKE, null);  // 改回自動時重新偵測
      apply();
    },
    // 測試與除錯用：手動餵一組畫面間隔（毫秒），走和自動偵測同一條判斷
    _verdict: function (gaps, kind) { verdict(gaps, kind || "idle"); }
  };

  function toast() {
    var box = document.createElement("div");
    box.className = "perf-toast"; box.setAttribute("role", "status");
    var text = document.createElement("span");
    text.textContent = "這台電腦比較吃力，已先關閉毛玻璃等特效。";
    box.appendChild(text);
    var undo = document.createElement("button");
    undo.type = "button"; undo.textContent = "改回全開";
    undo.addEventListener("click", function () { window.perfGuard.setMode("full"); box.remove(); });
    var close = document.createElement("button");
    close.type = "button"; close.textContent = "知道了";
    close.addEventListener("click", function () { box.remove(); });
    if (menuOpen()) { box.appendChild(undo); }
    box.appendChild(close);
    document.body.appendChild(box);
    // 12-01 使用者：報告投影時不要一直卡在畫面上，6 秒自己消失（原本 15 秒）
    window.setTimeout(function () { if (box.parentNode) { box.remove(); } }, 6000);
  }

  function degrade() {
    set(STRIKE, null); set(AUTO, String(Date.now()));
    apply(); toast();
  }
  // 記一次「吃力」；弱機器或 CPU 測速很慢的一次就降，其他情況要連續兩次載入都記到
  function strike(immediate) {
    if (mode() !== "auto" || autoLite()) { return; }
    var weak = immediate || (navigator.hardwareConcurrency && navigator.hardwareConcurrency <= 4) || (navigator.deviceMemory && navigator.deviceMemory <= 4);
    var data = {};
    try { data = JSON.parse(get(STRIKE) || "{}") || {}; } catch (e) { data = {}; }
    var n = (data.t && Date.now() - data.t < 10 * 60 * 1000 ? data.n : 0) + 1;
    if (n >= (weak ? 1 : 2)) { degrade(); } else { set(STRIKE, JSON.stringify({ n: n, t: Date.now() })); }
  }
  // kind：idle＝靜置取樣；scroll＝使用者第一次捲動時取樣（更接近實際卡頓）
  function verdict(gaps, kind) {
    if (mode() !== "auto" || autoLite()) { return; }
    if (gaps.length < (kind === "scroll" ? 40 : 60)) { return; }  // 取樣太少（分頁被降頻等）不算
    var slow = gaps.filter(function (g) { return g > 33.4; }).length / gaps.length;
    var huge = gaps.filter(function (g) { return g > 100; }).length;
    var avg = gaps.reduce(function (a, b) { return a + b; }, 0) / gaps.length;
    var bad = kind === "scroll" ? (slow >= 0.06 || huge >= 2) : (slow >= 0.15 || avg > 20);
    if (bad) { strike(false); }
  }

  // 取一段畫面間隔：ms 毫秒內每一格的時間差；分頁跑到背景就作廢
  function sample(ms, done) {
    var last = 0, gaps = [], started = 0, bad = false;
    function onHidden() { bad = true; }
    document.addEventListener("visibilitychange", onHidden);
    function tick(t) {
      if (bad || document.hidden) { document.removeEventListener("visibilitychange", onHidden); return; }
      if (!started) { started = t; }
      if (last) { gaps.push(t - last); }
      last = t;
      if (t - started < ms) { window.requestAnimationFrame(tick); return; }
      document.removeEventListener("visibilitychange", onHidden);
      done(gaps);
    }
    window.requestAnimationFrame(tick);
  }

  // CPU 測速：固定的小運算（這台開發電腦約 20 毫秒），超過 65 毫秒（約慢 3 倍）算文書電腦；結果記 14 天，快的電腦之後不再測
  var BENCH = "ui-perf-bench";
  function benchOnce() {
    var t0 = performance.now(), a = 0, i;
    for (i = 0; i < 700000; i++) { a += Math.sqrt(i) * Math.sin(i); }
    var box = document.createElement("div");
    for (i = 0; i < 300; i++) { var el = document.createElement("span"); el.textContent = i; box.appendChild(el); }
    document.body.appendChild(box); box.offsetHeight; box.remove();
    return performance.now() - t0 + (a === 0.5 ? 1 : 0);
  }
  function bench() {
    var cached = +get(BENCH);
    if (cached > 0 && Date.now() - cached < 14 * 864e5) { return; }
    var ms = benchOnce();
    if (ms > 65) { ms = Math.min(ms, benchOnce()); }  // 慢才再測一次，取較快的，避免剛好被別的程式拖到
    if (ms > 65) { strike(true); } else { set(BENCH, String(Date.now())); }
  }

  function start() {
    window.setTimeout(function () {
      if (document.hidden) { return; }
      bench();
      if (mode() !== "auto" || autoLite()) { return; }
      sample(3000, function (gaps) { verdict(gaps, "idle"); });
      var armed = true;
      window.addEventListener("scroll", function () {
        if (!armed) { return; }
        armed = false;
        sample(2000, function (gaps) { verdict(gaps, "scroll"); });
      }, { passive: true });
    }, 1500);
  }

  if (saver() || mode() !== "auto" || autoLite() || !window.requestAnimationFrame || window.matchMedia("print").matches) { return; }
  if (document.readyState === "complete") { start(); } else { window.addEventListener("load", start); }
})();
