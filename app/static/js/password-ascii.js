/* 12-02 使用者：「這個怎麼可以打中文」——密碼欄打得進中文（按了顯示密碼後中文輸入法也能打）。
   全站所有密碼欄（登入、修改密碼、忘記密碼、管理員設定的密碼）：只留英文字母、數字和鍵盤上的符號；
   中文、全形字和空白在打字當下拿掉，欄位下面說一句為什麼。設定新密碼時伺服器也會再擋（password_policy.check）。
   中文輸入法組字中不處理，組字完成才檢查。 */
(function () {
  "use strict";
  var SELECTOR = 'input[type="password"], .password-field input, input[autocomplete="current-password"], input[autocomplete="new-password"]';
  var BAD = /[^\x21-\x7e]/g;   // 可見的半形字元以外（中文、全形、空白）
  var composing = new WeakSet();

  function note(input) {
    var id = input.getAttribute("data-password-note-id");
    var box = id && document.getElementById(id);
    if (!box) {
      id = "pw-note-" + Math.random().toString(36).slice(2, 8);
      box = document.createElement("p");
      box.id = id;
      box.className = "small field-error";
      box.setAttribute("role", "status");
      box.setAttribute("data-no-tip", "");
      box.textContent = "密碼只能用英文字母、數字和鍵盤上的符號，中文、全形字和空白已拿掉。";
      var anchor = input.closest(".password-field") || input;
      (anchor.closest("label") || anchor).insertAdjacentElement("afterend", box);
      input.setAttribute("data-password-note-id", id);
      var described = input.getAttribute("aria-describedby");
      input.setAttribute("aria-describedby", described ? described + " " + id : id);
    }
    box.hidden = false;
  }

  function clean(input) {
    var kept = input.value.replace(BAD, "");
    if (kept !== input.value) { input.value = kept; note(input); }
  }

  document.addEventListener("compositionstart", function (event) {
    if (event.target.matches && event.target.matches(SELECTOR)) composing.add(event.target);
  }, true);
  document.addEventListener("compositionend", function (event) {
    if (event.target.matches && event.target.matches(SELECTOR)) { composing.delete(event.target); clean(event.target); }
  }, true);
  document.addEventListener("input", function (event) {
    var input = event.target;
    if (input.matches && input.matches(SELECTOR) && !composing.has(input)) clean(input);
  }, true);
})();
