// 12-02 走查（清單第 23 項）：搜尋結果「問小助手」沒有獨立頁面，點了直接打開右下角的小助手視窗。
(function () {
  document.addEventListener("click", function (event) {
    var link = event.target.closest && event.target.closest('a[href$="#ask-assistant"]');
    if (!link) return;
    var toggle = document.querySelector("[data-assistant-toggle]");
    if (!toggle) return;
    event.preventDefault();
    var dialog = link.closest("dialog");
    if (dialog && dialog.open && dialog.close) dialog.close();
    if (toggle.getAttribute("aria-expanded") !== "true") toggle.click();
  });
})();
