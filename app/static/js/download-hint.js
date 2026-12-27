/* 下載提示（2026-11-29）：備審 ZIP、Word、Excel 等檔案經公開網址要等十幾秒，
 * 老師以為當機。點下載後先顯示「正在準備下載，請稍候」；伺服器回應後顯示「約 N MB」與進度，
 * 下載完成就收起。抓不到檔案（例如被導回登入頁）時改用一般連結開啟，不擋使用者。
 *
 * 套用範圍：連結網址以 .zip／.docx／.xlsx／.pdf 結尾、或以 /download 結尾、
 * 或連結本身有 download、data-download-hint 屬性。不想套用的連結加 data-no-download-hint。
 * 已知大小時可在連結上寫 data-download-size="位元組數"，準備階段就會顯示大小。
 *
 * 12-28 R-07：用表單送出的下載也套用。條件：送出的按鈕或表單有 data-download-hint，
 * 或 GET 表單的網址符合上面的結尾規則。POST 表單回來的若不是檔案（例如欄位填錯），
 * 會照原本的方式再送一次讓使用者看到原畫面，所以只標在「沒下載成功就不會改資料」的按鈕上。
 * 提示收起時會發 download-hint:done 事件，components.js 用它把「處理中…」的按鈕還原。 */
(function () {
  "use strict";
  if (window.__downloadHint) return;
  window.__downloadHint = true;
  if (!window.fetch || !window.URL || !window.Blob) return;

  var PATTERN = /(\.(zip|docx|xlsx|pdf)|\/download)$/i;
  var box = null, timer = null, controller = null;

  function mb(bytes) {
    var n = bytes / 1048576;
    return n >= 10 ? Math.round(n) + "" : (Math.round(n * 10) / 10 || 0.1) + "";
  }

  function ensureBox() {
    if (box) return box;
    var style = document.createElement("style");
    style.textContent =
      ".dl-hint{position:fixed;left:50%;bottom:24px;transform:translateX(-50%);z-index:2147483000;" +
      "width:min(360px,calc(100vw - 32px));box-sizing:border-box;padding:14px 16px;border-radius:12px;" +
      "background:var(--sheet,#fff);color:var(--ink,#1f2933);border:1px solid var(--line,#d5dbe3);" +
      "box-shadow:0 10px 30px rgba(0,0,0,.18);font-size:15px;line-height:1.5}" +
      ".dl-hint[hidden]{display:none}" +
      ".dl-hint__row{display:flex;align-items:center;gap:10px}" +
      ".dl-hint__text{flex:1;min-width:0}" +
      ".dl-hint__spin{flex:none;width:18px;height:18px;border-radius:50%;border:3px solid var(--line,#d5dbe3);" +
      "border-top-color:var(--accent,#2563eb);animation:dl-hint-spin 1s linear infinite}" +
      ".dl-hint__bar{margin-top:10px;height:6px;border-radius:3px;background:var(--line,#e3e8ef);overflow:hidden}" +
      ".dl-hint__bar span{display:block;height:100%;width:0;background:var(--accent,#2563eb);transition:width .2s}" +
      ".dl-hint__cancel{flex:none;min-height:36px;padding:4px 10px;border:1px solid var(--line,#d5dbe3);" +
      "border-radius:8px;background:transparent;color:inherit;font:inherit;cursor:pointer}" +
      "@keyframes dl-hint-spin{to{transform:rotate(360deg)}}" +
      "@media (prefers-reduced-motion:reduce){.dl-hint__spin{animation:none}}" +
      "@media (max-width:767px){.dl-hint{bottom:88px}}";
    document.head.appendChild(style);
    box = document.createElement("div");
    box.className = "dl-hint";
    box.hidden = true;
    box.setAttribute("role", "status");
    box.setAttribute("aria-live", "polite");
    box.setAttribute("data-download-hint-box", "");
    box.innerHTML =
      '<div class="dl-hint__row"><span class="dl-hint__spin" aria-hidden="true"></span>' +
      '<span class="dl-hint__text"></span>' +
      '<button type="button" class="dl-hint__cancel">取消</button></div>' +
      '<div class="dl-hint__bar" hidden><span></span></div>';
    box.querySelector(".dl-hint__cancel").addEventListener("click", function () {
      if (controller) controller.abort();
      hide(0);
    });
    document.body.appendChild(box);
    return box;
  }

  function show(text, percent) {
    ensureBox();
    clearTimeout(timer);
    box.hidden = false;
    box.querySelector(".dl-hint__text").textContent = text;
    var bar = box.querySelector(".dl-hint__bar");
    if (percent == null) { bar.hidden = true; }
    else { bar.hidden = false; bar.firstChild.style.width = Math.max(2, Math.min(100, percent)) + "%"; }
  }

  function hide(delay) {
    clearTimeout(timer);
    timer = setTimeout(function () { if (box) box.hidden = true; }, delay || 0);
    try { document.dispatchEvent(new Event("download-hint:done")); } catch (e) { /* 舊瀏覽器：按鈕自己 6 秒後還原 */ }
  }

  function filenameFrom(header, fallback) {
    if (header) {
      var star = /filename\*\s*=\s*(?:UTF-8|utf-8)''([^;]+)/.exec(header);
      if (star) { try { return decodeURIComponent(star[1].replace(/"/g, "")); } catch (e) { /* 用下一種 */ } }
      var plain = /filename\s*=\s*"?([^";]+)"?/.exec(header);
      if (plain) return plain[1];
    }
    return fallback;
  }

  function save(blob, name) {
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = name;
    // 這個連結是存檔用的，不能再被下面的點擊監聽攔一次，否則會改開 blob 網址，檔名變成一串亂碼
    a.setAttribute("data-no-download-hint", "");
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 4000);
  }

  function readAll(response, total) {
    if (!response.body || !response.body.getReader) return response.blob();
    var reader = response.body.getReader(), chunks = [], got = 0;
    function pump() {
      return reader.read().then(function (step) {
        if (step.done) return new Blob(chunks, { type: response.headers.get("Content-Type") || "" });
        chunks.push(step.value);
        got += step.value.length;
        if (total) show("正在下載，約 " + mb(total) + " MB，請稍候（" + Math.round(got * 100 / total) + "%）", got * 100 / total);
        else show("正在下載，已收到 " + mb(got) + " MB，請稍候");
        return pump();
      });
    }
    return pump();
  }

  function start(link) {
    var known = parseInt(link.getAttribute("data-download-size"), 10);
    run(link.href, null, known, null);
  }

  // options：fetch 的額外設定（表單式下載用 POST 時帶 method、body）；giveUp：回來的不是檔案時怎麼辦（沒給就照網址開啟）
  function run(href, options, known, giveUp) {
    show(known > 0 ? "正在準備下載，約 " + mb(known) + " MB，請稍候" : "正在準備下載，請稍候");
    controller = window.AbortController ? new AbortController() : null;
    var fallbackName = decodeURIComponent((new URL(href)).pathname.split("/").pop() || "download");
    var settings = { credentials: "same-origin", signal: controller ? controller.signal : undefined };
    if (options) { settings.method = options.method; settings.body = options.body; }
    if (!giveUp) giveUp = function () { window.location.href = href; };
    fetch(href, settings)
      .then(function (response) {
        var disposition = response.headers.get("Content-Disposition") || "";
        if (!response.ok || !/attachment/i.test(disposition)) {
          // 不是檔案（被導到登入頁、錯誤訊息頁）：照一般連結開啟，讓使用者看到原本的畫面。
          hide(0);
          if (response.redirected) window.location.href = response.url; else giveUp();
          return null;
        }
        var total = parseInt(response.headers.get("Content-Length"), 10) || 0;
        show(total ? "正在下載，約 " + mb(total) + " MB，請稍候" : "正在下載，請稍候", total ? 0 : null);
        return readAll(response, total).then(function (blob) {
          save(blob, filenameFrom(disposition, fallbackName));
          show("下載完成（" + mb(blob.size) + " MB），請到瀏覽器的下載清單開啟。", 100);
          hide(2500);
        });
      })
      .catch(function (error) {
        if (error && error.name === "AbortError") return;
        // 網路中斷或瀏覽器不支援：退回一般下載。
        hide(0);
        giveUp();
      });
  }

  // 12-28 R-07：表單式下載。照瀏覽器原本的方式再送一次（form.submit() 不會帶被按的那顆按鈕，所以補一個隱藏欄位）
  function submitPlainly(form, button) {
    var extra = null;
    if (button && button.name) {
      extra = document.createElement("input");
      extra.type = "hidden"; extra.name = button.name; extra.value = button.value;
      form.appendChild(extra);
    }
    HTMLFormElement.prototype.submit.call(form);
    if (extra) setTimeout(function () { extra.remove(); }, 0);
  }

  document.addEventListener("submit", function (event) {
    var form = event.target, button = event.submitter || null;
    if (event.defaultPrevented || !form || form.tagName !== "FORM" || !window.FormData) return;
    if (form.hasAttribute("data-no-download-hint") || (button && button.hasAttribute("data-no-download-hint"))) return;
    var target = (button && button.getAttribute("formtarget")) || form.getAttribute("target") || "";
    if (target && target !== "_self") return;                       // 開新分頁的不管
    var method = ((button && button.getAttribute("formmethod")) || form.getAttribute("method") || "get").toLowerCase();
    if (method !== "get" && method !== "post") return;
    var url;
    try { url = new URL((button && button.getAttribute("formaction")) || form.getAttribute("action") || window.location.href, window.location.href); } catch (e) { return; }
    if (url.origin !== window.location.origin) return;
    var marked = form.hasAttribute("data-download-hint") || !!(button && button.hasAttribute("data-download-hint"));
    if (!marked && !(method === "get" && PATTERN.test(url.pathname))) return;
    var data = new FormData(form);
    if (button && button.name) data.append(button.name, button.value);
    event.preventDefault();
    if (method === "get") {
      url.search = new URLSearchParams(data).toString();           // GET 表單沒有檔案欄位，欄位都是文字
      run(url.href, null, 0, null);
    } else {
      // 和瀏覽器原本送的內容一致：表單不是 multipart 時檔案欄位只送檔名，不把整個檔案傳上去
      var body = data;
      if ((form.getAttribute("enctype") || "").toLowerCase() !== "multipart/form-data") {
        body = new URLSearchParams();
        data.forEach(function (value, key) { body.append(key, typeof value === "string" ? value : value.name); });
      }
      run(url.href, { method: "POST", body: body }, 0, function () { submitPlainly(form, button); });
    }
  });

  document.addEventListener("click", function (event) {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    var link = event.target.closest && event.target.closest("a[href]");
    if (!link || link.hasAttribute("data-no-download-hint")) return;
    if (link.target && link.target !== "_self") return;
    var url;
    try { url = new URL(link.href, window.location.href); } catch (e) { return; }
    if (url.origin !== window.location.origin) return;
    var matches = link.hasAttribute("data-download-hint") || link.hasAttribute("download") || PATTERN.test(url.pathname);
    if (!matches) return;
    event.preventDefault();
    start(link);
  });
})();
