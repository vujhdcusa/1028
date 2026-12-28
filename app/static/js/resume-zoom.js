/* 實習履歷：手機、平板的「放大編輯」（2026-11-29 使用者）
   - 螢幕小、A4 紙縮到看不清楚時，按「放大編輯」進入全螢幕：兩指張開放大、兩指捏合縮小，一指拖著看
   - 連點兩下回到剛好一頁寬；右上角「完成」或 Esc 退出
   - 全螢幕裡一樣能打開右邊「我的資料」，長按卡片或收納匣的圖片，拖到紙上的格子放進去
     （手機瀏覽器的原生拖放不可靠，所以這裡自己用觸控事件做；放進去的動作交給 resume-editor.js 的 rz:put 事件）
   - 縮放用 CSS zoom：紙上的輸入框照常能打字，不影響表單送出 */
(function () {
  "use strict";
  var form = document.querySelector("[data-resume-form]");
  var layout = form && form.querySelector(".rz-layout");
  var paper = layout && layout.querySelector("[data-paper]");
  if (!paper) return;
  var root = document.documentElement;
  var side = form.querySelector("[data-side]");
  var narrow = window.matchMedia("(max-width: 899px)");   // 和 resume-phone.css 的窄版寬度一致

  // A4 紙寬（210mm）換成像素
  var probe = document.createElement("div");
  probe.style.cssText = "position:absolute;visibility:hidden;width:210mm;height:1px";
  document.body.appendChild(probe);
  var pageW = probe.getBoundingClientRect().width;
  probe.remove();

  var openBtn = document.createElement("button");
  openBtn.type = "button"; openBtn.className = "rz-zoom-open"; openBtn.setAttribute("data-rz-zoom-open", "");
  openBtn.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg><span>放大編輯</span>';
  layout.parentNode.insertBefore(openBtn, layout);

  var bar = document.createElement("div");
  bar.className = "rz-zoom-bar"; bar.hidden = true;
  // 2026-12-01 使用者：「切成三步很麻煩」——窄畫面一進來就是放大編輯，工具列直接放「儲存草稿」「下載 Word」（在表單裡，照原本的送出流程）；
  // 「完成」只在寬畫面出現（窄畫面沒有三步可以回去）。專五唯讀、專四前試填沒有「儲存草稿」。
  var canSave = !!form.querySelector('button[name="action"][value="save"]');
  var canCloud = !!form.querySelector('button[name="action"][value="cloud"]');
  var hintText = canSave ? "兩指張開放大、捏合縮小；連點兩下回到一頁寬" : "這裡不會存檔，可以下載 Word 看看；兩指可縮放";
  bar.innerHTML = '<span class="rz-zoom-bar__hint" data-rz-zoom-hint>' + hintText + '</span>' +
    (canSave ? '<button type="submit" class="rz-zoom-done rz-zoom-phone" name="action" value="save">儲存草稿</button>' : '') +
    // 12-03 使用者：「雲端可以登入，但是實習履歷上傳的按鈕勒」——窄畫面一進來就是全頁，原本的「存到我的雲端」被蓋住，這裡補一顆
    (canCloud ? '<button type="submit" class="rz-zoom-done rz-zoom-phone" name="action" value="cloud" title="做好的 Word 存到你自己的雲端硬碟資料夾">存雲端</button>' : '') +
    '<button type="submit" class="rz-zoom-done rz-zoom-phone" name="action" value="download">下載 Word</button>' +
    '<a class="rz-zoom-done rz-zoom-phone rz-zoom-leave" href="/student/dashboard" data-rz-zoom-leave aria-label="離開實習履歷">←<span class="rz-zoom-leave__text">&nbsp;離開</span></a>' +
    // 12-01 使用者：「像備審一樣有退出全頁預覽、也有打開的功能」→ 手機也看得到「退出全頁」，退出後用紙上方的「放大編輯」再打開
    '<button type="button" class="rz-zoom-done rz-zoom-exit" data-rz-zoom-exit>退出全頁</button>';
  layout.appendChild(bar);
  var hint = bar.querySelector("[data-rz-zoom-hint]");
  // 12-01 使用者：「應該要加一個可以放大的功能」——兩指縮放以外，右下角放「－ 100% ＋」按鈕（電腦、手機都能按）
  var steps = document.createElement("div");
  steps.className = "rz-zoom-steps"; steps.hidden = true;
  steps.setAttribute("role", "group"); steps.setAttribute("aria-label", "縮放");
  steps.innerHTML = '<button type="button" data-rz-zoom-step="-1" aria-label="縮小">－</button>' +
    '<button type="button" class="rz-zoom-steps__pct" data-rz-zoom-fit title="回到一頁寬">100%</button>' +
    '<button type="button" data-rz-zoom-step="1" aria-label="放大">＋</button>';
  layout.appendChild(steps);
  var pct = steps.querySelector(".rz-zoom-steps__pct");

  var on = false, scale = 1, fit = 1, hintTimer = 0;
  var PADX = 12, PADY = 64;  // 和 resume-zoom.css 的 .rz-layout padding 一致
  function fitScale() { return Math.max(0.2, (layout.clientWidth - PADX * 2) / (parseFloat(paper.style.width) || pageW + 4)); }
  function clamp(z) { return Math.min(fit * 4, Math.max(fit * 0.6, z)); }
  function apply(z) { scale = z; paper.style.zoom = z.toFixed(4); paper.style.setProperty("--rz-scale", z.toFixed(4)); if (pct) pct.textContent = Math.round(z / fit * 100) + "%"; }
  function showPercent() {
    hint.textContent = Math.round(scale / fit * 100) + "%";
    clearTimeout(hintTimer);
    hintTimer = setTimeout(function () { hint.textContent = hintText; }, 900);
  }

  function enter() {
    on = true;
    root.classList.add("rz-zoom-on");
    bar.hidden = false; steps.hidden = false;
    // 紙寬固定成「A4＋紙自己的內距與框線」，不讓裡面的長內容把紙撐寬
    var cs = getComputedStyle(paper);
    var extra = ["paddingLeft", "paddingRight", "borderLeftWidth", "borderRightWidth"].reduce(function (n, k) { return n + (parseFloat(cs[k]) || 0); }, 0);
    paper.style.width = (pageW + 4 + extra) + "px";
    fit = fitScale();
    apply(fit);
    layout.scrollTop = 0; layout.scrollLeft = 0;
    bar.querySelector("[data-rz-zoom-exit]").focus({ preventScroll: true });
  }
  function exit() {
    on = false;
    root.classList.remove("rz-zoom-on");
    bar.hidden = true; steps.hidden = true;
    paper.style.zoom = ""; paper.style.width = "";
    window.dispatchEvent(new Event("resize"));  // 讓一般模式的等比例縮小重新算
    openBtn.focus({ preventScroll: true });
  }
  openBtn.addEventListener("click", enter);
  bar.querySelector("[data-rz-zoom-exit]").addEventListener("click", exit);
  steps.addEventListener("click", function (event) {
    var box = layout.getBoundingClientRect(), cx = box.left + box.width / 2, cy = box.top + box.height / 2;
    var step = event.target.closest("[data-rz-zoom-step]");
    if (step) { zoomAt(scale * (step.getAttribute("data-rz-zoom-step") === "1" ? 1.25 : 0.8), cx, cy); return; }
    if (event.target.closest("[data-rz-zoom-fit]")) { apply(fit); layout.scrollLeft = 0; }
  });
  // 12-28 測試報告 F039：A4 縮到手機寬時，選項只有 6px、輸入格只有 19px 高，手指按不準
  // → 點在格子附近（22px 以內，等於 44px 的可點範圍）就當作點到最近的那一格
  paper.addEventListener("click", function (event) {
    if (!on || !narrow.matches || event.target.closest("a, button, input, select, textarea, label, [contenteditable]")) return;
    var best = null, near = 22;
    paper.querySelectorAll("input:not([type=hidden]):not([type=file]):not(:disabled), select:not(:disabled), textarea:not(:disabled)").forEach(function (el) {
      var r = el.getBoundingClientRect();
      if (!r.width || !r.height) return;
      var dx = Math.max(r.left - event.clientX, 0, event.clientX - r.right), dy = Math.max(r.top - event.clientY, 0, event.clientY - r.bottom);
      var d = Math.hypot(dx, dy);
      if (d <= near) { near = d; best = el; }
    });
    if (!best) return;
    if (best.type === "radio" || best.type === "checkbox") best.click(); else best.focus({ preventScroll: true });
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && on && !narrow.matches && !(side && side.classList.contains("is-open"))) exit();
  });
  // 窄畫面一進來就放大編輯；轉成寬畫面時退出（轉回窄畫面再進來）
  function follow() {
    if (narrow.matches && !on) enter();
    else if (!narrow.matches && on) exit();
  }
  if (narrow.addEventListener) narrow.addEventListener("change", follow); else narrow.addListener(follow);
  follow();
  window.addEventListener("resize", function () {
    if (!on) return;
    var ratio = scale / fit;
    fit = fitScale();
    apply(clamp(fit * ratio));
  });

  // 以畫面上某一點為中心縮放：縮放前後，手指底下的內容停在同一個位置
  function zoomAt(z, cx, cy) {
    z = clamp(z);
    var box = layout.getBoundingClientRect();
    var x = cx - box.left, y = cy - box.top;
    var contentX = (layout.scrollLeft + x - PADX) / scale, contentY = (layout.scrollTop + y - PADY) / scale;
    apply(z);
    layout.scrollLeft = contentX * z + PADX - x;
    layout.scrollTop = contentY * z + PADY - y;
    showPercent();
  }

  // ---- 兩指縮放（觸控事件；一指照常由瀏覽器捲動） ----
  var pinch = null, lastTap = 0;
  function dist(t) { return Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY); }
  layout.addEventListener("touchstart", function (event) {
    if (!on) return;
    if (event.touches.length === 2) {
      pinch = { d: dist(event.touches), z: scale };
    } else if (event.touches.length === 1 && !event.target.closest("input, textarea, select, button, label, a")) {
      var now = Date.now();
      if (now - lastTap < 300) {  // 連點兩下：回到一頁寬
        event.preventDefault();
        apply(fit); layout.scrollLeft = 0; showPercent();
        lastTap = 0;
      } else {
        lastTap = now;
      }
    }
  }, { passive: false });
  layout.addEventListener("touchmove", function (event) {
    if (!on || !pinch || event.touches.length !== 2) return;
    event.preventDefault();
    var t = event.touches;
    zoomAt(pinch.z * dist(t) / pinch.d, (t[0].clientX + t[1].clientX) / 2, (t[0].clientY + t[1].clientY) / 2);
  }, { passive: false });
  layout.addEventListener("touchend", function (event) { if (event.touches.length < 2) pinch = null; });
  layout.addEventListener("touchcancel", function () { pinch = null; });
  // 電腦上也能試：Ctrl＋滾輪（觸控板兩指縮放也是這個事件）
  layout.addEventListener("wheel", function (event) {
    if (!on || !event.ctrlKey) return;
    event.preventDefault();
    zoomAt(scale * Math.exp(-event.deltaY / 300), event.clientX, event.clientY);
  }, { passive: false });

  // ---- 從「我的資料」長按拖到紙上（全螢幕與一般畫面都能用） ----
  if (!side) return;
  var drag = null, pressTimer = 0, ghost = null, over = null, scrollFrame = 0;
  var TARGETS = { card: "[data-zone]", image: "[data-image-slot], [data-multi]" };

  function sourceOf(el) {
    if (el.closest("input, select, textarea, button:not(.rz-tray__item), a")) return null;
    var tray = el.closest(".rz-tray__item");
    if (tray) return { kind: "image", el: tray };
    var card = el.closest("[data-card]");
    if (card && side.contains(card)) return { kind: "card", el: card };
    return null;
  }
  function infoOf(item) {
    var img = item.querySelector("img");
    return { id: item.getAttribute("data-image-id"), url: img ? img.src : "",
      width: Number(item.getAttribute("data-w")) || (img && img.naturalWidth) || 0,
      height: Number(item.getAttribute("data-h")) || (img && img.naturalHeight) || 0 };
  }
  function makeGhost(src) {
    ghost = document.createElement("div");
    ghost.className = "rz-drag-ghost";
    var img = src.el.querySelector("img");
    if (src.kind === "image" && img) { var copy = document.createElement("img"); copy.src = img.src; copy.alt = ""; ghost.appendChild(copy); }
    else ghost.textContent = src.el.getAttribute("data-label") || (src.el.textContent || "").trim().slice(0, 18);
    document.body.appendChild(ghost);
  }
  function moveGhost(x, y) { if (ghost) ghost.style.transform = "translate(" + (x - 40) + "px," + (y - 56) + "px)"; }
  function setOver(target) {
    if (over === target) return;
    if (over) over.classList.remove("is-over");
    over = target;
    if (over) over.classList.add("is-over");
  }
  function targetAt(x, y) {
    var el = document.elementFromPoint(x, y);
    var t = el && el.closest(TARGETS[drag.kind]);
    return t && paper.contains(t) ? t : null;
  }
  // 拖到畫面上下邊緣時自動捲動
  function autoScroll() {
    scrollFrame = 0;
    if (!drag) return;
    var scroller = on ? layout : document.scrollingElement;
    var h = window.innerHeight, y = drag.y, step = 0;
    if (y < 90) step = -Math.ceil((90 - y) / 6);
    else if (y > h - 90) step = Math.ceil((y - (h - 90)) / 6);
    if (step) { scroller.scrollTop += step; setOver(targetAt(drag.x, drag.y)); scrollFrame = requestAnimationFrame(autoScroll); }
  }
  function startDrag(src, x, y) {
    drag = { kind: src.kind, el: src.el, x: x, y: y };
    root.classList.add("rz-touch-dragging");
    makeGhost(src); moveGhost(x, y);
    if (navigator.vibrate) { try { navigator.vibrate(12); } catch (e) { /* 不支援就算了 */ } }
    // 收起「我的資料」，讓紙露出來
    var toggle = side.querySelector("[data-side-toggle]");
    if (side.classList.contains("is-open") && toggle) toggle.click();
  }
  function endDrag(drop) {
    clearTimeout(pressTimer);
    if (drag && drop && over) {
      var detail = drag.kind === "card" ? { kind: "card", el: drag.el } : { kind: "image", info: infoOf(drag.el) };
      over.dispatchEvent(new CustomEvent("rz:put", { detail: detail }));
      over.classList.add("is-dropped");
      var done = over;
      setTimeout(function () { done.classList.remove("is-dropped"); }, 700);
    }
    setOver(null);
    if (ghost) { ghost.remove(); ghost = null; }
    root.classList.remove("rz-touch-dragging");
    drag = null; pending = null;
  }
  var pending = null;
  side.addEventListener("touchstart", function (event) {
    if (event.touches.length !== 1) return;
    var src = sourceOf(event.target);
    if (!src) return;
    var t = event.touches[0];
    pending = { src: src, x: t.clientX, y: t.clientY };
    clearTimeout(pressTimer);
    pressTimer = setTimeout(function () { if (pending) startDrag(pending.src, pending.x, pending.y); }, 320);
  }, { passive: true });
  document.addEventListener("touchmove", function (event) {
    var t = event.touches[0];
    if (!t) return;
    if (pending && !drag) {  // 還沒長按到時間就移動：當作捲動，不拖
      if (Math.hypot(t.clientX - pending.x, t.clientY - pending.y) > 10) { clearTimeout(pressTimer); pending = null; }
      return;
    }
    if (!drag) return;
    event.preventDefault();
    drag.x = t.clientX; drag.y = t.clientY;
    moveGhost(drag.x, drag.y);
    setOver(targetAt(drag.x, drag.y));
    if (!scrollFrame) scrollFrame = requestAnimationFrame(autoScroll);
  }, { passive: false });
  document.addEventListener("touchend", function (event) {
    if (drag) { event.preventDefault(); endDrag(true); }  // 擋掉放開後的點擊，不會順手勾到卡片的勾選框
    else { clearTimeout(pressTimer); pending = null; }
  }, { passive: false });
  document.addEventListener("touchcancel", function () { endDrag(false); });
  // 長按時不要跳出系統選單或原生拖放
  side.addEventListener("contextmenu", function (event) { if (pending || drag) event.preventDefault(); });
  document.addEventListener("dragstart", function (event) { if (drag) event.preventDefault(); });
})();
