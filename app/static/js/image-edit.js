/* 12-01 使用者：「只要上傳圖片的地方，除了預覽之外，還可以裁切、調大小，也可以左轉 90 度、再左轉 90 度、翻個面。請對所有上傳圖片的功能做這些。」
   全站共用：任何 <input type="file"> 選到「一張」圖片（PNG、JPG、WebP）時，先跳出這個視窗：
   預覽、向左轉／向右轉 90 度（可以一直轉）、左右翻轉、上下翻轉、拖框裁切（拖四角調大小、拖中間移位置）。
   按「套用」換成編輯後的圖片，按「用原圖」照原本的檔案；之後才交給該頁原本的程式（上傳、預覽、自動送出）。
   不處理：共用上傳框（.dropzone，已有自己的轉向和裁切）、一次選多張、PDF 等非圖片、加了 data-no-image-edit 的欄位。 */
(function () {
  "use strict";
  var TYPES = /^image\/(png|jpeg|webp)$/;
  var dialog, canvas, ctx, stage, box, state, pending;

  function build() {
    dialog = document.createElement("dialog");
    dialog.className = "img-edit";
    dialog.setAttribute("aria-labelledby", "img-edit-title");
    dialog.innerHTML =
      '<div class="img-edit__head"><h2 id="img-edit-title">調整圖片</h2>' +
      '<p class="img-edit__hint">轉正、翻面或拖框裁切後按「套用」；不用改就按「用原圖」。</p></div>' +
      '<div class="img-edit__stage" data-ie-stage><canvas data-ie-canvas></canvas>' +
      '<div class="img-edit__box" data-ie-box tabindex="0" aria-label="裁切範圍，可以拖曳；拖四個角調整大小">' +
      '<span data-h="nw"></span><span data-h="ne"></span><span data-h="sw"></span><span data-h="se"></span></div></div>' +
      '<div class="img-edit__tools">' +
      '<button type="button" class="button button--small button--line" data-ie="left">↺ 向左轉 90°</button>' +
      '<button type="button" class="button button--small button--line" data-ie="right">↻ 向右轉 90°</button>' +
      '<button type="button" class="button button--small button--line" data-ie="flipx">⇋ 左右翻轉</button>' +
      '<button type="button" class="button button--small button--line" data-ie="flipy">⇅ 上下翻轉</button>' +
      '<button type="button" class="button button--small button--line" data-ie="reset">重設</button></div>' +
      '<div class="img-edit__actions">' +
      '<button type="button" class="button" data-ie="apply">套用</button>' +
      '<button type="button" class="button button--line" data-ie="original">用原圖</button></div>';
    document.body.appendChild(dialog);
    canvas = dialog.querySelector("[data-ie-canvas]");
    ctx = canvas.getContext("2d");
    stage = dialog.querySelector("[data-ie-stage]");
    box = dialog.querySelector("[data-ie-box]");
    dialog.addEventListener("click", function (event) {
      var b = event.target.closest("[data-ie]");
      if (!b) return;
      var act = b.getAttribute("data-ie");
      if (act === "left") { state.turn = (state.turn + 270) % 360; state.crop = full(); draw(); }
      else if (act === "right") { state.turn = (state.turn + 90) % 360; state.crop = full(); draw(); }
      else if (act === "flipx") { state.fx = !state.fx; draw(); }
      else if (act === "flipy") { state.fy = !state.fy; draw(); }
      else if (act === "reset") { state.turn = 0; state.fx = false; state.fy = false; state.crop = full(); draw(); }
      else if (act === "apply") finish(true);
      else if (act === "original") finish(false);
    });
    dialog.addEventListener("cancel", function (event) { event.preventDefault(); finish(false); });
    dragCrop();
  }

  function full() { return { x: 0, y: 0, w: 1, h: 1 }; }

  // 把轉向、翻面後的整張圖畫到一張畫布上（輸出也用同一個函式）
  function render(target, scale) {
    var img = state.img, side = state.turn % 180 !== 0;
    var w = Math.round((side ? img.naturalHeight : img.naturalWidth) * scale);
    var h = Math.round((side ? img.naturalWidth : img.naturalHeight) * scale);
    target.width = w; target.height = h;
    var c = target.getContext("2d");
    c.save();
    c.translate(w / 2, h / 2);
    c.scale(state.fx ? -1 : 1, state.fy ? -1 : 1);   // 先翻面再轉：「左右翻轉」永遠是看到的畫面左右對調
    c.rotate(state.turn * Math.PI / 180);
    c.drawImage(img, -img.naturalWidth * scale / 2, -img.naturalHeight * scale / 2, img.naturalWidth * scale, img.naturalHeight * scale);
    c.restore();
  }

  function draw() {
    var img = state.img, side = state.turn % 180 !== 0;
    var natW = side ? img.naturalHeight : img.naturalWidth, natH = side ? img.naturalWidth : img.naturalHeight;
    var maxW = Math.min(stage.clientWidth || 640, 900), maxH = Math.min(window.innerHeight * 0.55, 640);
    var scale = Math.min(1, maxW / natW, maxH / natH);
    render(canvas, scale);
    placeBox();
  }

  function placeBox() {
    var c = state.crop;
    box.style.left = (canvas.offsetLeft + c.x * canvas.width) + "px";
    box.style.top = (canvas.offsetTop + c.y * canvas.height) + "px";
    box.style.width = (c.w * canvas.width) + "px";
    box.style.height = (c.h * canvas.height) + "px";
  }

  function dragCrop() {
    var start = null;
    box.addEventListener("pointerdown", function (event) {
      event.preventDefault();
      box.setPointerCapture(event.pointerId);
      start = { x: event.clientX, y: event.clientY, h: event.target.getAttribute("data-h"), c: Object.assign({}, state.crop) };
    });
    box.addEventListener("pointermove", function (event) {
      if (!start) return;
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
      state.crop = c; placeBox();
    });
    var end = function () { start = null; };
    box.addEventListener("pointerup", end);
    box.addEventListener("pointercancel", end);
    // 鍵盤：方向鍵移動、Shift＋方向鍵調大小
    box.addEventListener("keydown", function (event) {
      var k = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
      if (!k) return;
      event.preventDefault();
      var c = state.crop, step = 0.02;
      if (event.shiftKey) { c.w = Math.max(0.05, Math.min(1 - c.x, c.w + k[0] * step)); c.h = Math.max(0.05, Math.min(1 - c.y, c.h + k[1] * step)); }
      else { c.x = Math.max(0, Math.min(1 - c.w, c.x + k[0] * step)); c.y = Math.max(0, Math.min(1 - c.h, c.y + k[1] * step)); }
      placeBox();
    });
  }

  function changed() {
    var c = state.crop;
    return state.turn || state.fx || state.fy || c.x > 0.001 || c.y > 0.001 || c.w < 0.999 || c.h < 0.999;
  }

  function finish(apply) {
    var job = pending; pending = null;
    if (dialog.open) dialog.close();
    if (!job) return;
    if (!apply || !changed()) { pass(job.input, job.file); cleanup(); return; }
    var whole = document.createElement("canvas");
    render(whole, 1);
    var c = state.crop, out = document.createElement("canvas");
    out.width = Math.max(1, Math.round(c.w * whole.width)); out.height = Math.max(1, Math.round(c.h * whole.height));
    out.getContext("2d").drawImage(whole, Math.round(c.x * whole.width), Math.round(c.y * whole.height), out.width, out.height, 0, 0, out.width, out.height);
    var type = job.file.type === "image/jpeg" ? "image/jpeg" : job.file.type;
    out.toBlob(function (blob) {
      pass(job.input, blob ? new File([blob], job.file.name, { type: type, lastModified: Date.now() }) : job.file);
      cleanup();
    }, type, 0.92);
  }

  function cleanup() { if (state && state.url) URL.revokeObjectURL(state.url); state = null; }

  // 把（編輯後的）檔案放回欄位，再發一次 change，讓這一頁原本的程式接手
  function pass(input, file) {
    try { var dt = new DataTransfer(); dt.items.add(file); input.files = dt.files; } catch (e) { /* 舊瀏覽器換不了檔案：照原檔 */ }
    input.__imageEditPass = true;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
    input.__imageEditPass = false;
  }

  document.addEventListener("change", function (event) {
    var input = event.target;
    if (!input || input.tagName !== "INPUT" || input.type !== "file") return;
    if (input.__imageEditPass || input.closest(".dropzone") || input.hasAttribute("data-no-image-edit")) return;
    var files = input.files;
    if (!files || files.length !== 1 || !TYPES.test(files[0].type) || typeof HTMLDialogElement === "undefined") return;
    event.stopImmediatePropagation();
    var file = files[0];
    if (!dialog) build();
    if (pending) finish(false);
    var url = URL.createObjectURL(file);
    var img = new Image();
    img.onload = function () {
      state = { img: img, url: url, turn: 0, fx: false, fy: false, crop: full() };
      pending = { input: input, file: file };
      dialog.showModal();
      draw();
    };
    img.onerror = function () { URL.revokeObjectURL(url); pass(input, file); };
    img.src = url;
  }, true);

  window.addEventListener("resize", function () { if (state && dialog && dialog.open) draw(); });
})();
