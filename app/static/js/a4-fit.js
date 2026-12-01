/* 自傳 A4 固定版面（2026-11-25 使用者要求）：紙張維持真的 A4（寬 210mm），換行和匯出的 Word 一樣；
   螢幕比 A4 窄時用 zoom 把整疊紙等比例縮小（不改紙寬、不重新換行）。
   每張紙的高度補滿整數頁（297mm 的倍數）。「整頁」看版面；「100%」或點進文字欄就用實際大小寫。 */
(function () {
  "use strict";
  var stage = document.querySelector("[data-a4-stage]");
  if (!stage) return;
  var seg = document.querySelector("[data-a4-zoom]");   // 切換鈕放在上方固定的編輯工具列
  function pages() { return stage.querySelector(".pv-pages"); }   // 編輯程式可能換掉整疊紙，每次重抓
  if (!pages()) return;
  var probe = document.createElement("div");
  probe.style.cssText = "position:absolute;visibility:hidden;height:297mm;width:210mm";
  document.body.appendChild(probe);
  var pageH = probe.getBoundingClientRect().height;   // 297mm 換成像素
  var pageW = probe.getBoundingClientRect().width;
  probe.remove();

  // 測試報告 T01（2026-11-25）：還沒有內容的章節（只有「尚無資料」或「請附上…」）在編輯畫面縮成一小張，
  // 不補滿整頁，免得要捲過好幾張空白 A4；放進素材或圖片後就恢復成整頁。匯出 Word 仍每章一頁。
  function isBlank(paper) {
    return !!paper.querySelector(":scope > .pv-empty, :scope > .pv-guidance, .pv-plan__paragraphs > .pv-empty")
      && !paper.querySelector("[data-material-key], [data-paper-note-text]:not([hidden]), .pv-paper-note [data-image]");
  }
  function fillPages() {
    pages().querySelectorAll(":scope > .pv-paper").forEach(function (paper) {
      paper.style.minHeight = "";
      var blank = isBlank(paper);
      paper.classList.toggle("pv-paper--brief", blank);
      if (blank || paper.classList.contains("pv-journey")) return;
      var n = Math.max(1, Math.ceil((paper.scrollHeight - 1) / pageH));
      paper.style.minHeight = (n * pageH) + "px";
    });
  }
  function layout() {
    var el = pages();
    var avail = stage.clientWidth;
    if (!avail) return;
    var style = getComputedStyle(el);
    var natural = pageW + parseFloat(style.paddingLeft) + parseFloat(style.paddingRight);
    var z = Math.min(1, avail / natural);
    var small = z < 0.999;
    if (seg) seg.hidden = !small;
    var zoom = small && stage.dataset.a4Mode !== "actual" ? z.toFixed(5) : "";
    if (el.style.zoom !== zoom) {
      var position = stage.scrollTop / (Number(el.style.zoom) || 1);
      el.style.zoom = zoom;
      stage.scrollTop = position * (Number(zoom) || 1);
    }
    stage.style.setProperty("--a4-z", zoom || "1");   // 手機紙上的按鈕、章節標題列用它換算成螢幕上的 44px
  }
  // W05：紙張區平常不自己捲（整頁一起捲）；只有「全景」時紙張區自己捲
  function stageScrolls() { return stage.scrollHeight > stage.clientHeight + 2; }
  function setMode(mode) {
    stage.dataset.a4Mode = mode;
    if (seg) seg.querySelectorAll("[data-a4-mode-set]").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.dataset.a4ModeSet === mode));
    });
    stage.scrollLeft = 0;
    layout();
  }
  if (seg) seg.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-a4-mode-set]");
    if (!btn) return;
    // 切換前記住正在看哪一張紙，切換後捲回同一張（不要跳回封面）
    var papers = Array.prototype.slice.call(pages().querySelectorAll(":scope > .pv-paper"));
    var inner = stageScrolls();
    var bar = seg.closest(".f5-top");
    var top = inner ? stage.getBoundingClientRect().top : Math.max(stage.getBoundingClientRect().top, bar ? bar.getBoundingClientRect().bottom : 0);
    var seen = papers.find(function (p) { return p.getBoundingClientRect().bottom > top; });
    setMode(btn.dataset.a4ModeSet);
    if (seen) (inner ? stage : window).scrollBy(0, seen.getBoundingClientRect().top - top);
    if (!btn.getClientRects().length) seg.querySelector('[aria-pressed="false"]').focus({preventScroll: true});
  });
  // 整頁模式字很小：點進文字欄就自動切到實際大小，並把那一欄捲到畫面中間（整頁看版面、點進去就放大寫）
  stage.addEventListener("focusin", function (e) {
    var field = e.target.closest("textarea, input, [contenteditable='true']");
    if (!field || stage.dataset.a4Mode !== "fit" || !seg || seg.hidden) return;
    setMode("actual");
    setTimeout(function () {
      field.scrollIntoView({block: "center", inline: "start"});
      stage.scrollLeft = Math.max(0, stage.scrollLeft - 12);
    }, 0);
  });
  var timer = 0;   // 用 setTimeout 不用 requestAnimationFrame：分頁在背景時 rAF 不會跑，回來時版面會是錯的
  // 12-02 夜間走查：在 A4 上打字，每按一個鍵畫面跳走約 1071px。原因是 fillPages() 先把每張紙的高度清空再補回，
  // 清空那一下文件變矮，瀏覽器把捲動位置往上夾，補回高度後也不會回來。重算前記住整頁與紙張區的捲動位置，
  // 補完頁高立刻捲回原處（同一次畫面更新內完成，看不到跳動）；縮放比例改變時的捲動仍交給 layout() 處理。
  // 頁面的 CSS 設了平滑捲動，捲回去要用 instant，否則連續打字時下一次重算會讀到動畫途中的位置，越跳越遠。
  function refit() {
    var x = window.scrollX, y = window.scrollY, stageTop = stage.scrollTop;
    fillPages();
    if (window.scrollY !== y) window.scrollTo({left: x, top: y, behavior: "instant"});
    if (stage.scrollTop !== stageTop) stage.scrollTo({top: stageTop, behavior: "instant"});
    layout();
  }
  function schedule() { clearTimeout(timer); timer = setTimeout(refit, 30); }
  var lastW = -1;
  if ("ResizeObserver" in window) new ResizeObserver(function () {
    if (stage.clientWidth !== lastW) { lastW = stage.clientWidth; schedule(); }   // 只在寬度變時重算，避免補頁高又觸發自己
  }).observe(stage);
  window.addEventListener("resize", schedule);
  stage.addEventListener("input", schedule);
  stage.addEventListener("a4:refit", schedule);   // 手機章節展開／收起後重新補頁高（js/bio-fold.js）
  // 放進或移除章節素材、圖片時（不是打字）也要重算：空章節有了內容就變回整頁
  new MutationObserver(schedule).observe(stage, {childList: true, subtree: true});
  // A4 區一開始是 hidden，打開時才量得到寬度
  var panel = document.getElementById("bio-a4-panel");
  if (panel) new MutationObserver(schedule).observe(panel, {attributes: true, attributeFilter: ["hidden"]});
  fillPages(); layout();   // 第一次直接排好，不等計時器（避免切換鈕晚一下才出現）
})();
