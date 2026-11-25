/* 沒登入的公開頁（首頁、公開公告）頂端列「Aa」外觀設定（2026-11-25 使用者要求）：
   字體大小、深淺色、玻璃效果。和登入後帳號選單用同一組 localStorage（ui-fs、ui-theme、ui-glass-v），登入後會沿用。
   只存在這台瀏覽器；存不了（私密視窗）也照常顯示。 */
(function () {
  "use strict";
  var box = document.querySelector("[data-pub-prefs]");
  if (!box) return;
  var root = document.documentElement;
  var btn = box.querySelector("[data-pub-prefs-toggle]");
  var panel = box.querySelector(".pub-prefs__panel");
  var fs = box.querySelector("[data-pub-fs]"), fsOut = box.querySelector("[data-pub-fs-out]");
  var glass = box.querySelector("[data-pub-glass]"), glassOut = box.querySelector("[data-pub-glass-out]");
  var mq = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;

  function get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* 存不了沒關係 */ } }

  function applyTheme() {
    var t = get("ui-theme") || "auto";
    root.setAttribute("data-pub-theme", t === "auto" ? (mq && mq.matches ? "dark" : "light") : t);
    box.querySelectorAll("[data-pub-theme]").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.pubTheme === t)); });
  }
  function applySize() {
    var v = parseFloat(get("ui-fs"));
    if (v >= 14 && v <= 24) { root.style.fontSize = v + "px"; } else { root.style.removeProperty("font-size"); v = 16; }
    fs.value = v; fsOut.textContent = v === 16 ? "標準" : v + "px";
  }
  function applyGlass() {
    var g = get("ui-glass-v"); var v = g === null ? 40 : +g;
    root.style.setProperty("--pub-glass", (0.25 + 0.75 * v / 100).toFixed(2));
    glass.value = v; glassOut.textContent = v <= 15 ? "清透" : v >= 100 ? "不透明" : v >= 70 ? "霧面" : "標準";
  }
  applyTheme(); applySize(); applyGlass();
  if (mq && mq.addEventListener) mq.addEventListener("change", applyTheme);

  function open(on) {
    panel.hidden = !on;
    btn.setAttribute("aria-expanded", String(on));
  }
  btn.addEventListener("click", function () { open(panel.hidden); });
  document.addEventListener("click", function (e) { if (!box.contains(e.target)) open(false); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !panel.hidden) { open(false); btn.focus(); } });
  fs.addEventListener("input", function () { set("ui-fs", fs.value); applySize(); });
  glass.addEventListener("input", function () { set("ui-glass-v", glass.value); applyGlass(); });
  box.querySelectorAll("[data-pub-theme]").forEach(function (b) {
    b.addEventListener("click", function () { set("ui-theme", b.dataset.pubTheme); applyTheme(); });
  });
})();
