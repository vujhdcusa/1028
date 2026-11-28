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

  var dialog = document.getElementById("sidebar-lock-dialog");
  if (!dialog || typeof dialog.showModal !== "function") return;
  var title = dialog.querySelector("[data-lock-title]");
  var grade = dialog.querySelector("[data-lock-grade]");
  var note = dialog.querySelector("[data-lock-note]");
  var go = dialog.querySelector("[data-lock-go]");

  document.querySelectorAll(".sidebar__link--locked").forEach(function (link) {
    link.addEventListener("click", function (event) {
      event.preventDefault();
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
