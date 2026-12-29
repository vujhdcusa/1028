/* 12-01 使用者：「只要上傳圖片的地方，除了預覽之外，還可以裁切、調大小，也可以左轉 90 度、再左轉 90 度、翻個面。請對所有上傳圖片的功能做這些。」
   12-02 使用者：「成績單那邊能不能在上傳前就調整版面、還有裁切」→ PDF 也能在上傳前調整；一次選多張圖片也逐張調整。
   全站共用：任何 <input type="file"> 選到圖片（PNG、JPG、WebP）或 PDF 時，先跳出這個視窗：
   - 圖片：預覽、向左轉／向右轉 90 度、左右翻轉、上下翻轉、拖框裁切；套用後在瀏覽器裡換成編輯後的圖片。
   - PDF：伺服器把每一頁畫成預覽（/upload/pdf-pages，不存檔），每一頁可以分別轉向、裁切；套用後由伺服器產生調整後的 PDF
     （/upload/pdf-apply）換掉欄位裡的檔案。PDF 不提供翻面（文件翻面沒有意義）。
   - 一次選多個檔案：一個一個調整，可以按「其餘都用原圖」。
   按「套用」換成編輯後的檔案，按「用原圖」照原本的檔案；之後才交給該頁原本的程式（上傳、預覽、自動送出）。
   不處理：共用上傳框（.dropzone）裡的圖片（已有自己的轉向）——但上傳框裡的 PDF 會處理；其他格式；加了 data-no-image-edit 的欄位。 */
(function () {
  "use strict";
  var TYPES = /^image\/(png|jpeg|webp)$/;
  var dialog, canvas, stage, box, title, hint, msg, pager, pageLabel, skipAll, applyBtn, state, pending, busy = false;

  function isImage(file) { return !!file && TYPES.test(file.type); }
  function isPdf(file) { return !!file && (file.type === "application/pdf" || /\.pdf$/i.test(file.name || "")); }

  function build() {
    dialog = document.createElement("dialog");
    dialog.className = "img-edit";
    dialog.setAttribute("aria-labelledby", "img-edit-title");
    dialog.innerHTML =
      '<div class="img-edit__head"><h2 id="img-edit-title" data-ie-title>調整圖片</h2>' +
      '<p class="img-edit__hint" data-ie-hint>轉正、翻面或拖框裁切後按「套用」；不用改就按「用原圖」。</p>' +
      '<p class="img-edit__msg" data-ie-msg role="status" hidden></p></div>' +
      // 12-28 測試報告 F036：讀 PDF 要等一下，加一個轉圈；F034：不能上傳的檔案只留「重選」「不要這個檔案」
      '<style>.img-edit__msg.is-busy::before{content:"";display:inline-block;width:1em;height:1em;margin-right:.5em;vertical-align:-.15em;' +
      'border:2px solid currentColor;border-right-color:transparent;border-radius:50%;animation:img-edit-spin .8s linear infinite}' +
      '@keyframes img-edit-spin{to{transform:rotate(1turn)}}@media (prefers-reduced-motion:reduce){.img-edit__msg.is-busy::before{animation-duration:3s}}' +
      '.img-edit.is-fatal :is(.img-edit__stage,.img-edit__tools,.img-edit__pager,.img-edit__hint,.img-edit__actions:not([data-ie-fatal])),' +
      '.img-edit:not(.is-fatal) [data-ie-fatal]{display:none}</style>' +
      '<div class="img-edit__actions" data-ie-fatal><button type="button" class="button" data-ie="reselect">重選檔案</button>' +
      '<button type="button" class="button button--line" data-ie="drop">不要這個檔案</button></div>' +
      '<div class="img-edit__stage" data-ie-stage><canvas data-ie-canvas></canvas>' +
      '<div class="img-edit__box" data-ie-box tabindex="0" aria-label="裁切範圍，可以拖曳；拖四個角調整大小">' +
      '<span data-h="nw"></span><span data-h="ne"></span><span data-h="sw"></span><span data-h="se"></span></div></div>' +
      '<div class="img-edit__pager" data-ie-pager hidden>' +
      '<button type="button" class="button button--small button--line" data-ie="prev">‹ 上一頁</button>' +
      '<span data-ie-page aria-live="polite"></span>' +
      '<button type="button" class="button button--small button--line" data-ie="next">下一頁 ›</button></div>' +
      '<div class="img-edit__tools">' +
      '<button type="button" class="button button--small button--line" data-ie="left">↺ 向左轉 90°</button>' +
      '<button type="button" class="button button--small button--line" data-ie="right">↻ 向右轉 90°</button>' +
      '<button type="button" class="button button--small button--line" data-ie="flipx" data-ie-flip>⇋ 左右翻轉</button>' +
      '<button type="button" class="button button--small button--line" data-ie="flipy" data-ie-flip>⇅ 上下翻轉</button>' +
      '<button type="button" class="button button--small button--line" data-ie="reset">重設</button></div>' +
      '<div class="img-edit__actions">' +
      '<button type="button" class="button" data-ie="apply">套用</button>' +
      '<button type="button" class="button button--line" data-ie="original">用原圖</button>' +
      '<button type="button" class="button button--line" data-ie="skipall" hidden>其餘都用原圖</button></div>';
    document.body.appendChild(dialog);
    canvas = dialog.querySelector("[data-ie-canvas]");
    stage = dialog.querySelector("[data-ie-stage]");
    box = dialog.querySelector("[data-ie-box]");
    title = dialog.querySelector("[data-ie-title]");
    hint = dialog.querySelector("[data-ie-hint]");
    msg = dialog.querySelector("[data-ie-msg]");
    pager = dialog.querySelector("[data-ie-pager]");
    pageLabel = dialog.querySelector("[data-ie-page]");
    skipAll = dialog.querySelector('[data-ie="skipall"]');
    applyBtn = dialog.querySelector('[data-ie="apply"]');
    dialog.addEventListener("click", function (event) {
      var b = event.target.closest("[data-ie]");
      if (!b || busy) return;
      var act = b.getAttribute("data-ie"), page = cur();
      if (act === "apply") return finish(true);
      if (act === "original") return finish(false);
      if (act === "skipall") return skipRest();
      if (act === "reselect") return dropFile(true);
      if (act === "drop") return dropFile(false);
      if (!page) return;
      if (act === "left") { page.turn = (page.turn + 270) % 360; page.crop = full(); draw(); }
      else if (act === "right") { page.turn = (page.turn + 90) % 360; page.crop = full(); draw(); }
      else if (act === "flipx") { state.fx = !state.fx; draw(); }
      else if (act === "flipy") { state.fy = !state.fy; draw(); }
      else if (act === "reset") { page.turn = 0; state.fx = false; state.fy = false; page.crop = full(); draw(); }
      else if (act === "prev" && state.index > 0) { state.index -= 1; draw(); }
      else if (act === "next" && state.index < state.pages.length - 1) { state.index += 1; draw(); }
    });
    dialog.addEventListener("cancel", function (event) { event.preventDefault(); if (busy) return; if (dialog.classList.contains("is-fatal")) dropFile(false); else finish(false); });
    dragCrop();
  }

  function full() { return { x: 0, y: 0, w: 1, h: 1 }; }
  // 目前顯示的那一頁（圖片只有一頁）：{img, turn, crop}
  function cur() { return state && state.pages ? state.pages[state.index] : null; }

  function say(text, loading) { msg.textContent = text || ""; msg.hidden = !text; msg.classList.toggle("is-busy", !!loading); }

  // 12-28 R-01：伺服器回的不是 JSON（例如檔案太大時回的是整頁 HTML）→ 給一句白話，不把瀏覽器的英文錯誤印給使用者
  var UNREADABLE = "這個檔案讀不出來，請換一個檔案，或按「用原圖」照原檔上傳。";
  function plain(text) { var error = new Error(text); error.plain = true; return error; }
  function readJson(response) {
    return response.json().catch(function () {
      throw plain(response.status === 413 ? "這個檔案太大，超過上限。請按「用原圖」關掉這個視窗，再換一個小一點的檔案。" : UNREADABLE);
    });
  }

  // 把轉向、翻面後的整頁畫到一張畫布上（輸出也用同一個函式）
  function render(target, scale, page) {
    var img = page.img, side = page.turn % 180 !== 0;
    var w = Math.round((side ? img.naturalHeight : img.naturalWidth) * scale);
    var h = Math.round((side ? img.naturalWidth : img.naturalHeight) * scale);
    target.width = w; target.height = h;
    var c = target.getContext("2d");
    c.save();
    c.translate(w / 2, h / 2);
    c.scale(state.fx ? -1 : 1, state.fy ? -1 : 1);   // 先翻面再轉：「左右翻轉」永遠是看到的畫面左右對調
    c.rotate(page.turn * Math.PI / 180);
    c.drawImage(img, -img.naturalWidth * scale / 2, -img.naturalHeight * scale / 2, img.naturalWidth * scale, img.naturalHeight * scale);
    c.restore();
  }

  function draw() {
    var page = cur();
    if (!page) return;
    var img = page.img, side = page.turn % 180 !== 0;
    var natW = side ? img.naturalHeight : img.naturalWidth, natH = side ? img.naturalWidth : img.naturalHeight;
    var maxW = Math.min(stage.clientWidth || 640, 900), maxH = Math.min(window.innerHeight * 0.55, 640);
    var scale = Math.min(1, maxW / natW, maxH / natH);
    render(canvas, scale, page);
    box.hidden = false;
    placeBox();
    var many = state.pages.length > 1;
    pager.hidden = !many;
    if (many) {
      pageLabel.textContent = "第 " + (state.index + 1) + "／" + state.pages.length + " 頁";
      pager.querySelector('[data-ie="prev"]').disabled = state.index === 0;
      pager.querySelector('[data-ie="next"]').disabled = state.index === state.pages.length - 1;
    }
  }

  function placeBox() {
    var c = cur().crop;
    box.style.left = (canvas.offsetLeft + c.x * canvas.width) + "px";
    box.style.top = (canvas.offsetTop + c.y * canvas.height) + "px";
    box.style.width = (c.w * canvas.width) + "px";
    box.style.height = (c.h * canvas.height) + "px";
  }

  function dragCrop() {
    var start = null;
    box.addEventListener("pointerdown", function (event) {
      if (!cur()) return;
      event.preventDefault();
      box.setPointerCapture(event.pointerId);
      start = { x: event.clientX, y: event.clientY, h: event.target.getAttribute("data-h"), c: Object.assign({}, cur().crop) };
    });
    box.addEventListener("pointermove", function (event) {
      if (!start || !cur()) return;
      var dx = (event.clientX - start.x) / canvas.width, dy = (event.clientY - start.y) / canvas.height;
      var c = Object.assign({}, start.c), min = 0.05;
      if (!start.h) { c.x += dx; c.y += dy; }
      else {
        if (start.h.indexOf("w") >= 0) { c.x += dx; c.w -= dx; }
        if (start.h.indexOf("e") >= 0) { c.w += dx; }
        if (start.h.indexOf("n") >= 0) { c.y += dy; c.h -= dy; }
        if (start.h.indexOf("s") >= 0) { c.h += dy; }
      }
      c.w = Math.max(min, Math.min(c.w, 1)); c.h = Math.max(min, Math.min(c.h, 1));
      c.x = Math.max(0, Math.min(c.x, 1 - c.w)); c.y = Math.max(0, Math.min(c.y, 1 - c.h));
      cur().crop = c; placeBox();
    });
    var end = function () { start = null; };
    box.addEventListener("pointerup", end);
    box.addEventListener("pointercancel", end);
    // 鍵盤：方向鍵移動、Shift＋方向鍵調大小
    box.addEventListener("keydown", function (event) {
      var k = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
      if (!k || !cur()) return;
      event.preventDefault();
      var c = cur().crop, step = 0.02;
      if (event.shiftKey) { c.w = Math.max(0.05, Math.min(1 - c.x, c.w + k[0] * step)); c.h = Math.max(0.05, Math.min(1 - c.y, c.h + k[1] * step)); }
      else { c.x = Math.max(0, Math.min(1 - c.w, c.x + k[0] * step)); c.y = Math.max(0, Math.min(1 - c.h, c.y + k[1] * step)); }
      placeBox();
    });
  }

  function pageChanged(page) {
    var c = page.crop;
    return page.turn || c.x > 0.001 || c.y > 0.001 || c.w < 0.999 || c.h < 0.999;
  }
  function changed() { return state.fx || state.fy || state.pages.some(pageChanged); }

  function token(input) {
    var field = (input.form && input.form.querySelector("[name=csrf_token]")) || document.querySelector("[name=csrf_token]");
    return field ? field.value : "";
  }

  function post(url, file, extra, input) {
    var data = new FormData();
    data.append("file", file, file.name);
    data.append("csrf_token", token(input));
    Object.keys(extra || {}).forEach(function (key) { data.append(key, extra[key]); });
    return fetch(url, { method: "POST", body: data, credentials: "same-origin", headers: { "X-CSRFToken": token(input) } });
  }

  // ---------- 一次一個檔案的流程 ----------
  function openNext() {
    var job = pending;
    if (job.i >= job.files.length) return done();
    var file = job.files[job.i];
    if (!isPdf(file) && (!isImage(file) || job.inDropzone)) { job.out.push(file); job.i += 1; return openNext(); }
    var count = job.files.length > 1 ? "（第 " + (job.i + 1) + "／" + job.files.length + " 個檔案）" : "";
    dialog.classList.remove("is-fatal");
    title.textContent = (isPdf(file) ? "調整 PDF" : "調整圖片") + count;
    skipAll.hidden = job.files.length - job.i <= 1;
    dialog.querySelectorAll("[data-ie-flip]").forEach(function (b) { b.hidden = isPdf(file); });
    say("");
    if (!dialog.open) dialog.showModal();
    if (isImage(file)) return openImage(file);
    return openPdf(file);
  }

  function openImage(file) {
    hint.textContent = "轉正、翻面或拖框裁切後按「套用」；不用改就按「用原圖」。";
    var url = URL.createObjectURL(file), img = new Image();
    img.onload = function () {
      state = { kind: "image", url: url, fx: false, fy: false, index: 0, pages: [{ img: img, turn: 0, crop: full() }] };
      draw();
    };
    img.onerror = function () { URL.revokeObjectURL(url); state = null; keepOriginal(); };
    img.src = url;
  }

  function openPdf(file) {
    hint.textContent = "每一頁可以分別轉向、拖框裁切（PDF 不能翻面）；改好按「套用」，不用改就按「用原圖」。";
    state = null; box.hidden = true; pager.hidden = true;
    canvas.width = 0; canvas.height = 0;
    busy = true; applyBtn.disabled = true;
    say("正在讀取 PDF 的每一頁…", true);
    post("/upload/pdf-pages", file, null, pending.input).then(function (response) {
      return readJson(response).then(function (body) { return { ok: response.ok, body: body || {} }; });
    }).then(function (result) {
      if (!result.ok || !result.body.pages || !result.body.pages.length) {
        var problem = plain((result.body && result.body.error) || "讀不到這份 PDF。");
        problem.fatal = !!(result.body && result.body.fatal);
        throw problem;
      }
      return Promise.all(result.body.pages.map(function (page) {
        return new Promise(function (resolve, reject) {
          var img = new Image();
          img.onload = function () { resolve({ img: img, turn: 0, crop: full() }); };
          img.onerror = reject;
          img.src = page.src;
        });
      }));
    }).then(function (pages) {
      busy = false; applyBtn.disabled = false; say("");
      state = { kind: "pdf", fx: false, fy: false, index: 0, pages: pages };
      draw();
    }).catch(function (error) {
      busy = false; applyBtn.disabled = true;
      // 12-28 測試報告 F034：空檔、內容不是 PDF 的，上傳也會被擋 → 直接說明並請他重選，不提供「用原圖」
      if (error && error.fatal) { title.textContent = "這個檔案不能上傳"; dialog.classList.add("is-fatal"); say(error.message); return; }
      file.previewFailed = true;
      // 不能在上傳前調整：照原檔上傳（確認頁仍可轉向），說清楚原因
      // 只顯示我們自己寫的白話（error.plain）；其他錯誤（連線中斷、預覽圖載不出來）一律用固定的一句
      say(error && error.plain ? (/用原圖/.test(error.message) ? error.message : error.message + "這份會照原檔上傳；上傳後在確認頁還可以轉向。請按「用原圖」繼續。") : UNREADABLE);
    });
  }

  function keepOriginal() { var job = pending; job.out.push(job.files[job.i]); job.i += 1; cleanup(); openNext(); }

  function finish(apply) {
    var job = pending;
    if (!job) return;
    var file = job.files[job.i];
    if (!apply || !state || !changed()) return keepOriginal();
    if (state.kind === "pdf") {
      busy = true; applyBtn.disabled = true; say("正在產生調整後的 PDF…", true);
      var edits = state.pages.map(function (page) { return { turn: page.turn, crop: page.crop }; });
      post("/upload/pdf-apply", file, { edits: JSON.stringify(edits) }, job.input).then(function (response) {
        if (!response.ok) return readJson(response).then(function (body) { throw plain((body && body.error) || "產生失敗"); });
        return response.blob();
      }).then(function (blob) {
        busy = false; applyBtn.disabled = false;
        if (pending !== job) return;
        job.out.push(new File([blob], file.name, { type: "application/pdf", lastModified: Date.now() }));
        job.i += 1; cleanup(); openNext();
      }).catch(function (error) {
        busy = false; applyBtn.disabled = false;
        say(error && error.plain ? (/用原圖/.test(error.message) ? error.message : error.message + "：可以再按一次「套用」，或按「用原圖」照原檔上傳。") : UNREADABLE);
      });
      return;
    }
    var page = state.pages[0], whole = document.createElement("canvas");
    render(whole, 1, page);
    var c = page.crop, out = document.createElement("canvas");
    out.width = Math.max(1, Math.round(c.w * whole.width)); out.height = Math.max(1, Math.round(c.h * whole.height));
    out.getContext("2d").drawImage(whole, Math.round(c.x * whole.width), Math.round(c.y * whole.height), out.width, out.height, 0, 0, out.width, out.height);
    var type = file.type === "image/jpeg" ? "image/jpeg" : file.type;
    busy = true;   // 產生新圖是非同步的：期間按鈕不動，避免「其餘都用原圖」和這張搶著放結果
    out.toBlob(function (blob) {
      busy = false;
      if (pending !== job) return;
      job.out.push(blob ? new File([blob], file.name, { type: type, lastModified: Date.now() }) : file);
      job.i += 1; cleanup(); openNext();
    }, type, 0.92);
  }

  // 不能上傳的檔案：拿掉它，繼續下一個；again＝回去重新選檔
  function dropFile(again) {
    var job = pending, input = job.input;
    if (again) { job.i = job.files.length; job.out = []; } else job.i += 1;
    cleanup(); openNext();
    if (again) input.click();
  }

  function skipRest() {
    var job = pending;
    job.out = job.out.concat(job.files.slice(job.i));
    job.i = job.files.length;
    cleanup(); done();
  }

  function done() {
    var job = pending; pending = null;
    if (dialog.open) dialog.close();
    if (job) pass(job.input, job.out);
  }

  function cleanup() { if (state && state.url) URL.revokeObjectURL(state.url); state = null; }

  // 把（編輯後的）檔案放回欄位，再發一次 change，讓這一頁原本的程式接手
  function pass(input, files) {
    try {
      var dt = new DataTransfer();
      files.forEach(function (file) { dt.items.add(file); });
      input.files = dt.files;
    } catch (e) { /* 舊瀏覽器換不了檔案：照原檔 */ }
    input.__imageEditPass = true;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
    input.__imageEditPass = false;
  }

  document.addEventListener("change", function (event) {
    var input = event.target;
    if (!input || input.tagName !== "INPUT" || input.type !== "file") return;
    if (input.__imageEditPass || input.hasAttribute("data-no-image-edit") || typeof HTMLDialogElement === "undefined") return;
    var files = Array.prototype.slice.call(input.files || []);
    if (!files.length) return;
    var inDropzone = !!input.closest(".dropzone");
    // 上傳框的圖片有自己的轉向工具：只接手 PDF；其他欄位圖片和 PDF 都接手
    var wanted = files.filter(function (file) { return isPdf(file) || (!inDropzone && isImage(file)); });
    if (!wanted.length) return;
    // 12-28 R-01：超過這個上傳框的上限（data-max-bytes）就不開調整視窗，讓上傳框自己的「超過上限」提示在選檔當下出現
    var zone = input.closest(".dropzone"), limit = zone ? Number(zone.getAttribute("data-max-bytes")) : 0;
    if (limit && files.some(function (file) { return file.size > limit; })) return;
    event.stopImmediatePropagation();
    if (!dialog) build();
    if (pending) skipRest();
    pending = { input: input, files: files, i: 0, out: [], inDropzone: inDropzone };
    openNext();
  }, true);

  window.addEventListener("resize", function () { if (state && dialog && dialog.open) draw(); });
})();
