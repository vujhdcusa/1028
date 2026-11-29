/* 實習履歷：手機、平板窄版改成單欄三步（W04，2026-11-30）
   1 勾選要放的資料（「我的資料」直接攤開，不再是右上角的浮動標籤）
   2 看預覽（紙縮成一頁頁的小圖，點一頁就進「放大編輯」；平常不能點到紙上的小格子）
   3 下載 Word（固定在底部一顆，樣式在 resume-phone.css）
   電腦版（900px 以上）完全不動：拖曳排版照舊。 */
(function () {
  "use strict";
  var form = document.querySelector("[data-resume-form]");
  if (!form) return;
  var root = document.documentElement;
  var layout = form.querySelector(".rz-layout");
  var paper = form.querySelector("[data-paper]");
  var side = form.querySelector("[data-side]");
  var toggle = side && side.querySelector("[data-side-toggle]");
  var head = form.querySelector("[data-phone-preview-head]");
  var mq = window.matchMedia("(max-width: 899px)");
  if (!layout || !paper || !side) return;

  // ---- 第 1 步：每一頁要不要放（和紙上每頁上方的勾選框同步；這裡的勾選框沒有 name，不會重複送出）----
  var list = form.querySelector("[data-phone-pages-list]");
  var NAMES = { transcript: "成績單", cert: "證照圖片", contest: "競賽", absence: "缺曠記錄" };
  if (list) {
    form.querySelectorAll("input[data-include]").forEach(function (real) {
      var key = real.getAttribute("data-include");
      var label = document.createElement("label");
      label.className = "rz-phone-pages__row";
      var proxy = document.createElement("input");
      proxy.type = "checkbox";
      proxy.checked = real.checked;
      proxy.disabled = real.disabled;
      var text = document.createElement("span");
      text.textContent = NAMES[key] || key;
      label.appendChild(proxy); label.appendChild(text);
      list.appendChild(label);
      proxy.addEventListener("change", function () {
        if (real.checked === proxy.checked) return;
        real.click();  // 用 click 讓原本的監聽（計數、上一步紀錄）照常運作
        if (real.checked !== proxy.checked) { real.checked = proxy.checked; real.dispatchEvent(new Event("change", { bubbles: true })); }
      });
      real.addEventListener("change", function () { proxy.checked = real.checked; });
    });
  }

  // ---- 窄版開關 ----
  var zoomBtn = null, zoomHome = null;
  var keepOpen = null;
  function phone() { return mq.matches && !root.classList.contains("rz-zoom-on"); }
  function apply() {
    var on = phone();
    form.classList.toggle("rz--phone", on);
    // 紙在窄版只是預覽：小格子不能點（點一頁會進放大編輯），鍵盤也不會跳進去
    if (on) paper.setAttribute("inert", ""); else paper.removeAttribute("inert");
    // 「我的資料」攤開成第 1 步；放大編輯中交還給原本的抽屜
    if (on && !side.classList.contains("is-open")) {
      side.classList.add("is-open");
      if (toggle) toggle.setAttribute("aria-expanded", "true");
    } else if (!on && keepOpen && side.classList.contains("is-open")) {
      side.classList.remove("is-open");
      if (toggle) toggle.setAttribute("aria-expanded", "false");
    }
    keepOpen = on;
    // 「放大編輯」鈕搬到第 2 步標題裡
    zoomBtn = zoomBtn || form.parentNode.querySelector("[data-rz-zoom-open]") || document.querySelector("[data-rz-zoom-open]");
    if (zoomBtn && head) {
      if (!zoomHome) zoomHome = { parent: zoomBtn.parentNode, next: zoomBtn.nextSibling };
      if (on && zoomBtn.parentNode !== head) head.appendChild(zoomBtn);
      else if (!on && zoomBtn.parentNode === head) zoomHome.parent.insertBefore(zoomBtn, zoomHome.next);
    }
  }
  // 其他程式（長按拖曳、Esc）會把抽屜收起來；窄版時再打開
  new MutationObserver(function () {
    if (phone() && !side.classList.contains("is-open")) apply();
  }).observe(side, { attributes: true, attributeFilter: ["class"] });
  new MutationObserver(apply).observe(root, { attributes: true, attributeFilter: ["class"] });
  if (mq.addEventListener) mq.addEventListener("change", apply); else mq.addListener(apply);

  // ---- 第 2 步：點預覽的一頁 → 放大編輯並捲到那一頁 ----
  layout.addEventListener("click", function (event) {
    if (!phone()) return;
    var pages = paper.querySelectorAll(".rz-page");
    var hit = null;
    for (var i = 0; i < pages.length; i++) {
      var r = pages[i].getBoundingClientRect();
      if (event.clientX >= r.left && event.clientX <= r.right && event.clientY >= r.top && event.clientY <= r.bottom) { hit = pages[i]; break; }
    }
    if (!hit || !zoomBtn) return;
    zoomBtn.click();
    window.requestAnimationFrame(function () {
      var top = hit.getBoundingClientRect().top - layout.getBoundingClientRect().top + layout.scrollTop - 64;
      layout.scrollTop = Math.max(0, top);
    });
  });

  apply();
})();
