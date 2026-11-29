/* 上傳前壓縮照片＋上傳進度條（2026-11-27 使用者：公開站上傳圖片、證照會卡頓）。
 *
 * 原因：伺服器很快，慢在檔案經過公開網址傳上來（2MB 約 2.6 秒，手機照片 4～8MB 要十幾秒），期間畫面沒有任何動靜。
 * 做法：送出含圖片或 PDF 的表單時
 *   1. 大張照片（超過 1.5MB 或長邊超過 2400 像素）先在瀏覽器縮到長邊 2400、轉成 JPEG，通常剩幾百 KB；
 *      這個解析度辨識成績單、證照仍然夠用。PDF 不動。壓了沒有變小就用原檔。
 *   2. 改用 XMLHttpRequest 送出，畫面底下顯示「上傳中 45%」，傳完顯示「處理中…」。
 *   3. 伺服器轉址就跟著轉；沒有轉址（例如格式不對要顯示錯誤頁）就用原本的表單再送一次，讓瀏覽器正常顯示那頁
 *      （不用 document.write：頁面腳本會重複執行而出錯，student-v2-drop.js 踩過）。
 * 學生的成績單、證照上傳頁已有自己的進度條（student-v2-drop.js），它會先接手，這裡只提供 window.uploadShrink 給它壓縮。
 * 不想被接手的表單加 data-plain-upload。瀏覽器太舊（沒有 FormData 或 canvas）就照原本方式送出。
 */
(function () {
  "use strict";
  var MAX_SIDE = 2400;
  var MIN_BYTES = 1.5 * 1024 * 1024;
  var QUALITY = 0.9;
  // 11-27 使用者決定「保留原檔」：伺服器要存原始照片，所以預設不壓縮，只保留進度條。要改回壓縮把這裡改成 true。
  var COMPRESS = false;
  var IMAGE = /^image\/(jpeg|png|webp)$/;

  function wanted(file) { return file && (IMAGE.test(file.type) || file.type === "application/pdf"); }

  function loadImage(file) {
    if (window.createImageBitmap) {
      return createImageBitmap(file, { imageOrientation: "from-image" }).catch(function () { return viaImg(file); });
    }
    return viaImg(file);
  }

  function viaImg(file) {
    return new Promise(function (resolve, reject) {
      var url = URL.createObjectURL(file);
      var img = new Image();
      img.onload = function () { URL.revokeObjectURL(url); resolve(img); };
      img.onerror = function () { URL.revokeObjectURL(url); reject(new Error("decode")); };
      img.src = url;
    });
  }

  function shrink(file) {
    if (!COMPRESS || !IMAGE.test(file.type)) { return Promise.resolve(file); }
    return loadImage(file).then(function (img) {
      var w = img.width, h = img.height, long = Math.max(w, h);
      if (file.size <= MIN_BYTES && long <= MAX_SIDE) { return file; }
      var scale = Math.min(1, MAX_SIDE / long);
      var canvas = document.createElement("canvas");
      canvas.width = Math.round(w * scale);
      canvas.height = Math.round(h * scale);
      var ctx = canvas.getContext("2d");
      ctx.fillStyle = "#fff";  // PNG 透明處轉 JPEG 會變黑，先鋪白底
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      return new Promise(function (resolve) {
        canvas.toBlob(function (blob) {
          if (!blob || blob.size >= file.size) { resolve(file); return; }
          var name = file.name.replace(/\.[^.]+$/, "") + ".jpg";
          resolve(new File([blob], name, { type: "image/jpeg", lastModified: Date.now() }));
        }, "image/jpeg", QUALITY);
      });
    }).catch(function () { return file; });  // 讀不出來就用原檔，交給伺服器判斷
  }

  window.uploadShrink = shrink;

  function bar() {
    var box = document.createElement("div");
    box.className = "upload-progress";
    box.setAttribute("role", "status");
    box.setAttribute("aria-live", "polite");
    box.style.cssText = "position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:9999;" +
      "width:min(420px,calc(100% - 32px));padding:12px 16px;border-radius:12px;" +
      "background:var(--card,#fff);color:var(--ink,#222);border:1px solid var(--line,#ccc);" +
      "box-shadow:0 6px 24px rgba(0,0,0,.18);font-size:.95rem";
    box.innerHTML = '<div data-up-text>準備上傳…</div>' +
      '<div style="margin-top:8px;height:8px;border-radius:4px;background:var(--line,#ddd);overflow:hidden">' +
      '<div data-up-fill style="height:100%;width:0;background:var(--accent,#2f6672);transition:width .2s"></div></div>';
    document.body.appendChild(box);
    return {
      text: function (t) { box.querySelector("[data-up-text]").textContent = t; },
      fill: function (p) { box.querySelector("[data-up-fill]").style.width = p + "%"; },
      remove: function () { box.remove(); }
    };
  }

  function kb(bytes) { return bytes >= 1048576 ? (bytes / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(bytes / 1024)) + " KB"; }

  function restore(form) {
    form.querySelectorAll("[data-busy-text]").forEach(function (button) {
      button.disabled = false;
      if (button.dataset.idleText) { button.textContent = button.dataset.idleText; }
    });
  }

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (event.defaultPrevented || !(form instanceof HTMLFormElement)) { return; }
    if ((form.method || "").toLowerCase() !== "post" || form.hasAttribute("data-plain-upload")) { return; }
    if (!window.FormData || !window.XMLHttpRequest || !window.File) { return; }
    var inputs = Array.prototype.filter.call(form.querySelectorAll('input[type="file"]'), function (input) {
      return !input.disabled && input.name && input.files && input.files.length;
    });
    var picked = [];
    inputs.forEach(function (input) { Array.prototype.forEach.call(input.files, function (f) { picked.push(f); }); });
    if (!picked.some(wanted)) { return; }

    event.preventDefault();
    var submitter = event.submitter;
    var ui = bar();
    ui.text("整理照片中…");
    var jobs = inputs.map(function (input) {
      return Promise.all(Array.prototype.map.call(input.files, shrink)).then(function (files) { return { input: input, files: files }; });
    });
    Promise.all(jobs).then(function (results) {
      var data = new FormData(form);
      var before = 0, after = 0;
      results.forEach(function (r) {
        data.delete(r.input.name);
        Array.prototype.forEach.call(r.input.files, function (f) { before += f.size; });
        r.files.forEach(function (f) { after += f.size; data.append(r.input.name, f, f.name); });
      });
      if (submitter && submitter.name && !data.has(submitter.name)) { data.append(submitter.name, submitter.value); }
      var note = after < before ? "（已壓縮 " + kb(before) + " → " + kb(after) + "）" : "（" + kb(after) + "）";
      var action = (submitter && submitter.getAttribute("formaction")) || form.action;
      var xhr = new XMLHttpRequest();
      xhr.open("POST", action);
      xhr.upload.onprogress = function (e) {
        if (!e.lengthComputable) { return; }
        var p = Math.round(e.loaded / e.total * 100);
        ui.fill(p);
        ui.text(p < 100 ? "上傳中 " + p + "% " + note : "上傳完成，處理中…");
      };
      xhr.onload = function () {
        ui.fill(100);
        var landed = xhr.responseURL || "";
        if (landed && landed.split("#")[0] !== new URL(action, location.href).href && xhr.status < 400) {
          location.assign(landed);
          return;
        }
        form.setAttribute("data-plain-upload", "");  // 再送一次時不要又被接手
        HTMLFormElement.prototype.submit.call(form);
      };
      xhr.onerror = function () {
        ui.text("上傳失敗：網路中斷或連線太慢，請再按一次。");
        restore(form);
        setTimeout(ui.remove, 6000);
      };
      xhr.send(data);
      ui.text("上傳中 0% " + note);
    });
  });
})();

/* 11-29 下載提示：base.html 另有對話在改，先由這支全站都載入的上傳進度腳本順便載入下載提示。
 * 之後若在 base.html 直接加 download-hint.js，這段可以刪；腳本本身有防止重複啟動。 */
(function () {
  if (window.__downloadHint || document.querySelector("script[data-download-hint-loader]")) return;
  var me = document.currentScript || document.querySelector("script[src*='upload-progress.js']");
  if (!me || !me.src) return;
  var s = document.createElement("script");
  s.src = me.src.replace("upload-progress.js", "download-hint.js");
  s.defer = true;
  s.setAttribute("data-download-hint-loader", "");
  document.head.appendChild(s);
})();
