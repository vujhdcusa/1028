/* 自傳段落貼上圖片：選檔案或在文字框 Ctrl+V 貼上截圖 → 傳到伺服器 → 縮圖放進該段，按「儲存」才存進這一版。 */
(function () {
  "use strict";
  var form = document.getElementById("bio-draft-form");
  if (!form) return;
  var token = function () { var f = form.querySelector("[name=csrf_token]"); return f ? f.value : ""; };

  var pending = new WeakMap();
  var pendingNotes = 0;
  var submitting = false;
  function noteSnapshot() {
    return JSON.stringify(Array.from(new FormData(form)).filter(function (entry) {
      return entry[0].startsWith("paper_note_") || entry[0] === "paper_hide_school_emblem";
    }));
  }
  var savedNotes = noteSnapshot();
  var noteNotice = "備審頁面有未儲存的修改，請按「存成新版本」。";
  var status = document.querySelector("[data-inline-status]");

  function markNoteChanged() {
    if (status) status.textContent = noteNotice;
  }

  document.addEventListener("input", function (event) {
    var caption = event.target.closest("[data-photo-caption-input]");
    if (caption) {
      caption.parentElement.querySelector("[data-photo-caption-print]").textContent = caption.value;
      var img = caption.closest("figure").querySelector("img");
      img.alt = caption.value.trim() || "其他有利審查資料照片";
      markNoteChanged();
      return;
    }
    var note = event.target.closest(".pv-paper-note__editor textarea");
    if (!note) return;
    var preview = note.closest("[data-paper-note]").querySelector("[data-paper-note-text]");
    preview.textContent = note.value;
    preview.hidden = !note.value.trim();
    markNoteChanged();
  });

  form.addEventListener("submit", function (event) {
    if (pendingNotes) {
      event.preventDefault();
      if (status) status.textContent = "照片上傳中，完成後請再儲存。";
      return;
    }
    if (!event.defaultPrevented && !event.submitter?.hasAttribute("formaction")) submitting = true;
  });

  window.addEventListener("beforeunload", function (event) {
    if (submitting || noteSnapshot() === savedNotes) return;
    event.preventDefault();
    event.returnValue = "";
  });

  // 同一套上傳介面也用於 A4 各頁。該控制項在表單外，透過 form 屬性一起提交。
  function noteBox(node) {
    return node.closest("[data-paper-note]")?.querySelector("[data-image-file]")?.closest("[data-image-box]");
  }
  function say(box, text, changed) {
    var s = box.querySelector("[data-image-status]");
    if (s) s.textContent = text || "";
    if (box.dataset.noteField) {
      if (changed) markNoteChanged();
      box.dispatchEvent(new CustomEvent("bio:paper-note-photo", {bubbles: true, detail: text}));
      return;
    }
    form.dispatchEvent(new CustomEvent("bio:paragraph-photo", {
      detail: {index: box.dataset.index, text: text, changed: changed}
    }));
  }

  function addFigure(box, info) {
    var figure = document.createElement("figure");
    figure.className = "bio-images__item";
    figure.setAttribute("data-image", "");
    var img = document.createElement("img"); img.src = info.url; img.alt = "自傳附圖";
    var hidden = document.createElement("input"); hidden.type = "hidden";
    hidden.name = box.dataset.noteField || "paragraph_" + box.getAttribute("data-index") + "_image";
    hidden.value = info.id;
    if (box.dataset.noteField) {
      hidden.setAttribute("form", form.id);
      img.alt = box.hasAttribute("data-cover-image") ? "報考學校照片或 Logo"
        : box.dataset.credentialTitle ? box.dataset.credentialTitle + "照片" : "頁面補充照片";
    }
    var remove = document.createElement("button"); remove.type = "button";
    remove.className = "button button--small button--quiet"; remove.setAttribute("data-image-remove", ""); remove.textContent = box.dataset.noteField ? "移除照片" : "移除";
    figure.appendChild(img);
    if (box.hasAttribute("data-review-photo-gallery")) {
      var caption = document.createElement("figcaption");
      var field = document.createElement("input");
      field.className = "pv-photo-caption-input";
      field.name = "paper_note_10_caption_" + info.id;
      field.maxLength = Number(box.dataset.captionLimit);
      field.placeholder = "輸入照片名稱";
      field.setAttribute("aria-label", "照片名稱");
      field.setAttribute("form", form.id);
      field.setAttribute("data-photo-caption-input", "");
      var print = document.createElement("span");
      print.className = "pv-inline-print-text";
      print.setAttribute("data-photo-caption-print", "");
      caption.append(field, print);
      figure.appendChild(caption);
      img.alt = "其他有利審查資料照片";
    }
    figure.append(hidden, remove);
    var label = box.querySelector("label");
    box.insertBefore(figure, label);
  }

  function upload(box, file, importUrl, offset) {
    var count = pending.get(box) || 0;
    var isCover = box.hasAttribute("data-cover-image");
    if (isCover && count) return;
    if (!isCover && box.querySelectorAll("[data-image]").length + count >= 6) {
      say(box, box.dataset.noteField ? "每章最多 6 張補充照片。" : "每段最多 6 張圖片。");
      return;
    }
    pending.set(box, count + 1);
    var trackUpload = box.dataset.noteField || Number.isInteger(offset);
    if (trackUpload) pendingNotes++;
    var data = new FormData();
    data.append("csrf_token", token());
    if (file) data.append("image", file, file.name || "貼上的圖片.png");
    say(box, "上傳中…");
    return fetch(importUrl || box.getAttribute("data-upload-url"), { method: "POST", body: data, credentials: "same-origin" })
      .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, body: j }; }); })
      .then(function (res) {
        if (!res.ok) { say(box, res.body.error || "上傳失敗，請再試一次。"); return; }
        if (isCover) {
          box.querySelector("[data-image]")?.remove();
          var emblem = box.querySelector("[data-default-cover-emblem]");
          if (emblem) emblem.hidden = true;
        }
        addFigure(box, res.body);
        var positions = box.querySelector("[data-image-positions]");
        if (positions && Number.isInteger(offset)) {
          var map = JSON.parse(positions.value);
          map[res.body.id] = offset;
          positions.value = JSON.stringify(map);
        }
        say(box, "照片已加入，請按「存成新版本」。", true);
      })
      .catch(function () { say(box, "網路不穩，上傳失敗，請再試一次。"); })
      .finally(function () {
        pending.set(box, pending.get(box) - 1);
        if (trackUpload) pendingNotes--;
      });
  }

  document.addEventListener("bio:credential-file", function (event) {
    var box = event.target.closest("[data-credential-photo]");
    if (box) upload(box, null, event.detail);
  });

  document.addEventListener("change", function (event) {
    var emblemToggle = event.target.closest("[data-hide-cover-emblem]");
    if (emblemToggle) {
      var cover = emblemToggle.closest("[data-cover-image]");
      cover.querySelector("[data-default-cover-emblem]").hidden =
        emblemToggle.checked || Boolean(cover.querySelector("[data-image]"));
      say(cover, "請按「存成新版本」保留設定。", true);
      return;
    }
    var input = event.target.closest("[data-image-file]");
    if (!input) return;
    var box = input.closest("[data-image-box]");
    if (!box || (!form.contains(box) && !box.dataset.noteField)) return;
    var offset = box.dataset.insertOffset === undefined ? undefined : Number(box.dataset.insertOffset);
    delete box.dataset.insertOffset;
    Array.prototype.forEach.call(input.files, function (file) { upload(box, file, null, offset); });
    input.value = "";
  });

  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-image-remove]");
    if (!button) return;
    var figure = button.closest("[data-image]");
    var box = figure?.closest("[data-image-box]");
    if (!box || (!form.contains(box) && !box.dataset.noteField)) return;
    var positions = box.querySelector("[data-image-positions]");
    if (positions) {
      var map = JSON.parse(positions.value);
      delete map[figure.querySelector("input[type=hidden]").value];
      positions.value = JSON.stringify(map);
    }
    figure.remove();
    var emblem = box.querySelector("[data-default-cover-emblem]");
    if (emblem) emblem.hidden = box.querySelector("[data-hide-cover-emblem]").checked;
    say(box, "照片已移除，請按「存成新版本」。", true);
  });

  document.addEventListener("paste", function (event) {
    var area = event.target.closest && event.target.closest("textarea");
    if (!area) return;
    var index = area.dataset.paperParagraphIndex || area.dataset.paraIdx;
    var box = noteBox(area) || Array.from(form.querySelectorAll("[data-image-box]")).find(function (item) {
      return item.dataset.index === index;
    });
    var items = (event.clipboardData && event.clipboardData.items) || [];
    var found = false;
    Array.prototype.forEach.call(items, function (item) {
      if (item.kind === "file" && item.type.indexOf("image/") === 0) {
        var file = item.getAsFile();
        if (file && box) {
          var offset = area.closest("#chapter-04, [id^=writing-04-]") && area.dataset.paperParagraphIndex !== undefined
            ? Array.from(area.value.slice(0, area.selectionStart)).length : undefined;
          upload(box, file, null, offset);
          found = true;
        }
      }
    });
    if (found) event.preventDefault();  // 貼的是圖片時不要再貼進文字；純文字照常貼上
  });
})();
