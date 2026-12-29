// 12-02 使用者：「只能輸入英文和數字的欄位都要做防呆，行事曆除外」。
// 欄位加 data-ascii="種類"（account 帳號、student-no 學號、email 信箱、email-local 信箱 @ 前面、digits 數字驗證碼、
// code 英數代碼、url 網址），這支小程式就會：
//   1. 用注音、倉頡選字時不打斷；選完字（compositionend）、離開欄位、送出前都再清一次——
//      以前只在 compositionend 清，選字到一半點別的地方（沒有 compositionend）中文就留在欄位裡。
//   2. 全形英數字（例如 １１３）自動換成半形；中文、空白等不能用的字拿掉，在欄位下方用中文說明原因。
//   3. 網址裡的中文改成網址編碼（%E4%B8…），不直接刪掉。
// 伺服器還會再檢查一次（app/services/ascii_fields.py），不能只靠這裡。
(function () {
  "use strict";
  var KEEP = {
    "account": /[^A-Za-z0-9._@\-]/g,
    "student-no": /[^0-9]/g,
    "email": /[^A-Za-z0-9._%+@\-]/g,
    "email-local": /[^A-Za-z0-9._\-]/g,
    "digits": /[^0-9]/g,
    "code": /[^A-Za-z0-9\-]/g,
    "url": /\s/g
  };
  var WHY = {
    "account": "只能打英文字母、數字和 . _ @ -（學生請填學號）；中文、空白和其他符號已拿掉。",
    "student-no": "學號只能打半形數字；中文、空白和其他符號已拿掉。",
    "email": "信箱只能打英文字母、數字和 . _ % + - @；中文、空白已拿掉。",
    "email-local": "這裡只能打英文字母、數字和 . _ -；中文、空白已拿掉。",
    "digits": "驗證碼只能打半形數字；中文、空白和其他符號已拿掉。",
    "code": "只能打英文字母和數字；中文、空白和其他符號已拿掉。",
    "url": "網址不能有空白；中文已換成網址編碼（%E4…），空白已拿掉。"
  };

  function halfWidth(text) {  // 全形英數字與符號（！～）換成半形，全形空白換成一般空白
    return text.replace(/[\uFF01-\uFF5E]/g, function (c) { return String.fromCharCode(c.charCodeAt(0) - 0xFEE0); })
      .replace(/\u3000/g, " ");
  }

  function cleaned(kind, value) {
    var text = halfWidth(value);
    if (kind === "url") {
      return text.replace(KEEP.url, "").replace(/[^\x21-\x7e]+/g, function (part) {
        try { return encodeURI(part); } catch (e) { return ""; }
      });
    }
    return text.replace(KEEP[kind] || KEEP.code, "");
  }

  function noteFor(input) {
    var id = input.getAttribute("aria-describedby");
    var existing = id && document.getElementById(id);
    if (existing && existing.hasAttribute("data-ascii-error")) return existing;
    if (input._asciiNote) return input._asciiNote;
    var note = document.createElement("p");
    note.className = "small field-error";
    note.setAttribute("role", "status");
    note.setAttribute("data-ascii-error", "");
    note.setAttribute("data-no-tip", "");
    note.hidden = true;
    var holder = input.closest("label") || input;
    holder.insertAdjacentElement("afterend", note);
    input._asciiNote = note;
    return note;
  }

  // 清一次；有字被拿掉（或網址被改寫）就顯示說明並回傳 true；只是全形換半形回傳 false
  function clean(input) {
    var kind = input.getAttribute("data-ascii");
    var before = input.value, after = cleaned(kind, before);
    if (after === before) return false;
    input.value = after;
    if (after === halfWidth(before)) return false;
    var note = noteFor(input);
    note.textContent = WHY[kind] || WHY.code;
    note.hidden = false;
    return true;
  }

  function isAscii(el) { return el && el.matches && el.matches("input[data-ascii]"); }

  document.addEventListener("input", function (event) {
    // 選字中（isComposing）不動，等選完再清，免得打斷注音、倉頡
    if (isAscii(event.target) && !event.isComposing) clean(event.target);
  });
  document.addEventListener("compositionend", function (event) {
    var input = event.target;
    if (!isAscii(input)) return;
    clean(input);
    setTimeout(function () { clean(input); }, 0);  // 有些瀏覽器在 compositionend 之後才把字放進欄位
  });
  // 選字到一半就點別處（沒有 compositionend）：離開欄位時再清
  document.addEventListener("blur", function (event) { if (isAscii(event.target)) clean(event.target); }, true);
  document.addEventListener("change", function (event) { if (isAscii(event.target)) clean(event.target); }, true);

  // 送出前最後一次：有清掉東西就先不送，讓使用者看到說明（捕獲階段，比「4 秒內不能重送」先跑）
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!(form instanceof HTMLFormElement)) return;
    var first = null;
    form.querySelectorAll("input[data-ascii]").forEach(function (input) {
      if (clean(input) && !first) first = input;
    });
    if (first) { event.preventDefault(); first.focus(); }
  }, true);

  // 伺服器擋下退回原頁時：把同一張表單其他已填的內容填回去（密碼、檔案不帶）
  var data = document.getElementById("ascii-refill");
  if (!data) return;
  var refill;
  try { refill = JSON.parse(data.textContent); } catch (e) { return; }
  document.querySelectorAll("form[method=post], form[method=POST]").forEach(function (form) {
    var action;
    try { action = new URL(form.getAttribute("action") || location.href, location.href).pathname; } catch (e) { return; }
    if (action !== refill.action) return;
    Object.keys(refill.values || {}).forEach(function (name) {
      var values = refill.values[name];
      var fields = form.querySelectorAll('[name="' + name.replace(/["\\]/g, "") + '"]');
      fields.forEach(function (field, index) {
        var type = (field.type || "").toLowerCase();
        if (type === "hidden" || type === "file" || type === "password" || type === "submit" || type === "button") return;
        if (type === "checkbox" || type === "radio") { field.checked = values.indexOf(field.value) !== -1; return; }
        if (index < values.length) field.value = values[index];
      });
    });
    (refill.bad || []).forEach(function (name) {
      var field = form.querySelector('[name="' + name.replace(/["\\]/g, "") + '"]');
      if (field) { field.setAttribute("aria-invalid", "true"); field.focus(); }
    });
  });
})();
