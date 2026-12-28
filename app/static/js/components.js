// 互動元件：五年資料夾分頁、可編輯表格。

// ---------- 五年資料夾分頁 ----------
try {
document.querySelectorAll("[data-folders]").forEach((root) => {
  const tabs = [...root.querySelectorAll('[role="tab"]')];
  const panels = [...root.querySelectorAll('[role="tabpanel"]')];

  const select = (tab, focus = false) => {
    tabs.forEach((t) => {
      const on = t === tab;
      t.setAttribute("aria-selected", String(on));
      t.tabIndex = on ? 0 : -1;
    });
    panels.forEach((p) => { p.hidden = p.id !== tab.getAttribute("aria-controls"); });
    if (focus) tab.focus();
  };

  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => select(tab));
    tab.addEventListener("keydown", (event) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (!step) return;
      event.preventDefault();
      select(tabs[(index + step + tabs.length) % tabs.length], true);
    });
  });

  const initial = tabs.find((t) => t.dataset.initial === "true") || tabs[0];
  if (initial) select(initial);
});
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// 資料夾分頁：捲到最右邊就把右邊的漸淡提示收起來；選到的分頁自動捲進畫面（F3）
try {
document.querySelectorAll("[data-folder-scroll]").forEach((wrap) => {
  const scroller = wrap.querySelector(".folder-tabs");
  if (!scroller) return;
  const update = () => { wrap.classList.toggle("is-end", scroller.scrollLeft + scroller.clientWidth >= scroller.scrollWidth - 4); };
  scroller.addEventListener("scroll", update, { passive: true });
  window.addEventListener("resize", update);
  scroller.addEventListener("click", (event) => {
    const tab = event.target.closest('[role="tab"]');
    if (tab) scroller.scrollTo({ left: tab.offsetLeft - 16, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  });
  const picked = scroller.querySelector('[aria-selected="true"]');
  if (picked) scroller.scrollLeft = Math.max(picked.offsetLeft - 16, 0);
  update();
});
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// ---------- 可編輯表格：送出時轉成 JSON 給後端 ----------
try {
document.querySelectorAll("[data-record-table]").forEach((table) => {
  const body = table.querySelector("tbody");
  const template = table.querySelector("template");
  const fields = JSON.parse(table.dataset.fields);
  const output = document.getElementById(table.dataset.output);
  const form = table.closest("form");
  const emptyRow = body.querySelector(".empty-row");

  const refreshEmpty = () => {
    if (emptyRow) emptyRow.hidden = body.querySelectorAll("tr[data-row]").length > 0;
  };

  const addRow = (values = {}) => {
    const row = template.content.firstElementChild.cloneNode(true);
    fields.forEach((name) => {
      const input = row.querySelector(`[data-field="${name}"]`);
      if (input && values[name] !== undefined && values[name] !== null) input.value = values[name];
    });
    row.querySelector("[data-remove]").addEventListener("click", () => { row.remove(); refreshEmpty(); });
    body.appendChild(row);
    refreshEmpty();
    return row;
  };

  JSON.parse(table.dataset.initial || "[]").forEach((values) => addRow(values));
  refreshEmpty();

  document.querySelectorAll(`[data-add-row="${table.id}"]`).forEach((button) => {
    button.addEventListener("click", () => {
      const row = addRow();
      const first = row.querySelector("input, select");
      if (first) first.focus();
    });
  });

  form.addEventListener("submit", () => {
    const rows = [...body.querySelectorAll("tr[data-row]")].map((row) => {
      const item = {};
      fields.forEach((name) => {
        const input = row.querySelector(`[data-field="${name}"]`);
        item[name] = input ? input.value.trim() : "";
      });
      return item;
    }).filter((item) => Object.values(item).some((value) => value !== ""));
    output.value = JSON.stringify(rows);
  });
});
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// ---------- 缺件比對：容器依序裝滿、數字往上跳、點容器看細節 ----------
try {
document.querySelectorAll("[data-gap-board]").forEach((board) => {
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const vessels = [...board.querySelectorAll(".vessel")];
  vessels.forEach((vessel, index) => vessel.style.setProperty("--delay", reduce ? "0s" : `${index * 0.18}s`));
  requestAnimationFrame(() => vessels.forEach((vessel) => vessel.classList.add("is-filled")));

  const panels = [...document.querySelectorAll("[data-gap-detail]")];
  const open = (vessel) => {
    vessels.forEach((v) => v.setAttribute("aria-expanded", String(v === vessel)));
    panels.forEach((panel) => { panel.hidden = panel.id !== vessel.getAttribute("aria-controls"); });
  };
  vessels.forEach((vessel) => vessel.addEventListener("click", () => open(vessel)));
  // 先打開「最需要補」的那一格：加權最大、還沒滿的項目
  const first = vessels.find((v) => v.dataset.priority === "true") || vessels[0];
  if (first) open(first);
});
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

try {
document.querySelectorAll("[data-count]").forEach((el) => {
  const target = Number(el.dataset.count);
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  // 2026-11-26 實測：原本先把數字改成 0 再等動畫；分頁在背景或特效關閉時動畫不跑，就一直顯示 0%。
  // 改成第一個畫面真的開始畫時才從 0 跳起；動畫沒跑，數字就維持伺服器印的正確值。
  if (reduce || Number.isNaN(target) || document.hidden) { el.textContent = target; return; }
  let start = null;
  const step = (now) => {
    if (start === null) start = now;
    const t = Math.min((now - start) / 1400, 1);
    el.textContent = Math.round(target * (1 - Math.pow(1 - t, 3)));
    if (t < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
});
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// 佐證照片：點縮圖放大（用瀏覽器內建的 <dialog>，按 Esc、× 或點旁邊都能關）
const lightbox = document.querySelector("[data-lightbox-dialog]");
if (lightbox) {
  document.querySelectorAll("[data-lightbox]").forEach((button) => {
    button.addEventListener("click", () => {
      const img = lightbox.querySelector("img");
      img.src = button.dataset.lightbox;
      img.alt = button.getAttribute("aria-label") || "";
      lightbox.showModal();
    });
  });
  lightbox.addEventListener("click", (event) => { if (event.target === lightbox) lightbox.close(); });
}

// 上傳框（partials/files.html 的 upload_field）：選好檔案先預覽；超過大小就清掉並提醒；照片可以旋轉
// 只抓真正的上傳框（div.dropzone）：A4 上的照片／章節圖片輸入框也有 data-upload（放上傳網址），
// 當成上傳框處理會在這裡報錯，後面所有功能（送審確認、帳號選單、小助手…）都不會啟動（2026-11-25 修正）
try {
document.querySelectorAll(".dropzone[data-upload]").forEach((zone) => {
  const field = zone.parentElement;
  const input = zone.querySelector("input[type=file]");
  const preview = zone.querySelector(".dropzone__preview");
  const tools = field.querySelector(".dropzone__tools");
  const status = field.querySelector(".dropzone__status");
  const maxBytes = Number(zone.dataset.maxBytes);
  const toMB = (bytes) => (bytes / 1024 / 1024).toFixed(1) + "MB";
  // 12-28 R-06：選檔當下就比對這個上傳框接受的檔案類型（input 的 accept），不合就和「超過大小」一樣當場提醒並清掉
  const accepts = (input.getAttribute("accept") || "").split(",").map((item) => item.trim().toLowerCase()).filter(Boolean);
  const mimeExts = { "image/png": ["png"], "image/jpeg": ["jpg", "jpeg"], "image/*": ["png", "jpg", "jpeg", "gif", "webp", "bmp", "heic", "heif"], "application/pdf": ["pdf"] };
  const typeAllowed = (file) => {
    if (!accepts.length) return true;
    const ext = (/\.([^.]+)$/.exec(file.name) || ["", ""])[1].toLowerCase();
    const type = (file.type || "").toLowerCase();
    return accepts.some((item) => {
      if (item.startsWith(".")) return item.slice(1) === ext;
      if (item.endsWith("/*")) return type.startsWith(item.slice(0, -1)) || (mimeExts[item] || []).includes(ext);
      return item === type || (mimeExts[item] || []).includes(ext);
    });
  };
  const acceptWords = () => {
    const names = [];
    accepts.forEach((item) => {
      let name = item.startsWith(".") ? item.slice(1).toUpperCase() : ({ "image/png": "PNG", "image/jpeg": "JPG", "image/*": "圖片", "application/pdf": "PDF" })[item] || "";
      if (name === "JPEG") name = "JPG";
      if (name && !names.includes(name)) names.push(name);
    });
    return names.join("、");
  };
  // 檔案被清掉時補發一次 change，讓這一頁其他跟著選檔變化的東西（例如送出按鈕的字「先選檔案 ↑」）一起更新；
  // 補發時欄位已經沒有檔案，show() 會在「沒有檔案」那一行結束，不會重複進來
  const reject = (message) => {
    input.value = "";
    input.dispatchEvent(new Event("change", { bubbles: true }));
    zone.classList.add("is-error");
    if (status) status.textContent = message;
  };

  // 12-01 使用者：「這裡能做預覽圖片嗎？」選 PDF 時原本只顯示檔名 → 在上傳框下面顯示第一頁（瀏覽器內建的 PDF 檢視）；
  // 不能在頁面裡顯示 PDF 的手機瀏覽器（例如 Android Chrome）改成「打開 PDF 確認內容」連結
  let pdfUrl = "";
  const clearPdf = () => {
    field.querySelector(".dropzone__pdf")?.remove();
    if (pdfUrl) URL.revokeObjectURL(pdfUrl);
    pdfUrl = "";
  };
  const showPdf = (file) => {
    pdfUrl = URL.createObjectURL(file);
    const box = document.createElement("div");
    box.className = "dropzone__pdf";
    box.dataset.pdfPreview = "";
    if (file.previewFailed) {  // 12-28 測試報告 F035：讀不出頁面的 PDF（有密碼、損壞）不放預覽框，免得整塊空白或跳瀏覽器錯誤
      box.textContent = "這份 PDF 沒辦法預覽，請先自己打開檔案確認內容，再送出。";
    } else if (navigator.pdfViewerEnabled !== false) {
      const frame = document.createElement("iframe");
      frame.src = `${pdfUrl}#page=1&view=FitH&toolbar=0&navpanes=0`;
      frame.title = `PDF 預覽：${file.name}`;
      box.append(frame);
    } else {
      const link = document.createElement("a");
      link.href = pdfUrl; link.target = "_blank"; link.rel = "noopener";
      link.className = "button button--line button--small";
      link.textContent = "打開 PDF 確認內容";
      box.append(link);
    }
    zone.insertAdjacentElement("afterend", box);
  };

  const show = () => {
    const file = input.files[0];
    clearPdf();
    if (preview?.src) URL.revokeObjectURL(preview.src);
    preview?.removeAttribute("src");
    if (preview) preview.hidden = true;
    if (tools) tools.hidden = true;
    zone.classList.remove("is-chosen", "is-error");
    if (status) status.textContent = "";
    if (!file) return;
    if (!typeAllowed(file)) {
      const words = acceptWords();
      reject(`「${file.name}」不是這裡可以上傳的檔案類型。${words ? `只接受 ${words} 檔，` : ""}請換一個檔案再選一次。`);
      return;
    }
    if (maxBytes && file.size > maxBytes) {
      // 12-28 R-05：只超過一點點時兩個數字四捨五入後一樣（「有 30.0MB，超過上限 30.0MB」），改成不寫檔案大小
      reject(toMB(file.size) === toMB(maxBytes)
        ? `「${file.name}」比上限 ${toMB(maxBytes)} 還大一點點。請裁切或壓縮後再選一次。`
        : `「${file.name}」有 ${toMB(file.size)}，超過上限 ${toMB(maxBytes)}。請裁切或壓縮後再選一次。`);
      return;
    }
    zone.classList.add("is-chosen");
    if (status) status.textContent = `已選擇：${file.name}（${toMB(file.size)}）`;
    if (file.type.startsWith("image/") && preview) {
      preview.src = URL.createObjectURL(file);
      preview.hidden = false;
      if (tools) tools.hidden = false;
    } else if (file.type === "application/pdf" || /\.pdf$/i.test(file.name)) {
      showPdf(file);
    }
  };

  // 旋轉：把照片畫到畫布上轉 90 度，再換掉要上傳的檔案（上傳的就是轉正後的照片）
  const rotate = (degrees) => {
    const file = input.files[0];
    if (!file || !preview.src) return;
    const canvas = document.createElement("canvas");
    const sideways = Math.abs(degrees) === 90;
    canvas.width = sideways ? preview.naturalHeight : preview.naturalWidth;
    canvas.height = sideways ? preview.naturalWidth : preview.naturalHeight;
    const ctx = canvas.getContext("2d");
    ctx.translate(canvas.width / 2, canvas.height / 2);
    ctx.rotate((degrees * Math.PI) / 180);
    ctx.drawImage(preview, -preview.naturalWidth / 2, -preview.naturalHeight / 2);
    const type = file.type === "image/png" ? "image/png" : "image/jpeg";
    canvas.toBlob((blob) => {
      const files = new DataTransfer();
      files.items.add(new File([blob], file.name, { type }));
      input.files = files.files;
      show();
    }, type, 0.92);
  };
  // 有些上傳框沒有旋轉工具（例如批次匯入），沒有就略過，不要每頁報錯（設計評審 X3）
  tools?.querySelectorAll("[data-rotate]").forEach((button) => {
    button.addEventListener("click", () => rotate(Number(button.dataset.rotate)));
  });
  // 12-01 使用者：翻面（左右或上下對調），和旋轉一樣直接換掉要上傳的檔案
  const flip = (axis) => {
    const file = input.files[0];
    if (!file || !preview.src) return;
    const canvas = document.createElement("canvas");
    canvas.width = preview.naturalWidth;
    canvas.height = preview.naturalHeight;
    const ctx = canvas.getContext("2d");
    ctx.translate(axis === "x" ? canvas.width : 0, axis === "y" ? canvas.height : 0);
    ctx.scale(axis === "x" ? -1 : 1, axis === "y" ? -1 : 1);
    ctx.drawImage(preview, 0, 0);
    const type = file.type === "image/png" ? "image/png" : "image/jpeg";
    canvas.toBlob((blob) => {
      const files = new DataTransfer();
      files.items.add(new File([blob], file.name, { type }));
      input.files = files.files;
      show();
    }, type, 0.92);
  };
  tools?.querySelectorAll("[data-flip]").forEach((button) => {
    button.addEventListener("click", () => flip(button.dataset.flip));
  });

  // 裁切（2026-11-25 使用者要求）：在預覽圖上拖一個框，套用後用畫布裁成新檔案，換掉要上傳的檔案
  const cropper = field.querySelector("[data-cropper]");
  const cropOpen = tools?.querySelector("[data-crop-open]");
  if (cropper && cropOpen) {
    const stage = cropper.querySelector("[data-crop-stage]");
    const img = cropper.querySelector("[data-crop-img]");
    const box = cropper.querySelector("[data-crop-box]");
    let rect = { x: 0.08, y: 0.08, w: 0.84, h: 0.84 };   // 以圖片寬高的比例記錄，換螢幕大小也對
    const paint = () => {
      Object.assign(box.style, { left: `${rect.x * 100}%`, top: `${rect.y * 100}%`, width: `${rect.w * 100}%`, height: `${rect.h * 100}%` });
    };
    cropOpen.addEventListener("click", () => {
      if (!preview.src) return;
      img.src = preview.src;
      rect = { x: 0.08, y: 0.08, w: 0.84, h: 0.84 };
      paint();
      cropper.hidden = false;
      zone.hidden = true;
      tools.hidden = true;
    });
    const close = () => { cropper.hidden = true; zone.hidden = false; tools.hidden = !preview.src; };
    cropper.querySelector("[data-crop-cancel]").addEventListener("click", close);
    let drag = null;
    stage.addEventListener("pointerdown", (event) => {
      const handle = event.target.dataset.h || (event.target === box ? "move" : null);
      if (!handle) return;
      event.preventDefault();
      const r = img.getBoundingClientRect();
      drag = { handle, sx: event.clientX, sy: event.clientY, start: { ...rect }, w: r.width, h: r.height };
      stage.setPointerCapture(event.pointerId);
    });
    stage.addEventListener("pointermove", (event) => {
      if (!drag) return;
      const dx = (event.clientX - drag.sx) / drag.w;
      const dy = (event.clientY - drag.sy) / drag.h;
      const s = drag.start; const min = 0.08;
      let { x, y, w, h } = s;
      if (drag.handle === "move") {
        x = Math.min(1 - w, Math.max(0, s.x + dx)); y = Math.min(1 - h, Math.max(0, s.y + dy));
      } else {
        if (drag.handle.includes("w")) { x = Math.min(s.x + s.w - min, Math.max(0, s.x + dx)); w = s.x + s.w - x; }
        if (drag.handle.includes("e")) { w = Math.min(1 - s.x, Math.max(min, s.w + dx)); }
        if (drag.handle.includes("n")) { y = Math.min(s.y + s.h - min, Math.max(0, s.y + dy)); h = s.y + s.h - y; }
        if (drag.handle.includes("s")) { h = Math.min(1 - s.y, Math.max(min, s.h + dy)); }
      }
      rect = { x, y, w, h };
      paint();
    });
    const end = () => { drag = null; };
    stage.addEventListener("pointerup", end);
    stage.addEventListener("pointercancel", end);
    cropper.querySelector("[data-crop-apply]").addEventListener("click", () => {
      const file = input.files[0];
      if (!file) { close(); return; }
      const nw = img.naturalWidth, nh = img.naturalHeight;
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(rect.w * nw); canvas.height = Math.round(rect.h * nh);
      canvas.getContext("2d").drawImage(img, rect.x * nw, rect.y * nh, canvas.width, canvas.height, 0, 0, canvas.width, canvas.height);
      const type = file.type === "image/png" ? "image/png" : "image/jpeg";
      canvas.toBlob((blob) => {
        const files = new DataTransfer();
        files.items.add(new File([blob], file.name, { type }));
        input.files = files.files;
        close();
        show();
        if (status) status.textContent += "（已裁切）";
      }, type, 0.92);
    });
  }

  input.addEventListener("change", show);
  // 拖檔案進來時框變色（真正接收檔案的是蓋在上面的 input）
  input.addEventListener("dragenter", () => zone.classList.add("is-dragging"));
  ["dragleave", "drop"].forEach((type) => input.addEventListener(type, () => zone.classList.remove("is-dragging")));
});
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// 刪除前先問一次
try {
document.querySelectorAll("form[data-confirm]").forEach((form) => {
  form.addEventListener("submit", (event) => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  });
});
// 12-02 夜間走查：公告「發布」一按就通知 380 人、「下架」不能復原，都沒有先問。按鈕自己帶 data-confirm 也會先問。
document.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-confirm], input[type=submit][data-confirm]");
  if (button && !button.closest("form[data-confirm]") && !window.confirm(button.dataset.confirm)) {
    event.preventDefault();
    event.stopImmediatePropagation();
  }
}, true);
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// 12-02 夜間走查：同一張獎狀連按兩次「送出」建立了兩張、提醒連送兩次學生收到兩則。
// POST 表單送出後 4 秒內再送一次就擋下（不把按鈕停用，才不會吃掉按鈕的 name／value，例如「發布」）。
// 表單自己用 fetch 送（已 preventDefault）的不管；要允許連送的表單加 data-allow-repeat。
try {
document.addEventListener("submit", (event) => {
  const form = event.target;
  if (event.defaultPrevented || !(form instanceof HTMLFormElement) || form.hasAttribute("data-allow-repeat")) return;
  const method = (form.getAttribute("method") || "get").toLowerCase();
  // 12-28 R-03：篩選／搜尋（GET 表單）按下去也要有反應；防連點仍只管 POST。method="dialog"（關視窗）不算送出。
  if (method === "get") { showBusy(form, event.submitter); return; }
  if (method !== "post") return;
  const now = Date.now();
  if (now - Number(form.dataset.sentAt || 0) < 4000) { event.preventDefault(); return; }
  form.dataset.sentAt = String(now);
  showBusy(form, event.submitter);
});
// 12-24 回報：很多送出按鈕按下去沒有反應，以為壞掉 → 被按的那顆先變「處理中…」。
// 只換字、不停用（停用會吃掉按鈕的 name／value）；下載檔案不會換頁，所以 6 秒後恢復，按瀏覽器上一頁回來也恢復。
const busyButtons = new Map();
const restoreBusy = (button) => {
  if (!busyButtons.has(button)) return;
  const kept = busyButtons.get(button);
  if (kept) (button.querySelector("[data-busy-label]") || button).replaceChildren(...kept);
  button.removeAttribute("aria-busy");
  button.removeAttribute("data-busy");
  busyButtons.delete(button);
};
function showBusy(form, button) {
  if (!(button instanceof HTMLButtonElement) || button.dataset.busyText || busyButtons.has(button)) return;
  if (form.target === "_blank" || button.formTarget === "_blank") return;
  // 12-28 R-02：兩個字以下（「儲存」「確定」「搜尋」「找」）或只有圖示的按鈕不換字，免得撐寬表格；
  // 改成只標 aria-busy、外觀變淡並閃動（樣式在下面），一樣不停用。
  const short = button.textContent.trim().length < 3;
  // 12-28 測試報告 F040：內容很多的按鈕（例如 Demo 快速登入那幾張）只換標了 data-busy-label 的那一小塊字，按鈕大小不變
  const label = button.querySelector("[data-busy-label]");
  busyButtons.set(button, short ? null : [...(label || button).childNodes]);
  button.setAttribute("aria-busy", "true");
  button.setAttribute("data-busy", "");
  if (!short) (label || button).replaceChildren(label ? label.dataset.busyLabel : "處理中…");
  setTimeout(() => restoreBusy(button), 6000);
}
const busyStyle = document.createElement("style");
busyStyle.textContent = "button[data-busy]{cursor:progress;opacity:.55;animation:busy-blink .7s ease-in-out infinite alternate}" +
  "@keyframes busy-blink{to{opacity:.85}}" +
  "@media (prefers-reduced-motion:reduce){button[data-busy]{animation:none}}";
document.head.appendChild(busyStyle);
const restoreAllBusy = () => [...busyButtons.keys()].forEach(restoreBusy);
window.addEventListener("pageshow", restoreAllBusy);
// 12-28 R-07：下載提示（download-hint.js）接手的表單式下載，下載完成或取消時通知這裡，按鈕不必等滿 6 秒
document.addEventListener("download-hint:done", restoreAllBusy);
} catch (error) { console.error(error); }

// 自傳小幫手：一次只顯示一題（沒有 JavaScript 時全部題目都會顯示）
try {
document.querySelectorAll("form[data-steps]").forEach((form) => {
  const steps = [...form.querySelectorAll("[data-step]")];
  const progress = form.querySelector("[data-step-progress]");
  const prev = form.querySelector("[data-step-prev]");
  const next = form.querySelector("[data-step-next]");
  const submit = form.querySelector("[data-step-submit]");
  // 按鈕巡檢 T01：找不到預期的子元素就略過，不要拋錯害後面的共用功能全部沒執行
  if (!steps.length || !progress || !prev || !next || !submit) return;
  let current = 0;
  const go = (index) => {
    current = Math.max(0, Math.min(index, steps.length - 1));
    steps.forEach((step, i) => { step.hidden = i !== current; });
    progress.textContent = `第 ${current + 1} 題，共 ${steps.length} 題`;
    prev.hidden = current === 0;
    next.hidden = current === steps.length - 1;
    submit.hidden = current !== steps.length - 1;
    const area = steps[current].querySelector("textarea");
    if (area) area.focus();
  };
  prev.addEventListener("click", () => go(current - 1));
  next.addEventListener("click", () => go(current + 1));
  go(0);
});
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// 送出後按鈕改成「處理中」，避免重複按（AI 需要一點時間）
try {
document.querySelectorAll("[data-busy-text]").forEach((button) => {
  button.form.addEventListener("submit", (event) => {
    // 12-03：確認視窗按「取消」時送出已被擋下，按鈕不要變成「處理中」（原本會卡住，要重新整理才恢復）
    if (event.defaultPrevented) return;
    button.disabled = true;
    button.textContent = button.dataset.busyText;
  });
});
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// 草稿段落：輸入框隨內容長高，並顯示總字數
const charTotal = document.querySelector("[data-char-total]");
const paragraphs = [...document.querySelectorAll("textarea[data-char]")];
const refreshDraft = () => {
  paragraphs.forEach((area) => { area.style.height = "auto"; area.style.height = area.scrollHeight + 4 + "px"; });
  if (charTotal) charTotal.textContent = `　目前共 ${paragraphs.reduce((sum, area) => sum + area.value.replace(/\s/g, "").length, 0)} 字`;
};
paragraphs.forEach((area) => area.addEventListener("input", refreshDraft));
refreshDraft();

// 資管科小助手：右下角聊天視窗（partials/assistant.html）
try {
document.querySelectorAll("[data-assistant]").forEach((root) => {
  const panel = root.querySelector(".assistant__panel");
  const log = root.querySelector("[data-assistant-log]");
  const form = root.querySelector("[data-assistant-form]");
  const input = form.querySelector("textarea");
  const send = form.querySelector("button[type=submit]");
  const toggles = root.querySelectorAll("[data-assistant-toggle]");
  // 對話只存在這個分頁，而且依帳號分開：同一分頁換人登入時，看不到也不會送出前一個人的對話。
  const KEY = `assistant-history:${root.dataset.user || ""}`;
  let history = [];
  try {
    for (let i = sessionStorage.length - 1; i >= 0; i -= 1) {
      const name = sessionStorage.key(i);
      if (name && name.startsWith("assistant-history") && name !== KEY) sessionStorage.removeItem(name);
    }
    history = JSON.parse(sessionStorage.getItem(KEY) || "[]");
  } catch (e) { history = []; }

  // 把 AI 回答的簡單 Markdown（粗體、條列）轉成畫面；先跳脫 HTML，避免被插入程式碼
  const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" };
  const escape = (text) => text.replace(/[&<>"']/g, (c) => ESCAPES[c]);
  const render = (text) => {
    let html = "";
    let inList = false;
    escape(text).split("\n").forEach((line) => {
      const item = line.match(/^\s*(?:[-*•]|\d+\.)\s+(.*)$/);
      if (item && !inList) { html += "<ul>"; inList = true; }
      if (!item && inList) { html += "</ul>"; inList = false; }
      if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) return; // 分隔線不顯示
      const body = (item ? item[1] : line).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\*(.+?)\*/g, "<i>$1</i>").replace(/^#+\s*/, "");
      if (item) html += `<li>${body}</li>`;
      else if (body.trim()) html += `<p>${body}</p>`;
    });
    return html + (inList ? "</ul>" : "");
  };

  const add = (role, text, extra = {}) => {
    const box = document.createElement("div");
    box.className = `assistant__msg assistant__msg--${role === "user" ? "me" : "bot"}`;
    if (role === "user") box.textContent = text;
    else box.innerHTML = render(text);
    if (extra.steps && extra.steps.length) {
      const steps = document.createElement("p");
      steps.className = "assistant__steps";
      steps.textContent = "查了：" + extra.steps.join("、");
      box.prepend(steps);
    }
    // 12-01 學弟妹以為小助手是真人在回：每則回答上方標「AI 自動回答」
    if (role !== "user") {
      const tag = document.createElement("p");
      tag.className = "assistant__aitag";
      tag.textContent = "AI 自動回答・不是真人";
      box.prepend(tag);
    }
    if (extra.sources && extra.sources.length) {
      const list = document.createElement("p");
      list.className = "assistant__sources";
      list.textContent = "來源：";
      extra.sources.forEach((source) => {
        const tag = document.createElement(source.url ? "a" : "span");
        tag.className = "tag";
        tag.textContent = source.title;
        if (source.url) { tag.href = source.url; tag.target = "_blank"; tag.rel = "noopener noreferrer"; }
        list.append(tag);
      });
      box.append(list);
    }
    // 站內導引連結（伺服器白名單產生；這裡再擋一次，只接受站內相對路徑）
    const local = (url) => typeof url === "string" && url.startsWith("/") && !url.startsWith("//");
    if (extra.links && extra.links.length) {
      const links = document.createElement("div");
      links.className = "assistant__links";
      extra.links.forEach((link) => {
        if (!link || !local(link.url)) return;
        const anchor = document.createElement("a");
        anchor.className = "button button--small button--line";
        anchor.href = link.url;
        anchor.textContent = `${link.label || "前往下一步"} →`;
        links.append(anchor);
      });
      if (links.children.length) box.append(links);
    }
    if (extra.todos && extra.todos.length) {
      const done = document.createElement("p");
      done.className = "assistant__links";
      const anchor = document.createElement("a");
      anchor.className = "button button--small";
      anchor.href = "/student/agent/issues";
      anchor.textContent = `查看 ${extra.todos.length} 項待辦 →`;
      done.append(anchor);
      box.append(done);
    }
    // 組員版的同意式計畫：學生按「同意執行」才建立待辦
    if (extra.plan && extra.plan.status === "pending") {
      const plan = document.createElement("section");
      plan.className = "assistant__plan";
      const title = document.createElement("b");
      title.textContent = `規劃提案 #${extra.plan.id}：${extra.plan.title}`;
      const reason = document.createElement("p");
      reason.textContent = extra.plan.reason || "";
      const steps = document.createElement("ol");
      (extra.plan.preview_todos || []).forEach((todo) => {
        const item = document.createElement("li");
        item.textContent = todo.title;
        steps.append(item);
      });
      const hint = document.createElement("p");
      hint.textContent = steps.children.length ? "同意後會建立這些待辦：" : "目前看不出需要新增的待辦。";
      const actions = document.createElement("div");
      actions.className = "assistant__plan-actions";
      const decide = async (url, accepted) => {
        const data = new FormData();
        data.append("csrf_token", form.querySelector("[name=csrf_token]").value);
        try {
          const response = await fetch(url, { method: "POST", body: data, credentials: "same-origin" });
          if (!response.ok) throw new Error(String(response.status));
          const result = await response.json();
          plan.remove();
          add("bot", result.message || (accepted ? "計畫已完成。" : "計畫沒有執行。"), result);
        } catch (error) {
          add("bot", "這份計畫暫時無法處理，請稍後再試。");
        }
      };
      const approve = document.createElement("button");
      approve.type = "button";
      approve.className = "button button--small";
      approve.textContent = "同意執行";
      approve.addEventListener("click", () => decide(extra.plan.action_url, true));
      const reject = document.createElement("button");
      reject.type = "button";
      reject.className = "button button--small button--quiet";
      reject.textContent = "不採用";
      reject.addEventListener("click", () => decide(extra.plan.reject_url, false));
      actions.append(approve, reject);
      const open = document.createElement("a");
      open.className = "assistant__plan-open";
      open.href = `/student/agent/proposals/${Number(extra.plan.id)}`;
      open.textContent = "在規劃頁查看完整提案 →";
      plan.append(title, reason, hint, steps, actions, open);
      box.append(plan);
    }
    log.append(box);
    log.scrollTop = log.scrollHeight;
    return box;
  };

  history.forEach((turn) => add(turn.role, turn.text));

  const context = root.querySelector(".assistant__context");
  const setOpen = (open) => {
    if (!open && context) context.open = false;
    panel.hidden = !open;
    toggles[0].setAttribute("aria-expanded", String(open));
    root.classList.toggle("is-open", open);
    document.documentElement.classList.toggle("as-open", open);
    panel.style.transform = "";
    root.dispatchEvent(new CustomEvent("assistant-visibility", { detail: open }));
    if (open) { log.scrollTop = log.scrollHeight; input.focus({ preventScroll: true }); }
  };
  root.addEventListener("assistant-set-open", (event) => setOpen(Boolean(event.detail)));
  // 輸入框隨內容長高（最多 120px）
  input.addEventListener("input", () => { input.style.height = "auto"; input.style.height = `${Math.min(input.scrollHeight, 120)}px`; });
  toggles.forEach((button) => button.addEventListener("click", () => setOpen(panel.hidden)));
  document.addEventListener("keydown", (event) => { if (event.key === "Escape" && !panel.hidden) setOpen(false); });

  const submit = async (raw) => {
    const text = raw.trim();
    if (!text) return;
    if (context) context.open = false;
    add("user", text);
    input.value = "";
    send.disabled = true;
    input.style.height = "";
    const data = new FormData();
    data.append("csrf_token", form.querySelector("[name=csrf_token]").value);
    data.append("message", text);
    data.append("history", JSON.stringify(history.slice(-8)));
    data.append("page", document.title);
    // 12-01 使用者：不要只轉圈，要看到小助手一步一步怎麼查資料、送了什麼給 AI。
    // 先問 /assistant/process（不呼叫 AI、很快）拿步驟，一行一行顯示；送給 AI 那一步邊等邊計秒。拿不到步驟就照舊顯示三個點。
    const proc = await showProcess(data);
    let waiting = null;
    if (!proc) {
      waiting = document.createElement("div");
      waiting.className = "assistant__msg assistant__msg--bot as-typing is-waiting";
      waiting.setAttribute("role", "status");
      waiting.setAttribute("aria-label", "正在查資料");
      waiting.innerHTML = "<i></i><i></i><i></i>";
      log.append(waiting);
      log.scrollTop = log.scrollHeight;
    }
    try {
      const response = await fetch(root.dataset.endpoint, { method: "POST", body: data, credentials: "same-origin" });
      if (!response.ok) throw new Error(String(response.status));
      const result = await response.json();
      waiting?.remove();
      proc?.done(true);
      add("bot", result.answer, result);
      if (result.fill) window.dispatchEvent(new CustomEvent("assistant-fill", { detail: result.fill }));  // 實習履歷頁：填進家庭生活
      history.push({ role: "user", text }, { role: "assistant", text: result.answer });
      try { sessionStorage.setItem(KEY, JSON.stringify(history.slice(-20))); } catch (e) { /* 存不了也沒關係 */ }
    } catch (error) {
      waiting?.remove();
      proc?.done(false);
      add("bot", "小助手暫時連不上，請稍後再試。");
    } finally {
      send.disabled = false;
      input.focus();
    }
  };

  // 處理過程：每一步一行（✓ 標題：摘要），有細節的可以點開看（例如查到的資料、送給 AI 的全文）。
  // 回傳 {done(ok)}，拿不到步驟回傳 null。
  const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const calm = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  async function showProcess(data) {
    const url = root.dataset.processEndpoint;
    if (!url) return null;
    let info;
    try {
      const response = await fetch(url, { method: "POST", body: data, credentials: "same-origin" });
      if (!response.ok) return null;
      info = await response.json();
    } catch (error) { return null; }
    if (!info.steps || !info.steps.length) return null;
    const box = document.createElement("div");
    box.className = "assistant__process";
    // 12-01 使用者：整塊過程要能上下收合，用箭頭圖示（不要文字），才看得出來可以收
    const head = document.createElement("button");
    head.type = "button";
    head.className = "assistant__process-head";
    head.setAttribute("aria-expanded", "true");
    const headText = document.createElement("span");
    headText.textContent = "小助手的處理過程（點一行可以看細節）";
    head.append(headText);
    head.insertAdjacentHTML("beforeend",
      '<svg class="assistant__process-chevron" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">'
      + '<path d="M6 15l6-6 6 6" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>');
    const body = document.createElement("div");
    body.className = "assistant__process-body";
    body.setAttribute("aria-live", "polite");
    head.setAttribute("aria-label", "收合或展開小助手的處理過程");
    head.addEventListener("click", () => {
      const open = head.getAttribute("aria-expanded") !== "true";
      head.setAttribute("aria-expanded", String(open));
      body.hidden = !open;
      box.classList.toggle("is-collapsed", !open);
      const count = body.querySelectorAll(".assistant__step").length;
      headText.textContent = open ? "小助手的處理過程（點一行可以看細節）" : `小助手的處理過程（${count} 步，已收起）`;
    });
    box.append(head, body);
    log.append(box);
    const line = (step, state) => {
      const item = document.createElement(step.detail ? "details" : "div");
      item.className = `assistant__step is-${state}`;
      const top = document.createElement(step.detail ? "summary" : "p");
      const title = document.createElement("b");
      title.textContent = step.title;
      const note = document.createElement("span");
      note.textContent = step.summary ? `：${step.summary}` : "";
      top.append(title, note);
      item.append(top);
      if (step.detail) {
        const pre = document.createElement("pre");
        pre.textContent = step.detail;
        item.append(pre);
      }
      body.append(item);
      log.scrollTop = log.scrollHeight;
      return { item, note };
    };
    for (const step of info.steps) {
      line(step, "done");
      if (!calm) await pause(420);
    }
    if (!info.ai) return { done() {} };
    const wait = line({ title: "送給 AI，等回答", summary: "0.0 秒" }, "running");
    const started = performance.now();
    const seconds = () => ((performance.now() - started) / 1000).toFixed(1);
    const tick = setInterval(() => { wait.note.textContent = `：${seconds()} 秒`; }, 100);
    return {
      done(ok) {
        clearInterval(tick);
        wait.item.className = `assistant__step is-${ok ? "done" : "failed"}`;
        wait.note.textContent = ok ? `：花了 ${seconds()} 秒，AI 回答了（在下面）` : `：${seconds()} 秒後沒有回應`;
      },
    };
  }
  form.addEventListener("submit", (event) => { event.preventDefault(); submit(input.value); });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); submit(input.value); }
  });
  root.querySelectorAll("[data-assistant-suggest]").forEach((chip) => {
    chip.addEventListener("click", () => { setOpen(true); submit(chip.textContent); });
  });
  root.querySelectorAll("[data-assistant-prompt]").forEach((chip) => {
    chip.addEventListener("click", () => {
      input.value = chip.textContent.trim();
      input.dispatchEvent(new Event("input"));
      if (context) context.open = false;
      input.focus({ preventScroll: true });
    });
  });
  root.querySelectorAll('[data-assistant-action][href^="#"]').forEach((link) => {
    link.addEventListener("click", () => setOpen(false));
  });
});
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能


// 引導卡片「稍後再說」：不換頁，卡片淡出後移除
try {
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-guide-snooze]").forEach((form) => {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const card = form.closest("[data-guide-card]");
      try {
        const response = await fetch(form.action, {
          method: "POST", body: new FormData(form), credentials: "same-origin",
          headers: { "X-Requested-With": "fetch" },
        });
        if (!response.ok) throw new Error(String(response.status));
        card.classList.add("is-leaving");
        setTimeout(() => card.remove(), 300);
      } catch (error) {
        form.submit();
      }
    });
  });
});
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// 聚焦：捲到畫面時，先讓校系要求一張張堆滿，再淡出，只留最重要的 3 件
try {
document.querySelectorAll("[data-focus]").forEach((root) => {
  const pieces = root.querySelectorAll(".focus__piece").length;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let timer;
  const play = () => {
    clearTimeout(timer);
    root.classList.remove("is-focused", "is-flood");
    if (reduce) { root.classList.add("is-focused"); return; }
    void root.offsetWidth; // 重新開始動畫
    root.classList.add("is-flood");
    timer = setTimeout(() => root.classList.add("is-focused"), pieces * 28 + 1400);
  };
  if ("IntersectionObserver" in window) {
    const watch = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) { play(); watch.disconnect(); }
    }, { threshold: 0.35 });
    watch.observe(root);
  } else {
    root.classList.add("is-focused");
  }
  root.querySelector("[data-focus-replay]")?.addEventListener("click", play);
});
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// 我的五年路線：點節點打開那一年的資料夾
try {
document.querySelectorAll("[data-open-year]").forEach((node) => {
  node.addEventListener("click", (event) => {
    const drawer = document.querySelector("[data-folders-drawer]");
    const tab = document.getElementById(`tab-${node.dataset.openYear}`);
    if (!drawer || !tab) return;
    event.preventDefault();
    drawer.open = true;
    tab.click();
    drawer.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  });
});
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// 好久不見：焦點留在對話框內；沒有鍵盤焦點在裡面時才自動淡出
try {
document.querySelectorAll("[data-return]").forEach((root) => {
  const closeButton = root.querySelector("[data-return-close]");
  let closing = false;
  let autoClose = null;
  const close = () => {
    if (closing) return;
    closing = true;
    clearTimeout(autoClose);
    root.classList.add("is-leaving");
    document.querySelector("[data-journey-home]")?.classList.remove("is-waiting");
    setTimeout(() => {
      document.removeEventListener("keydown", onKey);
      root.remove();
      document.getElementById("route-title")?.focus();
    }, 600);
  };
  function onKey(event) {
    if (event.key === "Escape") { event.preventDefault(); close(); return; }
    if (event.key === "Tab") {
      const focusable = [...root.querySelectorAll("button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])")]
        .filter((node) => !node.hidden && !node.disabled);
      if (!focusable.length) return;
      const at = focusable.indexOf(document.activeElement);
      event.preventDefault();
      const next = event.shiftKey ? (at <= 0 ? focusable.length - 1 : at - 1) : (at + 1) % focusable.length;
      focusable[next].focus();
    }
  }
  const scheduleAutoClose = () => {
    autoClose = setTimeout(() => {
      if (root.contains(document.activeElement)) scheduleAutoClose();
      else close();
    }, 4500);
  };
  const number = root.querySelector("[data-count-to]");
  const target = Number(number.dataset.countTo) || 0;
  if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    const start = performance.now();
    const tick = (time) => {
      const t = Math.min(1, (time - start) / 1000);
      number.textContent = Math.round(target * (1 - Math.pow(1 - t, 3)));
      if (t < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }
  closeButton.addEventListener("click", close);
  document.addEventListener("keydown", onKey);
  root.querySelector("[data-return-close]").focus();
  scheduleAutoClose();
});
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// 小人物：沿著路線從專一走到今年；點路邊的地方，走過去再進入
try {
document.querySelectorAll("[data-walker]").forEach((walker) => {
  const svg = walker.ownerSVGElement;
  const notifyWalked = () => {
    document.documentElement.dataset.journeyWalked = "true";
    document.dispatchEvent(new CustomEvent("journey:walked"));
  };
  if (!svg) return;
  if (svg.getBoundingClientRect().width === 0) { notifyWalked(); return; }  // 手機版不顯示這張圖
  const route = svg.querySelector(".route-map__walked");
  const home = walker.closest("[data-journey-home]");
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const grade = Number(walker.dataset.grade) || 1;
  const stops = [100, 300, 500, 700, 900];
  const total = route.getTotalLength();
  // 路線上 x 最接近某個值的位置（二分搜尋）
  const lengthAtX = (x) => {
    let lo = 0, hi = total;
    for (let i = 0; i < 30; i += 1) { const mid = (lo + hi) / 2; if (route.getPointAtLength(mid).x < x) lo = mid; else hi = mid; }
    return lo;
  };
  const place = (point) => walker.setAttribute("transform", `translate(${point.x} ${point.y - 24})`);
  let current = { x: 100, y: 140 };
  place(current);

  const end = lengthAtX(stops[grade - 1]);
  let seen = false;
  try { seen = sessionStorage.getItem("journey-walked") === "1"; } catch (e) { /* 讀不到就當沒看過 */ }
  const finish = () => {
    walker.classList.remove("is-walking");
    current = route.getPointAtLength(end);
    place(current);
    notifyWalked();
  };
  const walk = () => {
    if (reduce || seen || grade === 1) { finish(); return; }
    walker.classList.add("is-walking");
    const start = performance.now();
    const duration = 900 + (grade - 1) * 450;
    const step = (time) => {
      const t = Math.min(1, (time - start) / duration);
      const eased = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
      current = route.getPointAtLength(end * eased);
      place(current);
      if (t < 1) requestAnimationFrame(step); else finish();
    };
    requestAnimationFrame(step);
    try { sessionStorage.setItem("journey-walked", "1"); } catch (e) { /* 存不了也沒關係 */ }
  };
  // 「好久不見」播放中就等它關掉再走
  if (home && home.classList.contains("is-waiting")) {
    const watch = new MutationObserver(() => { if (!home.classList.contains("is-waiting")) { watch.disconnect(); setTimeout(walk, 300); } });
    watch.observe(home, { attributes: true, attributeFilter: ["class"] });
  } else {
    setTimeout(walk, 300);
  }

  svg.querySelectorAll("[data-place]").forEach((spot) => {
    spot.addEventListener("click", (event) => {
      if (reduce || event.metaKey || event.ctrlKey || event.shiftKey) return;
      event.preventDefault();
      spot.classList.add("is-target");
      walker.classList.add("is-walking");
      // 從現在的位置走到小島上（直線補間），到了再換頁
      const from = { ...current };
      const to = { x: Number(spot.dataset.x), y: Number(spot.dataset.y) };
      const start = performance.now();
      const step = (time) => {
        const t = Math.min(1, (time - start) / 650);
        const e = 1 - Math.pow(1 - t, 2);
        current = { x: from.x + (to.x - from.x) * e, y: from.y + (to.y - from.y) * e };
        place(current);
        if (t < 1) requestAnimationFrame(step); else setTimeout(() => { window.location.href = spot.getAttribute("href"); }, 150);
      };
      requestAnimationFrame(step);
    });
  });
});
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// ---------- 五年拼圖桌（試用版） ----------
// 一筆資料＝一片拼圖，位置與角度由伺服器依資料 id 算好；這裡只負責：點一片看說明、新的片落下、
// 「做拼圖」按鈕的動畫，以及小助手把所有片拼到中間再去自傳頁。
try {
(() => {
  const table = document.querySelector("[data-ptable]");
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const plainClick = (event) => !(event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button > 0);

  // 「做拼圖」：從按鈕彈出一片，轉正、放大飛向桌子，約 0.8 秒後才去填寫頁
  const template = document.querySelector("[data-make-template]");
  document.querySelectorAll("[data-make-piece]").forEach((button) => {
    button.addEventListener("click", (event) => {
      if (reduce || !template || !plainClick(event) || !button.animate) return;
      event.preventDefault();
      const href = button.getAttribute("href");
      const fly = template.content.firstElementChild.cloneNode(true);
      document.body.appendChild(fly);
      const from = button.getBoundingClientRect();
      const box = (table || button).getBoundingClientRect();
      const size = 84;
      const sx = from.left + from.width / 2 - size / 2;
      const sy = from.top + from.height / 2 - size / 2;
      // 目標：桌子中間（桌子不在畫面內就停在按鈕下方一點）
      const visible = table && box.top < window.innerHeight && box.bottom > 0;
      const ex = visible ? box.left + box.width / 2 - size / 2 : sx;
      const ey = visible ? Math.min(box.top + box.height / 2, window.innerHeight - size) - size / 2 : sy + 120;
      fly.animate([
        { transform: `translate(${sx}px, ${sy}px) scale(.25) rotate(-35deg)`, opacity: 0 },
        { transform: `translate(${sx}px, ${sy - 46}px) scale(.8) rotate(-12deg)`, opacity: 1, offset: 0.3 },
        { transform: `translate(${ex}px, ${ey}px) scale(1.35) rotate(0deg)`, opacity: 1 },
      ], { duration: 800, easing: "cubic-bezier(.3,.7,.2,1)", fill: "forwards" });
      setTimeout(() => { window.location.href = href; }, 820);
    });
  });

  if (!table) return;
  const pieces = [...table.querySelectorAll("[data-table-piece]")];

  // 點一片：小浮層顯示類別、年級、資料標題（不跳頁）
  const tip = table.querySelector("[data-table-tip]");
  let active = null;
  const hideTip = () => {
    if (active) active.classList.remove("is-active");
    active = null;
    if (tip) tip.hidden = true;
  };
  pieces.forEach((piece) => {
    piece.addEventListener("click", (event) => {
      event.stopPropagation();
      if (!tip || table.classList.contains("is-assembling")) return;
      if (active === piece) { hideTip(); return; }
      hideTip();
      active = piece;
      piece.classList.add("is-active");
      tip.innerHTML = "";
      const head = document.createElement("small");
      head.textContent = piece.dataset.tip;
      const title = document.createElement("b");
      title.textContent = piece.dataset.tipTitle || "（沒有標題）";
      tip.append(head, title);
      const t = table.getBoundingClientRect();
      const p = piece.getBoundingClientRect();
      tip.hidden = false;
      // 依浮層實際寬度的一半夾住水平位置，才不會被桌邊切掉
      const half = Math.min(tip.offsetWidth / 2 + 8, t.width / 2);
      const x = Math.min(Math.max(p.left + p.width / 2 - t.left, half), t.width - half);
      const below = p.top - t.top < t.height * 0.3;
      tip.style.left = `${x}px`;
      tip.style.top = `${(below ? p.bottom : p.top) - t.top}px`;
      tip.classList.toggle("is-below", below);
    });
  });
  document.addEventListener("click", hideTip);
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") hideTip(); });

  // 新的片落下：和這個分頁上次看到的 id 清單比對（第一次來不播，只記下來）
  const KEY = "journey-table";
  const ids = pieces.map((piece) => piece.dataset.tablePiece);
  let before = null;
  try { before = JSON.parse(sessionStorage.getItem(KEY) || "null"); } catch (e) { before = null; }
  try { sessionStorage.setItem(KEY, JSON.stringify(ids)); } catch (e) { /* 存不了也沒關係 */ }
  if (Array.isArray(before) && !reduce) {
    const fresh = pieces.filter((piece) => !before.includes(piece.dataset.tablePiece));
    if (fresh.length) {
      // 一片一片落下，但全部最多約 1.5 秒播完（片很多時間隔縮短）
      const step = Math.min(110, 1500 / fresh.length);
      fresh.forEach((piece, n) => { piece.style.setProperty("--delay", `${Math.round(n * step)}ms`); piece.classList.add("is-waiting"); });
      const drop = () => fresh.forEach((piece) => {
        piece.classList.remove("is-waiting");
        piece.classList.add("is-dropping");
        piece.addEventListener("animationend", () => piece.classList.remove("is-dropping"), { once: true });
      });
      // 等桌子捲進畫面才落下，免得在看不到的地方播完
      if ("IntersectionObserver" in window) {
        const watch = new IntersectionObserver((entries) => {
          if (entries.some((entry) => entry.isIntersecting)) { watch.disconnect(); setTimeout(drop, 150); }
        }, { threshold: 0.35 });
        watch.observe(table);
      } else {
        drop();
      }
    }
  }

  // 小助手拼好拼圖：所有片依序飛到桌子中央排成長方形，整塊發光，再去自傳頁
  const assemble = document.querySelector("[data-assemble]");
  if (!assemble) return;
  // 按鈕本身是連到自傳頁的連結：沒有 JS、減少動態效果或動畫出錯時，照常換頁
  const animateAssembly = (go) => {
    try {
      if (assemble.dataset.busy) return;
      assemble.dataset.busy = "1";
      assemble.setAttribute("aria-disabled", "true");
      hideTip();
      const helper = table.querySelector("[data-table-helper]");
      if (helper) helper.hidden = false;
      table.scrollIntoView({ block: "center", behavior: "smooth" });

      const sceneW = Number(table.dataset.sceneW);
      const sceneH = Number(table.dataset.sceneH);
      const rect = table.getBoundingClientRect();
      const unit = Math.min(rect.width * 0.64 / sceneW, rect.height * 0.62 / sceneH);  // 圖上 1 單位＝幾 px
      if (!(unit > 0)) { go(); return; }
      const ox = rect.width / 2 - sceneW * unit / 2;
      const oy = rect.height / 2 - sceneH * unit / 2;
      const frame = table.querySelector("[data-assembled-frame]");
      if (frame) Object.assign(frame.style, { left: `${ox}px`, top: `${oy}px`, width: `${sceneW * unit}px`, height: `${sceneH * unit}px` });

      // 全部片在 1.5～2.5 秒內飛完：片越多間隔越短
      const move = 600;
      const stagger = Math.min(160, Math.max(6, (1700 - move) / Math.max(pieces.length - 1, 1)));
      setTimeout(() => {
        try {
          table.classList.add("is-assembling");
          pieces.forEach((piece, i) => {
            // 片的中心點在 left/top（CSS 用 translate(-50%,-50%) 置中），算出要移多少、放大幾倍
            const dx = ox + Number(piece.dataset.cx) * unit - piece.offsetLeft;
            const dy = oy + Number(piece.dataset.cy) * unit - piece.offsetTop;
            const scale = Number(piece.dataset.bw) * unit / (piece.offsetWidth || 1);
            piece.style.transitionDelay = `${i * stagger}ms`;
            piece.style.zIndex = String(2 + Math.min(i, 97));  // 上限 99：整張圖（200）和小助手泡泡（210）永遠在最上面
            piece.style.transform = `translate(${dx}px, ${dy}px) translate(-50%, -50%) scale(${scale}) rotate(0deg)`;
            piece.classList.add("is-placed");
          });
          const done = 300 + (pieces.length - 1) * stagger + move;
          setTimeout(() => table.classList.add("is-assembled"), done - 250);
          setTimeout(go, done + 900);
        } catch (error) {
          go();
        }
      }, 350);
    } catch (error) {
      go();
    }
  };
  assemble.addEventListener("journey:assemble", (event) => {
    if (reduce || !pieces.length || assemble.dataset.busy) return;
    event.preventDefault();
    animateAssembly(event.detail.complete);
  });
  assemble.addEventListener("click", (event) => {
    if (reduce || !pieces.length || !plainClick(event)) return;
    event.preventDefault();
    animateAssembly(() => window.location.assign(assemble.href));
  });
})();
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// 學期照片：選好檔案就直接上傳
try {
document.querySelectorAll("[data-photo-form]").forEach((form) => {
  const input = form.querySelector("[data-photo-input]");
  form.querySelector("[data-photo-submit]").hidden = true;
  input.addEventListener("change", () => { if (input.files.length) form.submit(); });
});
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// ---------- 網頁導覽：一步一步指出畫面上的功能 ----------
// 頁面上有 data-tour="一句話" data-tour-order="1" 的元素就是步驟；看不到的元素（例如手機版隱藏）自動略過。
// 第一次進一頁在小助手旁提示，點選後才播放；Esc、點暗處結束，← → 換步。
try {
(() => {
  const page = document.body.dataset.page || "page";
  if (page === "error-page" || page === "upload-too-large") return;
  const steps = () => [...document.querySelectorAll("[data-tour]")]
    .filter((el) => el.getClientRects().length && el.getBoundingClientRect().width > 0)
    .sort((a, b) => (Number(a.dataset.tourOrder) || 99) - (Number(b.dataset.tourOrder) || 99));
  const startButton = document.querySelector("[data-tour-start]");
  const assistant = document.querySelector("[data-assistant]");
  const launcher = assistant?.querySelector(".assistant__toggle");
  const assistantTour = assistant?.querySelector("[data-assistant-tour]");
  const dismissKey = `tour-dismissed:${assistant?.dataset.user || ""}:${window.location.pathname || page}`;
  if (startButton && steps().length) startButton.hidden = false;

  let layer = null;
  let index = 0;
  let list = [];
  let returnFocus = null;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  // 學生端 v2 導覽外觀（暗底加亮框、玻璃說明卡）：第一次用到時才載入 tour.css，老師頁也一樣
  const loadStyle = () => {
    if (document.getElementById("tour-v2-css")) return;
    const self = document.querySelector('script[src*="js/components.js"]');
    if (!self) return;
    const link = document.createElement("link");
    link.id = "tour-v2-css";
    link.rel = "stylesheet";
    link.href = self.src.replace(/js\/components\.js.*$/, "css/student-v2/tour.css");
    document.head.appendChild(link);
  };

  const place = () => {
    if (!layer) return;
    const rect = list[index].getBoundingClientRect();
    const pad = 8;
    const spot = layer.querySelector(".tour__spot");
    spot.style.top = `${rect.top - pad}px`;
    spot.style.left = `${rect.left - pad}px`;
    spot.style.width = `${rect.width + pad * 2}px`;
    spot.style.height = `${rect.height + pad * 2}px`;
    const card = layer.querySelector(".tour__card");
    const below = rect.bottom + 16 + card.offsetHeight < window.innerHeight;
    const top = below ? rect.bottom + 16 : rect.top - card.offsetHeight - 16;
    card.style.top = `${Math.min(Math.max(12, top), window.innerHeight - card.offsetHeight - 12)}px`;
    card.style.left = `${Math.min(Math.max(12, rect.left), window.innerWidth - card.offsetWidth - 12)}px`;
  };
  const close = () => {
    if (!layer) return;
    layer.remove();
    layer = null;
    document.removeEventListener("keydown", onKey);
    window.removeEventListener("resize", place);
    window.removeEventListener("scroll", place);
    if (returnFocus && returnFocus.focus) returnFocus.focus();
  };
  const go = (next) => {
    if (next < 0) return;
    if (next >= list.length) { close(); showWhereTourLives("done"); return; }
    index = next;
    const target = list[index];
    target.scrollIntoView({ block: "center", behavior: reduce ? "auto" : "smooth" });
    layer.querySelector(".tour__text").textContent = target.dataset.tour;
    // 12-01：這頁有錄好的滑鼠操作動畫（menu_guide），第一步先播給使用者看；之後的步驟收起來，說明卡不要太大
    const media = layer.querySelector(".tour__media");
    const gif = document.body.dataset.guideGif;
    media.replaceChildren();
    if (gif && index === 0) {
      const img = document.createElement("img");
      img.className = "tour__gif";
      img.src = gif;
      img.alt = "這一頁的滑鼠操作動畫";
      img.addEventListener("load", () => place());
      media.append(img);
      if (document.body.dataset.guideUrl) {
        const more = document.createElement("a");
        more.className = "tour__gif-link";
        more.href = document.body.dataset.guideUrl;
        more.textContent = "看所有選單的操作動畫";
        media.append(more);
      }
    }
    layer.querySelector(".tour__count").textContent = `${index + 1}／${list.length}`;
    layer.querySelector("[data-tour-prev]").hidden = index === 0;
    layer.querySelector("[data-tour-next]").textContent = index === list.length - 1 ? "完成" : "下一步 →";
    place();
    setTimeout(place, 400);
    layer.querySelector("[data-tour-next]").focus();
  };
  function onKey(event) {
    if (event.key === "Tab" && layer) {
      // 焦點只在導覽卡片的按鈕之間循環，不會跑到被遮住的頁面
      const buttons = [...layer.querySelectorAll("button")].filter((b) => !b.hidden);
      const at = buttons.indexOf(document.activeElement);
      event.preventDefault();
      const next = event.shiftKey ? (at <= 0 ? buttons.length - 1 : at - 1) : (at + 1) % buttons.length;
      buttons[next].focus();
      return;
    }
    if (event.key === "Escape") { close(); showWhereTourLives("skip"); }  // 12-02 第二輪：Esc 離開也說收在哪
    if (event.key === "ArrowRight") go(index + 1);
    if (event.key === "ArrowLeft") go(index - 1);
  }
  const start = () => {
    list = steps();
    if (!list.length) return;
    close();
    removeInvite();
    loadStyle();
    returnFocus = document.activeElement;
    layer = document.createElement("div");
    layer.className = "tour";
    layer.setAttribute("role", "dialog");
    layer.setAttribute("aria-modal", "true");
    layer.setAttribute("aria-label", "網頁導覽");
    layer.innerHTML = '<div class="tour__spot"></div>'
      + '<div class="tour__card"><div class="tour__media"></div><p class="tour__count"></p><p class="tour__text" aria-live="polite"></p>'
      + '<div class="tour__actions">'
      + '<button type="button" class="tour__skip" data-tour-close>略過</button><span class="tour__gap"></span>'
      + '<button type="button" class="tour__prev" data-tour-prev>← 上一步</button>'
      + '<button type="button" class="tour__next" data-tour-next>下一步 →</button></div></div>';
    document.body.appendChild(layer);
    layer.querySelector("[data-tour-close]").addEventListener("click", () => { close(); showWhereTourLives("skip"); });
    layer.querySelector("[data-tour-prev]").addEventListener("click", () => go(index - 1));
    layer.querySelector("[data-tour-next]").addEventListener("click", () => go(index + 1));
    // 點暗處（說明卡以外）就離開
    layer.addEventListener("click", (event) => { if (!event.target.closest(".tour__card")) { close(); showWhereTourLives("skip"); } });
    document.addEventListener("keydown", onKey);
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, { passive: true });
    go(0);
  };
  // 第一次進這一頁：不直接蓋住畫面，上方出現一條小提示，要看才播
  let invite = null;
  let inviteObserver = null;
  let inviteSizeObserver = null;
  // 測試報告 T04／準則 M4、A2（2026-11-25）：泡泡不能蓋住按鈕、連結、輸入框與手機底部功能列。
  // 依序試「小助手上方 → 小助手左邊 → 小助手下方」，三處都會蓋到東西就這頁不問，留到下一個有空位的頁面。
  // 11-26：也不能蓋住標題（手機功能開關頁曾蓋住第三個開關的標題），所以 h1～h4、legend 也算
  const INVITE_BLOCKERS = 'a[href], button, input:not([type="hidden"]), select, textarea, summary, label, [role="button"], [draggable="true"], .sv2-tabbar, h1, h2, h3, h4, legend';
  const inviteBlockers = (bubble) => [...document.querySelectorAll(INVITE_BLOCKERS)]
    .filter((el) => !bubble.contains(el) && !el.closest("[data-assistant], .tour"))
    .map((el) => {
      if (!el.matches("h1, h2, h3, h4, legend")) return el.getBoundingClientRect();
      // 標題是整排寬的區塊，只算字實際占的範圍，不然右邊空白處也不能放
      const range = document.createRange();
      range.selectNodeContents(el);
      return range.getBoundingClientRect();
    })
    .filter((b) => b.width > 0 && b.height > 0 && b.bottom > 0 && b.top < window.innerHeight
      && b.right > 0 && b.left < window.innerWidth);
  const placeInvite = () => placeBubble(invite);
  // 小助手旁的泡泡共用這個找位置的規則：導覽邀請與各頁介紹（assistant-intro.js）
  // anyway＝真的沒有空位時，改放蓋住最少的地方（會自己收起來的泡泡才可以用）
  window.placeAssistantBubble = (bubble, anyway = false, anchor = launcher) => { loadStyle(); return placeBubble(bubble, anyway, anchor); };
  function placeBubble(invite, anyway = false, anchor = launcher) {
    if (!invite || !anchor) return false;
    const box = anchor.getBoundingClientRect();
    const viewport = window.visualViewport;
    const minX = (viewport?.offsetLeft ?? 0) + 12;
    const minY = (viewport?.offsetTop ?? 0) + 12;
    const maxX = minX + (viewport?.width ?? document.documentElement.clientWidth) - 24;
    const maxY = minY + (viewport?.height ?? window.innerHeight) - 24;
    invite.style.maxWidth = `${Math.max(0, maxX - minX)}px`;
    const { offsetWidth: width, offsetHeight: height } = invite;
    const anchorX = (box.left + box.right) / 2;
    const anchorY = (box.top + box.bottom) / 2;
    const besideX = Math.max(minX, Math.min(maxX - width, anchorX - width + 22));
    const spots = [
      { placement: "above", left: besideX, top: box.top - 8 - height },
      { placement: "left", left: box.left - 10 - width, top: anchorY - height / 2 },
      { placement: "below", left: besideX, top: box.bottom + 8 },
    ].filter((s) => s.left >= minX && s.left + width <= maxX + 12 && s.top >= minY && s.top + height <= maxY + 12);
    const blockers = inviteBlockers(invite);
    const gap = 4;
    const covered = (s) => blockers.reduce((sum, b) => sum + Math.max(0, Math.min(b.right, s.left + width) - Math.max(b.left, s.left))
      * Math.max(0, Math.min(b.bottom, s.top + height) - Math.max(b.top, s.top)), 0);
    const spot = spots.find((s) => !blockers.some((b) => b.right > s.left - gap && b.left < s.left + width + gap
      && b.bottom > s.top - gap && b.top < s.top + height + gap))
      || (anyway ? spots.sort((a, b) => covered(a) - covered(b))[0] : null);
    if (!spot) return false;
    invite.dataset.placement = spot.placement;
    invite.style.left = `${spot.left}px`;
    invite.style.top = `${spot.top}px`;
    invite.style.setProperty("--tour-invite-tail-x", `${Math.max(12, Math.min(width - 12, anchorX - spot.left))}px`);
    return true;
  }
  // 版面變了（視窗縮放、小助手移動）就重新找位置，找不到空位就收起來
  const replaceInvite = () => { if (invite && !placeInvite()) removeInvite(); };
  // 使用者開始捲動就收起邀請，不跟著畫面蓋住後面的內容；之後仍可從小助手的「本頁導覽」開
  let inviteScrollStart = 0;
  const onInviteScroll = () => { if (Math.abs(window.scrollY - inviteScrollStart) > 24) removeInvite(); };
  function removeInvite() {
    if (!invite) return;
    invite.remove();
    invite = null;
    inviteObserver?.disconnect();
    inviteObserver = null;
    inviteSizeObserver?.disconnect();
    inviteSizeObserver = null;
    window.removeEventListener("resize", replaceInvite);
    window.removeEventListener("scroll", onInviteScroll);
    window.visualViewport?.removeEventListener("resize", replaceInvite);
    window.visualViewport?.removeEventListener("scroll", replaceInvite);
  }
  // 設計評審 X1（2026-11-25）：「需要導覽嗎？」每個帳號只主動問一次（第一個有導覽的頁面），
  // 之後每頁都還能從小助手的「本頁導覽」或「?」自己打開，不再每頁跳出來蓋住底部按鈕。
  const offeredKey = `tour-offered:${assistant?.dataset.user || ""}`;
  const declined = () => {
    try { return localStorage.getItem(dismissKey) === "1" || localStorage.getItem(offeredKey) === "1"; } catch (e) { return true; }
  };
  // 2026-11-26 使用者：按過一次「不用」就不要再問，並告訴他導覽收在右上角頭像選單（登出那附近）。
  // 記在伺服器（換網址、換電腦也不會再問）；送不出去時至少還有上面的瀏覽器記錄。
  const rememberDeclined = () => {
    const url = assistant?.dataset.tourDeclinedUrl;
    const token = assistant?.querySelector("[name=csrf_token]")?.value
      || document.querySelector("[name=csrf_token]")?.value || "";
    if (!url) return;
    const data = new FormData();
    data.append("csrf_token", token);
    fetch(url, { method: "POST", body: data, credentials: "same-origin" }).catch(() => {});
    assistant.setAttribute("data-tour-quiet", "");
  };
  // 12-02 使用者：「導完之後，他會說我收在哪裡、你可以從哪裡點開」。原本只有按「不用」才說，而且 9 秒自己消失；
  // 現在按「不用」、按「完成」、按「略過」都會說，而且要學生自己按「知道了」才關（教東西放在哪裡的提示不自動關）。
  const showWhereTourLives = (kind = "declined") => {
    document.querySelectorAll(".tour-where").forEach((old) => old.remove());
    const heading = [...document.querySelectorAll("[data-tour-heading]")].find((el) => el.offsetParent !== null);
    const avatar = [...document.querySelectorAll(".account-menu__button")].find((el) => el.offsetParent !== null);
    const anchor = heading || avatar;
    const first = { declined: "好，之後不會再問。", done: "導覽結束。", skip: "已略過導覽。" }[kind] || "導覽結束。";
    const where = heading
      ? "之後想再看：點標題旁的<b>「▶ 這頁怎麼用」</b>。"
      : "之後想再看：點右上角<b>頭像</b>（登出那裡）→「看這頁的導覽」。";
    const note = document.createElement("div");
    note.className = "tour-where";
    note.setAttribute("role", "status");
    note.innerHTML = `<p>${first}</p><p>${where}</p>` + '<button type="button" class="tour-where__ok">知道了</button>';
    document.body.appendChild(note);
    if (anchor) {
      const rect = anchor.getBoundingClientRect();
      note.style.top = `${Math.round(rect.bottom + 10)}px`;
      note.style.right = `${Math.max(12, Math.round(window.innerWidth - rect.right))}px`;
      anchor.classList.add("tour-where-flash");
      setTimeout(() => anchor.classList.remove("tour-where-flash"), 2400);
    }
    const ok = note.querySelector(".tour-where__ok");
    ok.addEventListener("click", () => note.remove());
    ok.focus({ preventScroll: true });
  };
  const offer = () => {
    if (!launcher || assistant.hasAttribute("data-tour-quiet") || assistant.classList.contains("is-open") ||
        !steps().length || layer || invite || declined()) return;
    // 11-30 W07：手機學生頁的小助手圓鈕併進底部列選單（看不到圓鈕）→ 不跳邀請，也不記「問過」；
    // 導覽入口仍在帳號選單「看這頁的導覽」與小助手視窗裡
    if (!launcher.getClientRects().length) return;
    loadStyle();
    // tour.css 是第一次用到才載入；還沒載完時泡泡沒有樣式、量不出真正大小，等載完再找位置
    const css = document.getElementById("tour-v2-css");
    if (css && !css.sheet && !offer.waiting) {
      offer.waiting = true;
      const retry = () => { offer.waiting = false; offer(); };
      css.addEventListener("load", retry, { once: true });
      css.addEventListener("error", retry, { once: true });
      return;
    }
    if (offer.waiting) return;
    invite = document.createElement("div");
    invite.className = "tour-invite tour-invite--assistant";
    invite.setAttribute("role", "group");
    invite.setAttribute("aria-label", "本頁導覽邀請");
    invite.innerHTML = '<span class="tour-invite__question"></span><span class="tour-invite__actions">'
      + '<button type="button" class="tour-invite__go" data-tour-invite-go>導覽</button>'
      + '<button type="button" class="tour-invite__no" data-tour-invite-no>不用</button></span>';
    // R14（走查 B 批）：字縮短成一句，不再帶頁名，泡泡才不會又寬又蓋住內容
    invite.querySelector(".tour-invite__question").textContent = "需要導覽這一頁嗎？";
    invite.style.visibility = "hidden";
    document.body.appendChild(invite);
    if (!placeInvite()) {   // 這頁沒有不蓋到按鈕的空位：不問、也不記「問過」，下一頁再試
      invite.remove();
      invite = null;
      return;
    }
    invite.style.visibility = "";
    try { localStorage.setItem(offeredKey, "1"); } catch (e) { /* 存不了就照舊每頁問 */ }
    inviteScrollStart = window.scrollY;
    inviteObserver = new MutationObserver(replaceInvite);
    inviteObserver.observe(launcher, { attributes: true, attributeFilter: ["style"] });
    if (window.ResizeObserver) {
      inviteSizeObserver = new ResizeObserver(replaceInvite);
      inviteSizeObserver.observe(invite);
    }
    window.addEventListener("resize", replaceInvite);
    window.addEventListener("scroll", onInviteScroll, { passive: true });
    window.visualViewport?.addEventListener("resize", replaceInvite);
    window.visualViewport?.addEventListener("scroll", replaceInvite);
    invite.querySelector("[data-tour-invite-go]").addEventListener("click", () => { launcher.focus(); start(); });
    invite.querySelector("[data-tour-invite-no]").addEventListener("click", () => {
      removeInvite();
      launcher.focus();
      try { localStorage.setItem(dismissKey, "1"); } catch (e) { /* 存不了也沒關係 */ }
      rememberDeclined();
      showWhereTourLives();
    });
  };
  assistant?.addEventListener("assistant-visibility", event => { if (event.detail) removeInvite(); });
  if (assistantTour && steps().length) {
    assistantTour.hidden = false;
    assistantTour.addEventListener("click", () => {
      assistant.dispatchEvent(new CustomEvent("assistant-set-open", { detail: false }));
      launcher.focus();
      start();
    });
  }
  if (startButton) startButton.addEventListener("click", start);
  // 2026-11-26 使用者：老師、科辦「不知道怎麼操作」。「需要導覽嗎？」每個帳號只問一次，之後入口藏在帳號選單裡；
  // 教職員版型（.topbar）每頁標題旁放一顆看得到的「這頁怎麼用」，一按就播這頁的導覽。
  const workTitle = document.querySelector(".topbar") && document.querySelector(".work-heading h1");
  if (workTitle && steps().length && !workTitle.querySelector("[data-tour-heading]")) {
    const howto = document.createElement("button");
    howto.type = "button";
    howto.className = "button button--small button--line";
    howto.dataset.tourHeading = "";
    howto.textContent = "▶ 這頁怎麼用";
    howto.title = "一步一步帶你看這頁要按哪裡";
    howto.style.cssText = "margin-left:.6rem;vertical-align:middle;font-size:var(--fs-sm, .875rem);";
    howto.addEventListener("click", start);
    workTitle.append(howto);
  }
  document.querySelectorAll("[data-tour-replay]").forEach((button) => button.addEventListener("click", () => {
    window.location.href = button.dataset.tourReplayUrl || "/student/dashboard";
  }));
  // 從「怎麼操作」按「重看導覽」（?tour=1）直接播；第一次來只出現邀請。首頁要等「好久不見」那一幕關掉、小人物走完
  if (new URLSearchParams(window.location.search || "").get("tour") === "1") {
    start();
  } else if (page === "student-dashboard") {
    if (!declined()) {
      const waitForWalker = () => {
        if (document.documentElement.dataset.journeyWalked === "true") { offer(); return; }
        let started = false;
        let fallback = null;
        const begin = () => {
          if (started) return;
          started = true;
          clearTimeout(fallback);
          document.removeEventListener("journey:walked", begin);
          offer();
        };
        document.addEventListener("journey:walked", begin, { once: true });
        fallback = setTimeout(begin, 6000);
      };
      const wait = () => {
        if (document.querySelector("[data-return]")) setTimeout(wait, 500);
        else waitForWalker();
      };
      wait();
    }
  } else if (page !== "help" && page !== "student-welcome" && !declined()) {   // 歡迎頁本身就是導覽，不再疊一個邀請（S1）
    setTimeout(offer, 900);
  }
})();
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// 字體大小切換（partials/nav.html 的 font_switch）：小／中／大，記在這台瀏覽器；「中」是預設，不另外存
try {
(() => {
  const root = document.documentElement;
  const current = () => root.getAttribute("data-font-size") || "md";
  const sync = () => document.querySelectorAll("[data-font-size-set]").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.fontSizeSet === current()));
  });
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-font-size-set]");
    if (!button) return;
    const size = button.dataset.fontSizeSet;
    if (size === "md") root.removeAttribute("data-font-size");
    else root.setAttribute("data-font-size", size);
    try {
      if (size === "md") localStorage.removeItem("font-size");
      else localStorage.setItem("font-size", size);
    } catch (error) { /* 存不了也沒關係，這次瀏覽仍會套用 */ }
    sync();
  });
  sync();
})();
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// 學生頂端列的開合選單（partials/nav.html）：手機的「選單」和帳號選單。
// 按鈕 data-menu-toggle＋aria-controls 指到面板；帳號面板用 hidden，主選單交給 CSS 看 aria-expanded。
// Esc 關閉並回到按鈕、點外面或焦點離開就關；面板裡按了連結／導覽就關（字體大小可以連續調，不關）。
try {
(() => {
  const toggles = [...document.querySelectorAll("[data-menu-toggle]")];
  if (!toggles.length) return;
  const panelOf = (toggle) => document.getElementById(toggle.getAttribute("aria-controls"));
  const isOpen = (toggle) => toggle.getAttribute("aria-expanded") === "true";
  const setOpen = (toggle, open) => {
    toggle.setAttribute("aria-expanded", String(open));
    const panel = panelOf(toggle);
    if (panel && panel.classList.contains("account-menu__panel")) {
      panel.hidden = !open;
      if (open) fitToScreen(panel);
    }
  };
  // 12-01 學弟妹測試：維護中紅框把頂端列往下推，帳號選單底部（登出）跑到畫面外按不到。
  // 打開時依面板離畫面頂端的距離算最大高度，底部一定在畫面內，選單內可以捲到「登出」。
  const fitToScreen = (panel) => requestAnimationFrame(() => {
    panel.style.maxHeight = "";
    const top = panel.getBoundingClientRect().top;
    const room = Math.floor((window.visualViewport ? window.visualViewport.height : window.innerHeight) - top - 12);
    if (room > 120 && panel.scrollHeight > room) {
      panel.style.maxHeight = `${room}px`;
      panel.style.overflowY = "auto";
    }
  });
  const inside = (toggle, node) => toggle.contains(node) || (panelOf(toggle) && panelOf(toggle).contains(node));
  toggles.forEach((toggle) => {
    toggle.addEventListener("click", () => {
      const open = !isOpen(toggle);
      toggles.forEach((other) => { if (other !== toggle && isOpen(other)) setOpen(other, false); });
      setOpen(toggle, open);
    });
    const panel = panelOf(toggle);
    if (!panel) return;
    panel.addEventListener("click", (event) => {
      if (event.target.closest("a, [data-tour-start]")) setOpen(toggle, false);
    });
    panel.addEventListener("focusout", (event) => {
      if (isOpen(toggle) && event.relatedTarget && !inside(toggle, event.relatedTarget)) setOpen(toggle, false);
    });
  });
  document.addEventListener("click", (event) => {
    toggles.forEach((toggle) => { if (isOpen(toggle) && !inside(toggle, event.target)) setOpen(toggle, false); });
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    toggles.forEach((toggle) => {
      if (!isOpen(toggle)) return;
      const hadFocus = inside(toggle, document.activeElement);
      setOpen(toggle, false);
      if (hadFocus) toggle.focus();
    });
  });
})();
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// 獎懲記錄貼上（組員版）：從學校網頁複製表格時，剪貼簿有 HTML，轉成 Tab 分隔保留欄列；純文字照瀏覽器原本行為。
try {
document.querySelectorAll("[data-award-paste]").forEach((field) => {
  field.addEventListener("paste", (event) => {
    const html = event.clipboardData && event.clipboardData.getData("text/html");
    if (!html) return;
    const doc = new DOMParser().parseFromString(html, "text/html");
    const rows = [...doc.querySelectorAll("tr")].map((row) =>
      [...row.querySelectorAll(":scope > th, :scope > td")].map((cell) => (cell.textContent || "").replace(/\s+/g, " ").trim()));
    const first = rows.findIndex((row) => row.map((cell) => cell.replace(/\s+/g, "")).includes("獎懲事由"));
    if (first < 0) return;
    const text = rows.slice(first).filter((row) => row.length).map((row) => row.join("\t")).join("\n");
    event.preventDefault();
    field.setRangeText(text, field.selectionStart, field.selectionEnd, "end");
    field.dispatchEvent(new Event("input", { bubbles: true }));
  });
});
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// ---------- 登入頁：密碼旁的眼睛，按一下顯示／隱藏 ----------
try {
document.querySelectorAll("[data-password-toggle]").forEach((button) => {
  const input = button.parentElement.querySelector("input");
  if (!input) return;
  button.addEventListener("click", (event) => {
    event.preventDefault();
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    button.setAttribute("aria-pressed", String(show));
    button.setAttribute("aria-label", show ? "隱藏密碼" : "顯示密碼");
    button.title = show ? "隱藏密碼" : "顯示密碼";
    input.focus();
  });
  // 送出前一定改回隱藏，瀏覽器才不會把密碼當一般文字記下來
  input.form?.addEventListener("submit", () => { input.type = "password"; });
});
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// ---------- 長說明收成「?」（2026-11-18 使用者要求：版面整潔，字太多的標題說明不要直接印出來）----------
// 頁面最上面（標題區）的長說明超過 48 字，整段收進一個「?」圖示，不留半句文字：圖示接在前一段文字的句尾（沒有前一段就單獨一行放在說明原本的位置），
// 點開才看完整說明；說明本身就是原本那個段落（只是先隱藏），所以文字、屬性（例如 data-registrar-note）都不變。點別處或按 Esc 收起；沒有 JavaScript 時仍然顯示完整文字。
// 只處理頁首：.work-heading 裡的段落、畢業門檻 .g2-lead／.g2-registrar 一律處理；小助手頁 .hub-note 與頁首的淡色說明 .page／.work-shell 底下的 p.muted，
// 必須出現在頁面最上方 600px 內才處理（頁面中段的備註不收，免得中間冒出孤單的圖示）。含按鈕、輸入框的段落、含連結的小字段落（麵包屑）不動；要保留完整的加 data-no-tip。
try {
(() => {
  // 2026-11-19 使用者要求：點「?」改成跳出彈跳視窗（原本是在標題下面往下展開，手機上會把內容推下去或疊在卡片上）。
  // 原本的段落仍留在原位但隱藏（沒有 JavaScript 時照常顯示完整文字）；視窗只放它的複本。Esc、點視窗外、按「關閉」都會收起並把焦點還給「?」。
  const MAX = 48;
  const TOP_LIMIT = 600;
  const always = ".work-heading p, .g2-lead, .g2-registrar";
  // 使用者自己的內容（自傳、A4、預覽、卡片與清單裡的資料）不能收進「?」：11-30 導師審閱頁的表單包在 .work-heading 裡，自傳內文被藏起來
  const userContent = ".bio-paper, .bio-paper-para, .pv-pages, .a4-page, .a4, [contenteditable], article, .record-card, .card, li, blockquote, .bio-images, [data-user-content]";
  const nearTop = ".hub-note, .page > p.muted, .work-shell > p.muted";
  let dialog = null;
  let opener = null;
  const pageTitle = () => {
    const heading = document.querySelector("main h1, h1");
    return heading ? `${heading.textContent.replace(/\?/g, "").trim()}：說明` : "說明";
  };
  const ensureDialog = () => {
    if (dialog) return dialog;
    dialog = document.createElement("dialog");
    dialog.className = "info-tip-dialog";
    dialog.setAttribute("aria-labelledby", "info-tip-dialog-title");
    dialog.innerHTML = '<div class="info-tip-dialog__head"><h2 id="info-tip-dialog-title" class="info-tip-dialog__title"></h2>' +
      '<button type="button" class="info-tip-dialog__close" aria-label="關閉說明">×</button></div><div class="info-tip-dialog__body"></div>';
    document.body.append(dialog);
    const close = () => { if (dialog.open) dialog.close(); };
    dialog.querySelector(".info-tip-dialog__close").addEventListener("click", close);
    // 點到視窗外面（::backdrop 的點擊會落在 dialog 本身）就關
    dialog.addEventListener("click", (event) => {
      if (event.target !== dialog) return;
      const box = dialog.getBoundingClientRect();
      const inside = event.clientX >= box.left && event.clientX <= box.right && event.clientY >= box.top && event.clientY <= box.bottom;
      if (!inside) close();
    });
    dialog.addEventListener("close", () => {
      if (opener) { opener.setAttribute("aria-expanded", "false"); opener.focus(); }
      document.documentElement.classList.remove("info-tip-open");
    });
    return dialog;
  };
  const openWith = (button, sources) => {
    const box = ensureDialog();
    box.querySelector(".info-tip-dialog__title").textContent = button.dataset.tipTitle || pageTitle();
    const body = box.querySelector(".info-tip-dialog__body");
    body.textContent = "";
    sources.forEach((source) => {
      // data-tip-block 是整塊說明（清單、可收合區塊），用 div 才不會被 <p> 拆壞
      const copy = document.createElement(source.matches("[data-tip-block]") ? "div" : "p");
      if (source.matches("[data-tip-block]")) copy.className = "info-tip-dialog__block";
      copy.innerHTML = source.innerHTML;          // 伺服器輸出的原文，照原樣
      body.append(copy);
    });
    opener = button;
    button.setAttribute("aria-expanded", "true");
    document.documentElement.classList.add("info-tip-open");
    if (typeof box.showModal === "function") box.showModal(); else box.setAttribute("open", "");
    box.querySelector(".info-tip-dialog__close").focus();
  };

  document.querySelectorAll(`${always}, ${nearTop}`).forEach((p, index) => {
    if (p.dataset.tipDone || p.closest("[data-no-tip], [data-tip-block]")) return;
    if (p.closest(userContent)) return;
    if (p.querySelector("button, input, form, select, textarea, time")) return;
    if (p.classList.contains("small") && p.querySelector("a")) return;   // 麵包屑、返回連結那種小段落不動
    if (p.matches(nearTop) && !p.matches(always) && p.getBoundingClientRect().top + window.scrollY > TOP_LIMIT) return;
    const text = p.textContent.trim().replace(/\s+/g, " ");
    if (text.length <= MAX) return;
    p.dataset.tipDone = "1";
    const id = p.id || `info-tip-${index}`;
    p.id = id;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "info-tip__btn";
    button.textContent = "?";
    button.setAttribute("aria-label", "看說明");
    button.title = "看說明";
    button.setAttribute("aria-haspopup", "dialog");
    button.setAttribute("aria-expanded", "false");
    // 前一個元素要略過看不見的 <script>、<style>（「我的檔案」頁的說明段落前面就有一段）
    let previous = p.previousElementSibling;
    while (previous && /^(SCRIPT|STYLE|TEMPLATE|NOSCRIPT)$/.test(previous.tagName)) previous = previous.previousElementSibling;
    // 頁首標題在 .band 裡，不在 .page 裡：前面沒有可接的標題或段落時，把問號接到頁首的 h1 後面
    const title = document.querySelector(".band h1, .work-heading h1");
    if (previous && /^(H1|H2|P)$/.test(previous.tagName) && !previous.dataset.tipHolder) {
      previous.append(" ", button);          // 接在標題或前一段句尾，不另佔一行
    } else if (title && !title.querySelector(".info-tip__btn")) {
      title.append(" ", button);
    } else {
      const row = document.createElement("p");
      row.className = "info-tip__row";
      row.append(button);
      p.before(row);
    }
    p.classList.add("info-tip__body");
    p.hidden = true;
    button._tipSources = [p];   // 後面區塊說明若接到同一個標題，會併進這份清單
    button.addEventListener("click", (event) => { event.stopPropagation(); openWith(button, button._tipSources); });
  });

  // 2026-11-30 使用者：「系統裡的小字介紹全部收進『?』，沒有『?』的頁做出來。」
  // 頁首以外（區塊裡）的小字說明也收：同一個區塊標題底下的說明合成一個「?」，接在那個標題後面；找不到標題就在說明原位放一個「?」。
  // 只收「成句的說明」（有中文標點）；資料名稱、短的狀態數字、表格與卡片裡的字、含按鈕或輸入框的段落都不動。要保留在畫面上的加 data-no-tip。
  const sectionNotes = "p.muted, p.small, p.lead, .hint, .help-text, .work-panel__head p, .section-head p, .card__desc, figcaption, header p";
  const skipInside = "[data-tip-block], .info-tip__body, .info-tip-dialog, details:not([open]), nav, .breadcrumb, .crumbs, table, .assistant, footer, [role=dialog], .notice, .alert, [role=alert], [role=status], .error, form .field, label";
  const groups = new Map();   // 標題元素 → 說明段落們
  const strays = [];
  const main = document.querySelector("main") || document.body;
  main.querySelectorAll(sectionNotes).forEach((p) => {
    if (p.dataset.tipDone || p.hidden || p.closest("[data-no-tip]") || p.closest(skipInside)) return;
    // 12-13：框裡只有這一段話（「還沒有學期回顧草稿」這種空狀態），收走會剩一個空白框，留在畫面上
    if (p.parentElement.matches(".work-panel, .panel, .card") && p.parentElement.children.length === 1) return;
    if (p.querySelector("button, input, form, select, textarea")) return;
    // 11-30 報告書截圖發現：自傳紙張裡的學生內文被當成說明收進「?」藏起來。使用者自己的內容（自傳、A4、預覽、
    // 卡片與清單裡的資料）一律不動；只有卡片的說明文字（.card__desc）照收。
    if (p.closest(userContent) && !p.matches(".card__desc")) return;
    if (p.classList.contains("small") && p.querySelector("a") && p.textContent.trim().length < 40) return;  // 麵包屑、返回連結
    const text = p.textContent.trim().replace(/\s+/g, " ");
    if (text.length < 8 || !/[，。；：、？！]/.test(text)) return;
    if (/\d/.test(text) && text.length < 26) return;                    // 「放進履歷 14 筆」這類狀態
    if (p.closest("li, .card, .chip, .tag, .badge") && text.length < 20) return;
    // 往前、往上找最近的區塊標題
    let anchor = null;
    let node = p;
    while (node && node !== main && !anchor) {
      let prev = node.previousElementSibling;
      while (prev && !anchor) {
        if (prev.matches && prev.matches("[data-tip-block], dialog, [data-no-tip]")) { /* 收進「?」的整塊、對話框、不收說明的區塊：裡面的標題不接別人的說明 */ }
        else if (/^H[1-4]$/.test(prev.tagName)) anchor = prev;
        else if (prev.querySelector && !prev.contains(p)) {
          const usable = [...prev.querySelectorAll("h1, h2, h3, h4")].filter((h) => !h.closest("[data-tip-block], dialog, [data-no-tip]"));
          if (usable.length) anchor = usable.pop();
        }
        prev = prev.previousElementSibling;
      }
      node = node.parentElement;
    }
    if (anchor && anchor.closest(userContent)) anchor = null;   // 自傳段落標題不是區塊標題，不接「?」
    p.dataset.tipDone = "1";
    if (anchor) {
      if (!groups.has(anchor)) groups.set(anchor, []);
      groups.get(anchor).push(p);
    } else {
      strays.push(p);
    }
  });
  const makeButton = (label) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "info-tip__btn";
    button.textContent = "?";
    button.setAttribute("aria-label", label);
    button.title = label;
    button.setAttribute("aria-haspopup", "dialog");
    button.setAttribute("aria-expanded", "false");
    return button;
  };
  groups.forEach((paragraphs, heading) => {
    const existing = heading.querySelector(".info-tip__btn");
    paragraphs.forEach((p) => { p.classList.add("info-tip__body"); p.hidden = true; });
    if (existing) {           // 標題已經有「?」：把這些說明併進同一個視窗
      const before = existing._tipSources || [];
      existing._tipSources = before.concat(paragraphs);
      return;
    }
    const name = heading.textContent.replace(/\?/g, "").trim().slice(0, 20);
    const button = makeButton(`看「${name}」的說明`);
    button.dataset.tipTitle = `${name.replace(/\s+\S*已選.*$/, "")}：說明`;
    button._tipSources = paragraphs;
    heading.append(" ", button);
    button.addEventListener("click", (event) => { event.stopPropagation(); openWith(button, button._tipSources); });
  });
  strays.forEach((p) => {
    const button = makeButton("看說明");
    const row = document.createElement("p");
    row.className = "info-tip__row";
    row.append(button);
    p.before(row);
    p.classList.add("info-tip__body");
    p.hidden = true;
    button.addEventListener("click", (event) => { event.stopPropagation(); openWith(button, [p]); });
  });

  // 2026-12-01 使用者：「收在這裡（頁首的 ?）吧，其餘類似這種的問題一起用」——
  // 整塊的介紹（例如實務專題的審查流程、課程檢核、參考依據；企業實習的流程與公告）加 data-tip-block，
  // 收進頁首標題旁的「?」；標題已經有「?」就併進同一個視窗。找不到頁首標題就留在原位不收。
  document.querySelectorAll("main [data-tip-block]").forEach((block) => {
    if (block.dataset.tipDone) return;
    const title = document.querySelector(".band h1, .work-heading h1");
    if (!title) return;
    block.dataset.tipDone = "1";
    block.hidden = true;
    let button = title.querySelector(".info-tip__btn");
    if (button) {
      button._tipSources = (button._tipSources || []).concat(block);
      return;
    }
    // 標題旁可能還有「▶ 這頁怎麼用」等按鈕（12-01 管理員總覽），只取標題本身的字
    const plain = title.cloneNode(true);
    plain.querySelectorAll("button, a, .info-tip").forEach((node) => node.remove());
    const name = plain.textContent.replace(/\?/g, "").replace(/\s+/g, " ").trim().slice(0, 20);
    button = makeButton(`看「${name}」的說明`);
    button.dataset.tipTitle = `${name}：說明`;
    button._tipSources = [block];
    title.append(" ", button);
    button.addEventListener("click", (event) => { event.stopPropagation(); openWith(button, button._tipSources); });
  });

  // 標題旁的問號共用說明視窗。沒有 JavaScript 時仍可展開原文。
  document.querySelectorAll("details.g2-help, details[data-info-tip]").forEach((details) => {
    const summary = details.querySelector("summary");
    const sources = [...details.querySelectorAll(".info-tip__body > p")];
    if (!summary || !sources.length) return;
    summary._tipSources = sources.concat(summary._tipSources || []);
    summary.setAttribute("aria-haspopup", "dialog");
    summary.addEventListener("click", (event) => {
      event.preventDefault();
      details.open = false;
      openWith(summary, summary._tipSources);
    });
  });
})();
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能


// ---------- 手機上的教職員表格：一列一張卡（2026-11-19）----------
// 老師、科辦、主任、管理員頁的表格在手機寬度時，後面的欄位（操作、對象…）會跑到畫面外，要左右滑才看得到，使用者以為少了欄位。
// 這裡把每一格標上所屬欄名（data-label），CSS 在窄螢幕把每一列排成一張卡、每格前面印欄名。只處理單純的表格（沒有合併儲存格），要保留原樣的加 data-no-stack。
try {
(() => {
  if (!document.documentElement.hasAttribute || !document.documentElement.hasAttribute("data-staff-ui")) return;
  // 11-29：新版版面學生也用教職員外殼（data-staff-ui="student"），但學生頁的表格本來就有自己的手機排法（成績單、我的檔案），
  // 再套一次會把欄名黏在內容前面（例如「檔案7-1~3年級成績單.png」）；履歷紙上的表格也不能改。學生頁一律不轉。
  if (document.documentElement.getAttribute("data-staff-ui") === "student") return;
  document.querySelectorAll("main table").forEach((table) => {
    if (table.closest("[data-no-stack]") || table.querySelector("thead [colspan], [rowspan]")) return;
    const heads = [...table.querySelectorAll("thead th")].map((th) => th.textContent.trim().replace(/\s+/g, " "));
    if (heads.length < 3) return;
    table.querySelectorAll("tbody tr").forEach((row) => {
      if (row.querySelector("[colspan]")) return;   // 「還沒有資料」那種整列合併的不標欄名
      [...row.children].forEach((cell, i) => { if (heads[i] && !cell.dataset.label) cell.dataset.label = heads[i]; });
    });
    table.classList.add("table--stack");
  });
})();
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// ---------- 手機上的長清單：一次先顯示 10 個（2026-11-20）----------
// 目標校系頁在手機上有 96 個校系卡＋地圖下 31 間學校，整頁超過兩萬像素，捲動很卡。窄螢幕時只先畫前 10 個（篩選後還看得到的），
// 下面放「再顯示 10 個」。篩選改變（項目被加上或拿掉 hidden）就重算；網址指定的校系（#target-program-編號 或已展開的）一定顯示。
try {
(() => {
  if (!window.matchMedia || !document.querySelectorAll) return;
  const narrow = window.matchMedia("(max-width: 760px)");
  const STEP = 10;
  // 走查 P1-2（2026-11-25）：校系排行（[data-ranking-list]）已由 target-views.js 每次顯示 12 個＋「顯示更多校系」，
  // 這裡再分一次頁會在手機上同時出現兩顆按鈕，所以只處理地圖下的學校清單
  document.querySelectorAll(".school-list__items").forEach((list) => {
    let shown = STEP;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "button button--small button--line list-more";
    list.after(button);
    const items = () => [...list.children].filter((li) => li.tagName === "LI" && !li.hidden);
    const mustShow = () => {
      const want = items().findIndex((li) => li.querySelector("details[open]") || (window.location.hash && li.querySelector(window.location.hash.replace(/[^#\w-]/g, ""))));
      return want >= 0 ? want + 1 : 0;
    };
    const apply = () => {
      const visible = items();
      const limit = narrow.matches ? Math.max(shown, mustShow()) : Infinity;
      [...list.children].forEach((li) => li.classList.remove("is-folded"));
      visible.forEach((li, i) => { if (i >= limit) li.classList.add("is-folded"); });
      const rest = Math.max(0, visible.length - limit);
      button.hidden = !rest;
      button.textContent = `再顯示 ${Math.min(STEP, rest)} 個（還有 ${rest} 個）`;
    };
    button.addEventListener("click", () => { shown += STEP; apply(); });
    new MutationObserver(() => { shown = STEP; apply(); }).observe(list, { attributes: true, attributeFilter: ["hidden"], subtree: true });
    if (narrow.addEventListener) narrow.addEventListener("change", apply);
    apply();
  });
})();
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// 網址指到收合區塊裡的東西（例如儲存後回到 #program-12、#eligibility-rule-3）時，自動打開外面的 <details>（2026-11-20）
try {
(() => {
  if (!document.querySelector || !window.location || !window.location.hash || window.location.hash.length < 2) return;
  let target = null;
  try { target = document.querySelector(window.location.hash); } catch (error) { return; }
  if (!target) return;
  const inner = target.querySelector && target.querySelector("details.program-body");
  if (inner) inner.open = true;
  for (let node = target.parentElement; node; node = node.parentElement) {
    if (node.tagName === "DETAILS") node.open = true;
  }
})();
} catch (error) { console.error(error); }  // 一個區塊出錯，不影響後面的共用功能

// 按鈕巡檢 T03：導師選「需要修改」才一定要寫建議（textarea[data-comment-required]）
try {
  document.querySelectorAll("form.decision-form").forEach((form) => {
    const area = form.querySelector("textarea[data-comment-required]");
    if (!area) return;
    const sync = () => {
      const picked = form.querySelector("input[name=decision]:checked");
      area.required = !!picked && picked.value === "needs_revision";
    };
    form.addEventListener("change", sync);
    sync();
  });
} catch (error) { console.error(error); }
