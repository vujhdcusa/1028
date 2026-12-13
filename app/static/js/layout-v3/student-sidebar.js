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
  // 12-13 效能：數值只寫在這兩條邊上、有變才寫。原本寫在最外層 <html>，捲一下就要整頁重算樣式，捲動會頓；
  // 完全透明時整條藏起來，瀏覽器不用白算模糊（畫面一樣）。
  var edgeFrame = 0, edgeTop = document.querySelector(".v3-edge--top"), edgeBottom = document.querySelector(".v3-edge--bottom");
  function setEdge(edge, name, ratio) {
    var value = Math.min(1, Math.max(0, ratio)).toFixed(3);
    if (!edge || edge.style.getPropertyValue(name) === value) return;
    edge.style.setProperty(name, value);
    edge.style.visibility = value === "0.000" ? "hidden" : "";
  }
  function markScrolled() {
    root.classList.toggle("v3-scrolled", window.scrollY > 8);
    if (edgeFrame) return;
    edgeFrame = requestAnimationFrame(function () {
      edgeFrame = 0;
      var y = window.scrollY, left = document.documentElement.scrollHeight - window.innerHeight - y;
      setEdge(edgeTop, "--v3-edge-t", y / 60);
      setEdge(edgeBottom, "--v3-edge-b", left / 60);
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

  // 手機底部列：11-30 W07 起一直顯示，往下滑不再藏起來（蘋果分頁列規範第 25 條：分頁列固定可見，
  // 藏起來反而要多滑一次才找得到；內容底部已留出底部列高度，不會被蓋住）
  var bar = document.querySelector("[data-v3-tabbar]");
  if (bar) {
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

  // 換頁載入：頂端細進度線（11-29 使用者：原本的大卡片只在等超過 0.3 秒時出現，看起來隨機、礙眼）。
  // 規則固定：只要真的離開這一頁（beforeunload）就從左往右跑；新頁一出來就從八成跑滿再淡出。
  // 下載檔案的連結不算換頁；被別的「確定要離開嗎」擋下來時，10 秒後自己收掉。
  var bar = document.querySelector("[data-v3-progress]");
  if (bar) {
    var KEY = "v3-progress", skip = false, stuck = null;
    document.addEventListener("click", function (event) {
      var a = event.target.closest && event.target.closest("a[href]");
      skip = !!(a && (a.target || a.hasAttribute("download") || a.hasAttribute("data-journey-docx") || a.hasAttribute("data-no-loader") ||
        /\.(docx|zip|pdf|xlsx|png|jpe?g)$/i.test(a.pathname || "")));
    }, true);
    window.addEventListener("beforeunload", function () {
      if (skip) { skip = false; return; }
      bar.className = "v3-progress";
      void bar.offsetWidth;  // 先回到 0，動畫才會從頭跑
      bar.classList.add("is-going");
      try { sessionStorage.setItem(KEY, "1"); } catch (e) { /* 不記也沒關係 */ }
      clearTimeout(stuck);
      stuck = setTimeout(function () { bar.className = "v3-progress"; }, 10000);
    });
    var came = false;
    try { came = sessionStorage.getItem(KEY) === "1"; sessionStorage.removeItem(KEY); } catch (e) { came = false; }
    if (came) {
      bar.classList.add("is-arrive");
      requestAnimationFrame(function () { requestAnimationFrame(function () { bar.classList.add("is-done"); }); });
    }
    // 按上一頁從快取回來：線收乾淨
    window.addEventListener("pageshow", function (event) { if (event.persisted) bar.className = "v3-progress"; });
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
  // 11-30 W07：選單裡的「問小助手」——關掉選單、打開小助手視窗（頁面沒有小助手就不顯示這一格）
  var ask = bubbles && bubbles.querySelector("[data-v3-ask]");
  var assistantBox = document.querySelector("[data-assistant]");
  if (ask && assistantBox) {
    ask.hidden = false;
    ask.addEventListener("click", function () {
      setBubbles(false);
      assistantBox.dispatchEvent(new CustomEvent("assistant-set-open", { detail: true }));
    });
  }
  if (files && bubbles) {
    fileButtons.forEach(function (b) { b.addEventListener("click", function () { setBubbles(bubbles.hidden, b); }); });
    if (scrim) scrim.addEventListener("click", function () { setBubbles(false); });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !bubbles.hidden) { setBubbles(false); files.focus(); }
      if (bubbles.hidden || (event.key !== "ArrowDown" && event.key !== "ArrowUp" && event.key !== "ArrowRight" && event.key !== "ArrowLeft")) return;
      var items = Array.prototype.slice.call(bubbles.querySelectorAll("a, button:not([hidden])"));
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
