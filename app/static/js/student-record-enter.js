// 12-02 走查（清單第 26 項）：新增活動只填名稱按 Enter，原本直接觸發第一顆「確認並儲存」，建立已確認資料。
// 改成：在單行欄位按 Enter 時，先存成草稿（按「先存成草稿」那顆），不會直接確認。中文選字中的 Enter 不受影響。
(function () {
  var form = document.getElementById("record-form");
  if (!form) return;
  form.addEventListener("keydown", function (event) {
    if (event.key !== "Enter" || event.isComposing || event.keyCode === 229) return;
    var el = event.target;
    if (!el || el.tagName !== "INPUT" || /^(button|submit|reset|checkbox|radio|file)$/i.test(el.type)) return;
    event.preventDefault();
    // 12-02 第二輪（V2-02）：編輯「已確認」的經歷時按 Enter 會存成草稿、把確認狀態退掉。編輯頁的 Enter 什麼都不做，要存就按按鈕
    if (/\/edit\/?$/.test(window.location.pathname)) return;
    var draft = form.querySelector('button[type="submit"]:not([name])');
    if (!draft) return;
    if (form.requestSubmit) form.requestSubmit(draft); else draft.click();
  });
})();
