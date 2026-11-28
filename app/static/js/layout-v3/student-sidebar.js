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
  // 11-29：上下邊緣的漸變模糊跟著捲動淡入淡出（頂端：捲 0～60px 由淡到滿；底部：離底 60px 內慢慢消失）
  var edgeFrame = 0;
  function markScrolled() {
    root.classList.toggle("v3-scrolled", window.scrollY > 8);
    if (edgeFrame) return;
    edgeFrame = requestAnimationFrame(function () {
      edgeFrame = 0;
      var y = window.scrollY, left = document.documentElement.scrollHeight - window.innerHeight - y;
      root.style.setProperty("--v3-edge-t", Math.min(1, Math.max(0, y / 60)).toFixed(3));
      root.style.setProperty("--v3-edge-b", Math.min(1, Math.max(0, left / 60)).toFixed(3));
    });
  }
  window.addEventListener("resize", markScrolled, { passive: true });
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
      if (root.classList.contains("rz-zoom-on")) return;  // 放大編輯中由 resume-zoom.js 控制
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
      root.classList.toggle("v3-bar-off", bar.classList.contains("is-hidden"));  // 11-29：底部列收起時，下緣模糊一起淡掉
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


  // ======== 動畫（11-28 第四輪） ========
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // 底部列：亮起的白底從上一頁那格滑過來（記住上一頁是哪一格，只存在這次瀏覽）
  var ind = document.querySelector("[data-v3-ind]");
  if (ind && bar) {
    var tabsAll = Array.prototype.slice.call(bar.querySelectorAll(".v3-tab"));
    var on = bar.querySelector(".v3-tab.is-on");
    var placeAt = function (tab) {
      var b = bar.getBoundingClientRect(), r = tab.getBoundingClientRect();
      ind.style.width = r.width + "px";
      ind.style.transform = "translateX(" + (r.left - b.left) + "px)";
    };
    if (on) {
      var prev = null;
      try { prev = sessionStorage.getItem("v3-tab"); } catch (e) {}
      var from = prev !== null ? tabsAll[+prev] : null;
      if (from && from !== on && !reduce) {
        ind.style.transition = "none";
        placeAt(from);
        ind.getBoundingClientRect();  // 先畫在上一格，再滑過去
        ind.style.transition = "";
        requestAnimationFrame(function () { placeAt(on); });
      } else {
        placeAt(on);
      }
      try { sessionStorage.setItem("v3-tab", String(tabsAll.indexOf(on))); } catch (e) {}
      window.addEventListener("resize", function () { placeAt(on); });
    } else {
      ind.style.display = "none";
    }
  }

  // 11-29：「我的檔案」淺藍光跟著滑鼠移動（寫進 --mx、--my，CSS 用來畫光的位置）
  document.querySelectorAll(".v3-files").forEach(function (btn) {
    btn.addEventListener("pointermove", function (event) {
      var r = btn.getBoundingClientRect();
      btn.style.setProperty("--mx", ((event.clientX - r.left) / r.width * 100).toFixed(1) + "%");
      btn.style.setProperty("--my", ((event.clientY - r.top) / r.height * 100).toFixed(1) + "%");
    });
  });

  // 換頁載入：點連結後 0.3 秒新頁還沒出現，才蓋上五年路線（11-28 設計：不能拖慢操作）
  var loader = document.querySelector("[data-v3-loader]");
  if (loader) {
    var timer = null;
    var hide = function () { clearTimeout(timer); loader.hidden = true; };
    // 11-29 修正：點了只開視窗、不換頁的連結（例如首頁桌面的紙卡）也跳出「資料載入中」。
    // 原因：這裡在捕獲階段先判斷，頁面自己的程式還沒來得及取消換頁。
    // 改成 0.3 秒到時再確認兩件事：點擊沒被頁面取消，而且瀏覽器真的開始換頁（beforeunload 有發生）。
    var leaving = false;
    window.addEventListener("beforeunload", function () { leaving = true; });
    document.addEventListener("click", function (event) {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      var a = event.target.closest && event.target.closest("a[href]");
      if (!a || a.target || a.hasAttribute("download") || a.hasAttribute("data-journey-docx") || a.hasAttribute("data-no-loader")) return;
      var url;
      try { url = new URL(a.href, location.href); } catch (e) { return; }
      if (url.origin !== location.origin || /\.(docx|zip|pdf|xlsx|png|jpe?g)$/i.test(url.pathname)) return;
      if (url.pathname === location.pathname && url.search === location.search) return;  // 同一頁、只換錨點
      clearTimeout(timer);
      leaving = false;
      timer = setTimeout(function () {
        if (event.defaultPrevented || !leaving) return;
        // 每次重新播：先拿掉再放回，動畫才會從頭開始
        var clone = loader.cloneNode(true);
        clone.hidden = false;
        loader.parentNode.replaceChild(clone, loader);
        loader = clone;
        setTimeout(hide, 12000);
      }, 300);
    }, true);
    window.addEventListener("pageshow", hide);
    window.addEventListener("pagehide", function () { clearTimeout(timer); });
    // 使用者按 Esc 或停止載入：收掉動畫；最久 12 秒也一定收掉，不會一直蓋著畫面
    document.addEventListener("keydown", function (event) { if (event.key === "Escape") hide(); });
    document.addEventListener("click", function (event) { if (!loader.hidden && event.target.closest("[data-v3-loader]")) hide(); });
    setTimeout(hide, 0);
  }

  // 「我的檔案」泡泡選單
  // 開關鈕：手機是底部列中間的資料夾，電腦是右下角的「我的檔案」（同一顆，樣式隨寬度改變）
  var fileButtons = Array.prototype.slice.call(document.querySelectorAll("[data-v3-files]"));
  var files = fileButtons[0] || null;
  var bubbles = document.querySelector("[data-v3-bubbles]");
  var scrim = document.querySelector("[data-v3-bubbles-scrim]");
  function setBubbles(open, from) {
    if (!files || !bubbles) return;
    if (from) files = from;
    bubbles.hidden = !open;
    if (scrim) scrim.hidden = !open;
    document.documentElement.classList.toggle("v3-fog", open);  // 背景內容蓋霧、字微糊
    fileButtons.forEach(function (b) { b.setAttribute("aria-expanded", String(open && b === files)); });
    if (open) { var first = bubbles.querySelector("a"); if (first) first.focus(); }
  }
  if (files && bubbles) {
    fileButtons.forEach(function (b) { b.addEventListener("click", function () { setBubbles(bubbles.hidden, b); }); });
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
