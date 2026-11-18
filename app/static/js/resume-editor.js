/* 實習履歷編輯頁（2026-11-18）：左邊像文件的頁面，右邊「我的資料」卡片與圖片收納匣。
   - 卡片（證照、經歷）可以拖到左邊的格子；也可以用卡片上的選單與勾選（取消勾選＝不放）。
   - 圖片：貼上（Ctrl+V）、拖進來、選檔案，先進收納匣；點一張選起來，再按格子的「放選好的圖」，或直接拖到格子。
   - 所有放進去的東西都是表單欄位，按「儲存草稿」或「下載」才算數。 */
(function () {
  "use strict";
  var form = document.querySelector("[data-resume-form]");
  if (!form) return;
  var uploadUrl = form.getAttribute("data-upload-url");
  var viewTemplate = form.getAttribute("data-view-url");
  var token = function () { return form.querySelector("[name=csrf_token]").value; };
  var tray = form.querySelector("[data-tray]");
  var trayStatus = form.querySelector("[data-tray-status]");
  var selected = null;     // 收納匣裡選起來的圖 {id, url}
  var activeSlot = null;   // 最後點過的格子（貼上時直接放進去）

  function say(text) { if (trayStatus) trayStatus.textContent = text || ""; }
  function viewUrl(id) { return viewTemplate.replace("IMAGE_ID", id); }

  // ---------- 卡片：拖到格子 ----------
  var dragging = null;
  form.querySelectorAll("[data-card]").forEach(function (card) {
    card.addEventListener("dragstart", function (event) {
      dragging = { type: "card", kind: card.getAttribute("data-card"), el: card };
      event.dataTransfer.effectAllowed = "copy";
      event.dataTransfer.setData("text/plain", card.getAttribute("data-label") || "");
    });
    card.addEventListener("dragend", function () { dragging = null; });
  });

  function place(zone, card) {
    var key = zone.getAttribute("data-zone");
    var box = card.querySelector("[data-pick-box]");
    if (key.indexOf("col:") === 0 && card.getAttribute("data-card") === "cred") {
      var select = card.querySelector("[data-col-select]");
      select.value = key.slice(4);
      box.checked = true;
      select.dispatchEvent(new Event("change", { bubbles: true }));
    } else if (key.indexOf("sec:") === 0) {
      var sec = card.querySelector("[data-sec-select]");
      if (sec) { sec.value = key.slice(4); sec.dispatchEvent(new Event("change", { bubbles: true })); }
      box.checked = true;
      box.dispatchEvent(new Event("change", { bubbles: true }));
    } else if (key === "name") {
      var input = zone.querySelector("[data-name-input]");
      if (input) { input.value = card.getAttribute("data-label") || ""; input.dispatchEvent(new Event("input", { bubbles: true })); }
    }
    renderColumns();
  }

  form.querySelectorAll("[data-zone]").forEach(function (zone) {
    zone.addEventListener("dragover", function (event) {
      if (dragging || (event.dataTransfer && Array.prototype.indexOf.call(event.dataTransfer.types, "Files") >= 0)) {
        event.preventDefault(); zone.classList.add("is-over");
      }
    });
    zone.addEventListener("dragleave", function () { zone.classList.remove("is-over"); });
    zone.addEventListener("drop", function (event) {
      zone.classList.remove("is-over");
      if (dragging && dragging.type === "card") { event.preventDefault(); place(zone, dragging.el); }
    });
  });

  // 證照欄的即時列表：目前勾選、而且選在這一欄的證照
  function renderColumns() {
    form.querySelectorAll("[data-zone-list^='col:']").forEach(function (list) {
      var column = list.getAttribute("data-zone-list").slice(4);
      list.innerHTML = "";
      form.querySelectorAll("[data-card='cred']").forEach(function (card) {
        var box = card.querySelector("[data-pick-box]");
        var select = card.querySelector("[data-col-select]");
        if (box.checked && select.value === column) {
          var li = document.createElement("li");
          li.textContent = card.getAttribute("data-label");
          list.appendChild(li);
        }
      });
      var hint = list.parentNode.querySelector(".rz-zone__hint");
      if (hint) hint.hidden = list.children.length > 0;
    });
  }
  form.addEventListener("change", function (event) {
    var sec = event.target.closest("[data-sec-select]");
    if (sec) {  // 讓舊的「會列在這一段後面」預覽跟著新選的段落
      var box = sec.closest("[data-card]").querySelector("[data-pick-box]");
      box.setAttribute("data-section", sec.value);
      box.dispatchEvent(new Event("change", { bubbles: true }));
    }
    renderColumns();
  });
  renderColumns();

  // ---------- 自傳：把系統裡的自傳放進最後點過的格子 ----------
  var lastArea = null;
  form.querySelectorAll("[data-bio-area]").forEach(function (area) {
    area.addEventListener("focus", function () { lastArea = area; });
  });
  form.addEventListener("click", function (event) {
    var put = event.target.closest("[data-bio-put]");
    if (!put) return;
    var area = lastArea || form.querySelector("[data-bio-area]");
    var text = put.getAttribute("data-bio-text") || "";
    area.value = area.value ? area.value + "\n" + text : text;
    area.dispatchEvent(new Event("input", { bubbles: true }));
    area.focus();
  });

  // ---------- 圖片 ----------
  function upload(file) {
    var data = new FormData();
    data.append("csrf_token", token());
    data.append("image", file, file.name || "貼上的圖片.png");
    say("上傳中…");
    return fetch(uploadUrl, { method: "POST", body: data, credentials: "same-origin" })
      .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, body: j }; }); })
      .then(function (res) {
        if (!res.ok) { say(res.body.error || "上傳失敗，請再試一次。"); return null; }
        say("已加到收納匣。");
        return { id: res.body.id, url: res.body.url };
      })
      .catch(function () { say("網路不穩，上傳失敗，請再試一次。"); return null; });
  }

  function addToTray(info) {
    var button = document.createElement("button");
    button.type = "button"; button.className = "rz-tray__item"; button.draggable = true;
    button.setAttribute("data-image-id", info.id);
    var img = document.createElement("img"); img.src = info.url; img.alt = "收納匣的圖片";
    button.appendChild(img);
    button.addEventListener("click", function () { select(info, button); });
    button.addEventListener("dragstart", function (event) {
      dragging = { type: "image", info: info };
      event.dataTransfer.effectAllowed = "copy";
      event.dataTransfer.setData("text/plain", info.id);
    });
    button.addEventListener("dragend", function () { dragging = null; });
    tray.appendChild(button);
    select(info, button);
  }
  function select(info, button) {
    selected = info;
    tray.querySelectorAll(".is-selected").forEach(function (el) { el.classList.remove("is-selected"); });
    button.classList.add("is-selected");
  }

  function fillSlot(slot, info) {
    slot.querySelector("[data-slot-input]").value = info ? info.id : "";
    var view = slot.querySelector("[data-slot-view]");
    view.innerHTML = "";
    if (info) { var img = document.createElement("img"); img.src = info.url || viewUrl(info.id); img.alt = "已放進格子的圖片"; view.appendChild(img); }
    else { var span = document.createElement("span"); span.className = "small muted"; span.textContent = "（不放）"; view.appendChild(span); }
  }

  function handleFiles(files, then) {
    Array.prototype.forEach.call(files, function (file) {
      if (file.type.indexOf("image/") !== 0) { say("只能放圖片（JPG、PNG、WEBP）。"); return; }
      upload(file).then(function (info) { if (info) { addToTray(info); if (then) then(info); } });
    });
  }

  if (tray) {
    form.querySelector("[data-tray-file]").addEventListener("change", function (event) {
      handleFiles(event.target.files); event.target.value = "";
    });
    tray.addEventListener("dragover", function (event) { event.preventDefault(); tray.classList.add("is-over"); });
    tray.addEventListener("dragleave", function () { tray.classList.remove("is-over"); });
    tray.addEventListener("drop", function (event) {
      tray.classList.remove("is-over");
      if (event.dataTransfer.files && event.dataTransfer.files.length) { event.preventDefault(); handleFiles(event.dataTransfer.files); }
    });
  }

  form.querySelectorAll("[data-image-slot]").forEach(function (slot) {
    slot.addEventListener("click", function () { activeSlot = slot; form.querySelectorAll(".is-active-slot").forEach(function (el) { el.classList.remove("is-active-slot"); }); slot.classList.add("is-active-slot"); });
    slot.addEventListener("dragover", function (event) { event.preventDefault(); slot.classList.add("is-over"); });
    slot.addEventListener("dragleave", function () { slot.classList.remove("is-over"); });
    slot.addEventListener("drop", function (event) {
      slot.classList.remove("is-over");
      event.preventDefault(); event.stopPropagation();
      if (dragging && dragging.type === "image") { fillSlot(slot, dragging.info); return; }
      if (event.dataTransfer.files && event.dataTransfer.files.length) { handleFiles([event.dataTransfer.files[0]], function (info) { fillSlot(slot, info); }); }
    });
    slot.querySelector("[data-slot-put]").addEventListener("click", function () {
      if (!selected) { say("先在右邊的收納匣點一張圖。"); return; }
      fillSlot(slot, selected);
    });
    slot.querySelector("[data-slot-file]").addEventListener("change", function (event) {
      handleFiles([event.target.files[0]].filter(Boolean), function (info) { fillSlot(slot, info); }); event.target.value = "";
    });
    slot.querySelector("[data-slot-clear]").addEventListener("click", function () { fillSlot(slot, null); });
  });

  // 貼上截圖：文字框裡貼文字照常；貼的是圖片就進收納匣，並放進最後點過的格子
  document.addEventListener("paste", function (event) {
    var items = (event.clipboardData && event.clipboardData.items) || [];
    var files = [];
    Array.prototype.forEach.call(items, function (item) { if (item.kind === "file" && item.type.indexOf("image/") === 0) files.push(item.getAsFile()); });
    if (!files.length || !form.contains(event.target)) return;
    event.preventDefault();
    handleFiles(files, function (info) { if (activeSlot) fillSlot(activeSlot, info); });
  });

  // ---------- 成績單：多張圖 ----------
  form.querySelectorAll("[data-multi]").forEach(function (box) {
    var name = box.getAttribute("data-multi"), max = parseInt(box.getAttribute("data-max"), 10) || 4;
    function add(info) {
      if (box.querySelectorAll(".rz-multi__item").length >= max) { say("最多 " + max + " 張。"); return; }
      var figure = document.createElement("figure"); figure.className = "rz-multi__item";
      var img = document.createElement("img"); img.src = info.url || viewUrl(info.id); img.alt = "成績單";
      var input = document.createElement("input"); input.type = "hidden"; input.name = name; input.value = info.id;
      var remove = document.createElement("button"); remove.type = "button"; remove.className = "button button--small button--quiet";
      remove.setAttribute("data-multi-remove", ""); remove.textContent = "不放";
      figure.appendChild(img); figure.appendChild(input); figure.appendChild(remove); box.appendChild(figure);
    }
    form.querySelector("[data-multi-put='" + name + "']").addEventListener("click", function () {
      if (!selected) { say("先在右邊的收納匣點一張圖。"); return; } add(selected);
    });
    form.querySelector("[data-multi-file='" + name + "']").addEventListener("change", function (event) {
      handleFiles(event.target.files, add); event.target.value = "";
    });
    box.addEventListener("click", function (event) { var r = event.target.closest("[data-multi-remove]"); if (r) r.closest(".rz-multi__item").remove(); });
  });
})();
