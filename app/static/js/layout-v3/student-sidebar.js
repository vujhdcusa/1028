/* 新版版面（2026-11-28）：學生左側欄的兩個小功能。側欄的開合、記住狀態由 js/staff-shell.js 處理。
   1. 按「/」直接跳到側欄最上面的搜尋框（正在打字時不搶）。
   2. 還沒到年級的項目（企業實習、實習履歷、實務專題）：點了先跳出說明與快速連結，不直接進頁面。 */
(function () {
  "use strict";

  var search = document.querySelector("[data-sidebar-search]");
  document.addEventListener("keydown", function (event) {
    if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey || !search) return;
    var target = event.target;
    if (target && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName))) return;
    event.preventDefault();
    if (document.documentElement.getAttribute("data-sidebar") === "collapsed") {
      var expand = document.querySelector("[data-sidebar-collapse]");
      if (expand) expand.click();
    }
    search.focus();
  });

  // 電腦版頂端列：往下捲才出現毛玻璃底
  var root = document.documentElement;
  function markScrolled() { root.classList.toggle("v3-scrolled", window.scrollY > 8); }
  markScrolled();
  window.addEventListener("scroll", markScrolled, { passive: true });

  // 實習履歷的 A4 紙：側欄占掉寬度（或被拉寬）時，整疊紙等比例縮小，不改紙寬與換行（和自傳的 a4-fit.js 同一個做法）
  var paper = document.querySelector(".rz-paper");
  if (paper) {
    var probe = document.createElement("div");
    probe.style.cssText = "position:absolute;visibility:hidden;width:210mm;height:1px";
    document.body.appendChild(probe);
    var pageW = probe.getBoundingClientRect().width + 2;
    probe.remove();
    var fitPaper = function () {
      paper.style.zoom = "";
      var avail = paper.clientWidth;
      if (!avail) return;
      var z = Math.min(1, avail / pageW);
      paper.style.zoom = z < 0.999 ? z.toFixed(4) : "";
    };
    fitPaper();
    if (window.ResizeObserver) new ResizeObserver(fitPaper).observe(paper.parentElement);
    else window.addEventListener("resize", fitPaper);
  }

  // 全部展開／全部收合：一顆鈕來回切換。有任何一組是收起來的就先「全部展開」，否則「全部收合」
  var foldBtn = document.querySelector("[data-groups-toggle]");
  if (foldBtn) {
    var titles = function () { return Array.prototype.slice.call(document.querySelectorAll("#staff-sidebar .sidebar__group-title")); };
    var syncFold = function () {
      var anyClosed = titles().some(function (t) { return t.getAttribute("aria-expanded") !== "true"; });
      var label = anyClosed ? "全部展開" : "全部收合";
      foldBtn.setAttribute("aria-label", label);
      foldBtn.setAttribute("title", label);
      foldBtn.querySelector('[data-fold-icon="open"]').hidden = !anyClosed;
      foldBtn.querySelector('[data-fold-icon="close"]').hidden = anyClosed;
    };
    foldBtn.addEventListener("click", function () {
      var want = titles().some(function (t) { return t.getAttribute("aria-expanded") !== "true"; }) ? "true" : "false";
      titles().forEach(function (t) { if (t.getAttribute("aria-expanded") !== want) t.click(); });
      syncFold();
    });
    titles().forEach(function (t) { t.addEventListener("click", function () { setTimeout(syncFold, 0); }); });
    setTimeout(syncFold, 0);
  }

  // 手機底部列：往下滑藏起來、往上滑就回來（中間「我的檔案」鈕一直在）
  var bar = document.querySelector("[data-v3-tabbar]");
  if (bar) {
    var lastY = window.scrollY;
    window.addEventListener("scroll", function () {
      var y = window.scrollY;
      if (Math.abs(y - lastY) < 8) return;
      bar.classList.toggle("is-hidden", y > lastY && y > 80);
      lastY = y;
    }, { passive: true });
    // 長按跳出名稱（只有圖示，怕看不懂）
    bar.querySelectorAll("[data-v3-label]").forEach(function (tab) {
      var timer = null;
      tab.addEventListener("touchstart", function () { timer = setTimeout(function () { tab.classList.add("is-peek"); }, 450); }, { passive: true });
      ["touchend", "touchcancel", "touchmove"].forEach(function (name) {
        tab.addEventListener(name, function () { clearTimeout(timer); setTimeout(function () { tab.classList.remove("is-peek"); }, 600); }, { passive: true });
      });
    });
  }

  // 「我的檔案」泡泡選單
  var files = document.querySelector("[data-v3-files]");
  var bubbles = document.querySelector("[data-v3-bubbles]");
  var scrim = document.querySelector("[data-v3-bubbles-scrim]");
  function setBubbles(open) {
    if (!files || !bubbles) return;
    bubbles.hidden = !open;
    if (scrim) scrim.hidden = !open;
    files.setAttribute("aria-expanded", String(open));
    if (open) { var first = bubbles.querySelector("a"); if (first) first.focus(); }
  }
  if (files && bubbles) {
    files.addEventListener("click", function () { setBubbles(bubbles.hidden); });
    if (scrim) scrim.addEventListener("click", function () { setBubbles(false); });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !bubbles.hidden) { setBubbles(false); files.focus(); }
      if (bubbles.hidden || (event.key !== "ArrowDown" && event.key !== "ArrowUp" && event.key !== "ArrowRight" && event.key !== "ArrowLeft")) return;
      var items = Array.prototype.slice.call(bubbles.querySelectorAll("a"));
      var at = items.indexOf(document.activeElement);
      var step = (event.key === "ArrowDown" || event.key === "ArrowRight") ? 1 : -1;
      items[(at + step + items.length) % items.length].focus();
      event.preventDefault();
    });
  }

  var dialog = document.getElementById("sidebar-lock-dialog");
  if (!dialog || typeof dialog.showModal !== "function") return;
  var title = dialog.querySelector("[data-lock-title]");
  var grade = dialog.querySelector("[data-lock-grade]");
  var note = dialog.querySelector("[data-lock-note]");
  var go = dialog.querySelector("[data-lock-go]");

  document.querySelectorAll(".sidebar__link--locked, .v3-bubble.is-locked").forEach(function (link) {
    link.addEventListener("click", function (event) {
      event.preventDefault();
      setBubbles(false);
      title.textContent = link.getAttribute("data-lock-title");
      grade.textContent = link.getAttribute("data-lock-grade");
      note.textContent = link.getAttribute("data-lock-note");
      go.setAttribute("href", link.getAttribute("href"));
      dialog.showModal();
    });
  });

  dialog.querySelector("[data-lock-close]").addEventListener("click", function () { dialog.close(); });
  dialog.addEventListener("click", function (event) { if (event.target === dialog) dialog.close(); });

  // 問小助手：關掉說明、打開小助手，並把問題先填好（學生自己按送出）
  var ask = dialog.querySelector("[data-lock-ask]");
  if (ask) {
    ask.addEventListener("click", function () {
      dialog.close();
      var toggle = document.querySelector("[data-assistant-toggle]");
      var input = document.getElementById("assistant-input");
      if (!toggle || !input) return;
      if (toggle.getAttribute("aria-expanded") !== "true") toggle.click();
      input.value = "請介紹資管科的企業實習和實務專題：幾年級開始、要準備什麼？";
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.focus();
    });
  }
})();
