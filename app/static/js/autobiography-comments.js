// 自傳段落註解：送出註解、回覆或標記時會離開頁面；自傳文字還沒儲存就先提醒（組員 46531f2）。
(function () {
  // 12-03 使用者：「沒辦法送出註解」。導師頁同一段的註解框有兩份（紙面上段落下方一份、右側「新增註解到段落」一份），
  // 兩份都掛在同一個表單。紙面那份在「建議」模式是藏起來的，卻設成必填，瀏覽器發現它是空的就悄悄擋下送出、也不顯示原因。
  // 改成：不靠瀏覽器的必填檢查；送出時只送「有填字」的那一份，兩份都沒填才提醒。
  function textFields(form) {
    return Array.prototype.filter.call(form.elements, function (field) {
      return field.tagName === "TEXTAREA" && field.name === "text";
    });
  }
  function visible(field) { return field.getClientRects().length > 0; }
  document.querySelectorAll("[data-comment-form]").forEach(function (form) {
    textFields(form).forEach(function (field) {
      field.required = false;
      field.addEventListener("input", function () { field.setCustomValidity(""); });
    });
    form.addEventListener("submit", function (event) {
      var fields = textFields(form);
      if (!fields.length) return;
      var filled = fields.filter(function (field) { return field.value.trim(); });
      if (!filled.length) {
        event.preventDefault();
        var target = fields.filter(visible)[0] || fields[0];
        target.setCustomValidity("請先輸入註解內容。");
        target.reportValidity();
        return;
      }
      // 只送第一份有填字的；其他份先停用（停用的欄位不會送出），送出被別的檢查擋下時再恢復
      var keep = filled.filter(visible)[0] || filled[0];
      fields.forEach(function (field) { if (field !== keep) field.disabled = true; });
      window.setTimeout(function () {
        if (event.defaultPrevented) fields.forEach(function (field) { field.disabled = false; });
      }, 0);
    });
  });

  var draft = document.querySelector("[data-draft-form]");
  if (!draft) return;
  function changed() {
    return Array.prototype.some.call(
      document.querySelectorAll('textarea[name^="paragraph_"], textarea[name^="comment_"]'),
      function (field) { return field.value !== field.defaultValue; }
    );
  }
  document.querySelectorAll("[data-comment-form]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (changed() && !window.confirm("自傳文字還沒儲存。現在送出會重新整理頁面，剛才改的字會不見。\n\n要先儲存自傳，請按「取消」；仍要送出請按「確定」。")) {
        event.preventDefault();
      }
    });
  });
})();
