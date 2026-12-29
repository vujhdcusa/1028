/*
 * 各身分的可見頁面選取工具。語音與補丁入口限管理員。
 * 不監聽隱藏快捷鍵、不偽裝瀏覽器、不直接寫檔；所有收音都要由使用者按鈕啟動。
 */
document.querySelectorAll("[data-developer-agent]").forEach((agent) => {
  const root = agent.closest("[data-assistant]");
  if (!root) return;
  const toggle = root.querySelector("[data-dev-agent-toggle]");
  const close = agent.querySelector("[data-dev-agent-close]");
  const select = agent.querySelector("[data-dev-agent-select]");
  const speech = agent.querySelector("[data-dev-agent-speech]");
  const clear = agent.querySelector("[data-dev-agent-clear]");
  const send = agent.querySelector("[data-dev-agent-send]");
  const status = agent.querySelector("[data-dev-agent-status]");
  const contextBox = agent.querySelector("[data-dev-agent-context]");
  const picker = root.querySelector("[data-dev-agent-picker]");
  const surface = root.querySelector("[data-dev-agent-surface]");
  const cancel = picker.querySelector("[data-dev-agent-cancel]");
  const preview = agent.querySelector("[data-dev-agent-local-preview]");
  const draft = agent.querySelector("[data-dev-agent-draft]");
  const output = agent.querySelector("[data-dev-agent-output]");
  const color = agent.querySelector("[data-dev-agent-color]");
  const changeColor = agent.querySelector("[data-dev-agent-change-color]");
  const tryButton = agent.querySelector("[data-dev-agent-try]");
  const undoButton = agent.querySelector("[data-dev-agent-undo]");
  const saveButton = agent.querySelector("[data-dev-agent-save]");
  const disableButton = agent.querySelector("[data-dev-agent-disable]");
  const input = root.querySelector("[data-assistant-form] textarea");
  let selecting = false;
  let selected = null;
  let recognition = null;
  let transcript = "";
  let livePreview = null;
  const undoPreview = () => {
    if (!livePreview) return;
    const { element, style, text } = livePreview;
    element.setAttribute("style", style.value);
    if (!style.present) element.removeAttribute("style");
    if (text !== null) element.textContent = text;
    livePreview = null;
    undoButton.disabled = true;
  };

  const setStatus = (message) => { status.textContent = message; };
  const clearOutline = () => {
    document.querySelectorAll("[data-dev-agent-hover]").forEach((el) => el.removeAttribute("data-dev-agent-hover"));
  };
  const selectorFor = (element) => {
    // 一路往上加到「整頁只找得到這一個元素」為止，儲存後才不會套到長得一樣的別處
    const parts = [];
    let current = element;
    while (current && current.nodeType === 1 && current !== document.body) {
      let part = current.tagName.toLowerCase();
      if (current.id) part += `#${CSS.escape(current.id)}`;
      else {
        const classes = [...current.classList].filter((name) => !/^(is|has)-/.test(name));
        if (classes.length) part += `.${classes.slice(0, 2).map((name) => CSS.escape(name)).join(".")}`;
        const same = [...current.parentElement.children].filter((item) => item.tagName === current.tagName);
        if (same.length > 1) part += `:nth-of-type(${same.indexOf(current) + 1})`;
      }
      parts.unshift(part);
      const matches = document.querySelectorAll(parts.join(" > "));
      if (matches.length === 1 && matches[0] === element) break;
      current = current.parentElement;
    }
    return parts.join(" > ");
  };
  const refresh = () => {
    const hasData = Boolean(selected || transcript.trim());
    if (send) send.disabled = !hasData;
    if (saveButton) saveButton.disabled = !(selected && (draft.value.trim() || changeColor.checked));
    if (disableButton) disableButton.disabled = !selected;
    preview.hidden = !selected;
    if (!hasData) { contextBox.hidden = true; contextBox.textContent = ""; return; }
    const lines = [
      `頁面：${document.title}`,
      `路徑：${window.location.pathname}`,
      selected ? `元素：${selected.selector}` : "元素：尚未選取",
      selected ? `文字：${selected.text}` : "",
      transcript.trim() ? `語音需求：${transcript.trim()}` : "",
    ].filter(Boolean);
    contextBox.textContent = lines.join("\n");
    contextBox.hidden = false;
  };
  const stopRecognition = () => {
    if (recognition) {
      const active = recognition;
      recognition = null;
      active.abort();
    }
    if (speech) speech.textContent = "開始語音輸入";
  };

  toggle?.addEventListener("click", () => {
    const open = agent.hidden;
    agent.hidden = !open;
    root.classList.toggle("is-developer-agent-open", open);
    toggle.setAttribute("aria-expanded", String(open));
    if (open && !selected) setStatus("請選取目前頁面的元素。");
  });
  close?.addEventListener("click", () => {
    stopRecognition();
    agent.hidden = true;
    root.classList.remove("is-developer-agent-open");
    toggle?.setAttribute("aria-expanded", "false");
  });
  const endSelection = (message) => {
    selecting = false;
    picker.hidden = true;
    surface.hidden = true;
    clearOutline();
    setStatus(message);
    root.dispatchEvent(new CustomEvent("assistant-set-open", { detail: true }));
    select.focus();
  };
  select.addEventListener("click", () => {
    stopRecognition();
    selecting = true;
    picker.hidden = false;
    surface.hidden = false;
    root.dispatchEvent(new CustomEvent("assistant-set-open", { detail: false }));
    cancel.focus();
  });
  cancel.addEventListener("click", () => endSelection("已取消選取。"));
  document.addEventListener("keydown", (event) => {
    if (!selecting || event.key !== "Escape") return;
    event.preventDefault();
    event.stopPropagation();
    endSelection("已取消選取。");
  }, true);
  root.addEventListener("assistant-visibility", (event) => {
    if (!event.detail) stopRecognition();
    else if (selecting) endSelection("已取消選取。");
  });
  draft.addEventListener("input", () => { output.textContent = draft.value; refresh(); });
  changeColor.addEventListener("change", refresh);
  tryButton.addEventListener("click", () => {
    if (!selected?.element?.isConnected) return;
    undoPreview();
    const element = selected.element;
    const replacement = draft.value.trim();
    const canReplaceText = element.children.length === 0 && !element.matches("input, textarea, select, [contenteditable]");
    if (!replacement && !changeColor.checked) {
      setStatus("請先輸入新文字，或勾選修改文字顏色。");
      return;
    }
    if (replacement && !canReplaceText) {
      setStatus("這個區塊包含其他元素，為避免破壞畫面，請改選取單一文字標籤。");
      return;
    }
    livePreview = { element, style: { present: element.hasAttribute("style"), value: element.getAttribute("style") || "" },
      text: replacement ? element.textContent : null };
    if (replacement) element.textContent = replacement;
    if (changeColor.checked) element.style.color = color.value;
    undoButton.disabled = false;
    setStatus("已在畫面暫時預覽；重新整理或按還原即可撤銷，尚未修改程式。");
    refresh();
  });
  undoButton.addEventListener("click", () => { undoPreview(); setStatus("已還原畫面預覽。"); });
  saveButton?.addEventListener("click", async () => {
    if (!selected || saveButton.disabled) return;
    saveButton.disabled = true;
    const csrf = root.querySelector('input[name="csrf_token"]')?.value || "";
    const body = new URLSearchParams({
      csrf_token: csrf,
      path: window.location.pathname,
      selector: selected.selector,
      ...(draft.value.trim() ? { text: draft.value.trim() } : {}),
      ...(changeColor.checked ? { color: color.value } : {}),
    });
    try {
      const response = await fetch("/admin/developer-overrides", {
        method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/x-www-form-urlencoded" }, body,
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || "儲存失敗。");
      setStatus("已儲存；重新整理後仍會套用。若要復原，請由管理員停用這項設定。");
      livePreview = null;
      undoButton.disabled = true;
    } catch (error) {
      setStatus(error.message || "儲存失敗，請稍後再試。");
    } finally {
      refresh();
    }
  });
  disableButton?.addEventListener("click", async () => {
    if (!selected || disableButton.disabled) return;
    disableButton.disabled = true;
    const csrf = root.querySelector('input[name="csrf_token"]')?.value || "";
    const body = new URLSearchParams({ csrf_token: csrf, path: window.location.pathname,
      selector: selected.selector, active: "false" });
    try {
      const response = await fetch("/admin/developer-overrides", { method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/x-www-form-urlencoded" }, body });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || "停用失敗。");
      undoPreview();
      setStatus("已停用；重新整理後會恢復原本內容。");
    } catch (error) {
      setStatus(error.message || "停用失敗，請稍後再試。");
    } finally {
      refresh();
    }
  });
  surface.addEventListener("pointermove", (event) => {
    surface.style.pointerEvents = "none";
    const target = document.elementFromPoint(event.clientX, event.clientY);
    surface.style.pointerEvents = "";
    clearOutline();
    if (target && !root.contains(target)) target.setAttribute("data-dev-agent-hover", "true");
  });
  surface.addEventListener("click", (event) => {
    event.preventDefault();
    surface.style.pointerEvents = "none";
    const target = document.elementFromPoint(event.clientX, event.clientY);
    surface.style.pointerEvents = "";
    if (!target || root.contains(target)) return;
    const element = target.closest?.("button, a, input, textarea, select, label, section, article, main, h1, h2, h3, p, li, div") || target;
    undoPreview();
    selected = { element, selector: selectorFor(element), text: element.matches("input, textarea, select, [contenteditable]")
      ? "（表單內容不擷取）" : (element.innerText || "").trim().replace(/\s+/g, " ").slice(0, 240) || "（沒有可讀文字）" };
    select.textContent = "重新選取頁面元素";
    draft.value = output.textContent = "";
    changeColor.checked = false;
    refresh();
    endSelection(`已選取：${selected.selector}`);
  });
  speech?.addEventListener("click", () => {
    if (recognition) { stopRecognition(); setStatus("語音輸入已停止。 "); refresh(); return; }
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) { setStatus("這個瀏覽器不支援語音輸入，請直接在小助手輸入需求。 "); return; }
    recognition = new SpeechRecognition();
    const active = recognition;
    recognition.lang = "zh-TW";
    recognition.continuous = false;
    recognition.interimResults = true;
    recognition.onstart = () => {
      if (recognition !== active) return;
      speech.textContent = "停止語音輸入";
      setStatus("正在收音；說完後會自動停止。");
    };
    recognition.onresult = (event) => {
      if (recognition !== active) return;
      transcript = [...event.results].map((result) => result[0].transcript).join("");
      refresh();
    };
    recognition.onerror = (event) => {
      if (recognition !== active) return;
      recognition = null;
      speech.textContent = "開始語音輸入";
      setStatus(`語音輸入失敗：${event.error || "未知錯誤"}。`);
    };
    recognition.onend = () => {
      if (recognition !== active) return;
      recognition = null;
      speech.textContent = "開始語音輸入";
      setStatus("語音輸入完成，請檢查內容後再帶入。");
      refresh();
    };
    try {
      recognition.start();
    } catch {
      recognition = null;
      setStatus("無法啟動語音輸入，請檢查瀏覽器設定後重試。");
    }
  });
  clear?.addEventListener("click", () => {
    undoPreview();
    stopRecognition();
    selected = null;
    transcript = "";
    draft.value = output.textContent = "";
    changeColor.checked = false;
    selecting = false;
    picker.hidden = true;
    surface.hidden = true;
    select.textContent = "選取頁面元素";
    select.setAttribute("aria-pressed", "false");
    clearOutline();
    setStatus("已清除選取內容與語音需求。 ");
    refresh();
  });
  send?.addEventListener("click", () => {
    if (send.disabled || !input) return;
    const payload = [
      "請協助我分析這個頁面修改需求，只提供修改建議，不要直接修改檔案。",
      selected ? "已選取本頁元素，請參考我手動補充的說明。" : "",
      draft.value.trim(),
      selected && changeColor.checked ? `要求文字顏色：${color.value}` : "",
      transcript.trim(),
      "請說明可能涉及的模板、路由或樣式檔，若無法從目前頁面判斷請明確說不知道。",
    ].join("\n\n");
    input.value = payload;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.focus();
    setStatus("內容已帶入小助手輸入框；請檢查後自行按送出。 ");
  });
});
