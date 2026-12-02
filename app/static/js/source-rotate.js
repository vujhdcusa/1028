/* 12-02 使用者：成績單、證照的 PDF 掃成橫的或倒的，確認頁也要能轉。
   按「向左轉／向右轉」→ 送到伺服器存方向（整份一起轉）→ 換上轉好的預覽圖，不重新整理頁面。
   沒有 JavaScript 時表單照常送出，伺服器轉完回到確認頁。 */
(function () {
  "use strict";
  var form = document.querySelector("form[data-source-rotate]");
  if (!form || !window.fetch) { return; }
  var status = form.querySelector("[data-source-rotate-status]");
  var again = document.querySelector("form[data-source-rotate-again]");
  var box = form.closest(".source-doc") || document;
  var busy = false;
  var clicked = null;
  // 舊版 Safari 沒有 event.submitter：記下按的是哪一顆
  form.querySelectorAll("button[name='turn']").forEach(function (button) {
    button.addEventListener("click", function () { clicked = button.value; });
  });

  function swap(url) {
    // 預覽圖、放大鏡、「在新分頁開啟」都換成轉好的版本
    box.querySelectorAll(".source-doc__image").forEach(function (button) {
      var img = button.querySelector("img");
      button.classList.add("is-turning");
      button.hidden = false;
      button.setAttribute("data-lightbox", url);
      if (img) {
        img.onload = function () { button.classList.remove("is-turning"); };
        img.src = url;
      }
    });
  }

  form.addEventListener("submit", function (event) {
    var turn = (event.submitter && event.submitter.value) || clicked;
    if (!turn) { return; }
    event.preventDefault();
    if (busy) { return; }
    busy = true;
    var body = new FormData(form);
    body.set("turn", turn);
    if (status) { status.textContent = "轉向中…"; }
    fetch(form.action, { method: "POST", body: body, credentials: "same-origin", headers: { "Accept": "application/json" } })
      .then(function (response) { return response.json().then(function (data) { return { ok: response.ok, data: data }; }); })
      .then(function (result) {
        if (!result.ok) { throw new Error(result.data.error || "轉向失敗"); }
        var data = result.data;
        swap(form.getAttribute("data-kind") === "pdf" ? data.preview_url : data.view_url);
        var link = box.querySelector("a[href*='/view']");
        if (link) { link.href = data.view_url; }
        if (status) { status.textContent = data.rotation ? "已轉 " + data.rotation + "°（順時針），已存好" : "已轉回原本的方向"; }
        if (again) { again.hidden = String(data.rotation) === again.getAttribute("data-used-rotation"); }
      })
      .catch(function (error) {
        if (status) { status.textContent = error.message || "轉向失敗，請再試一次"; }
      })
      .then(function () { busy = false; });
  });
}());
