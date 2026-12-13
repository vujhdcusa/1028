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
  const cancel = picker.querySelector("[data-dev-agent-cancel]");
  const preview = agent.querySelector("[data-dev-agent-local-preview]");
  const draft = agent.querySelector("[data-dev-agent-draft]");
  const output = agent.querySelector("[data-dev-agent-output]");
  const input = root.querySelector("[data-assistant-form] textarea");
  let selecting = false;
  let selected = null;
  let recognition = null;
  let transcript = "";

  const setStatus = (message) => { status.textContent = message; };
  const clearOutline = () => {
    document.querySelectorAll("[data-dev-agent-hover]").forEach((el) => el.removeAttribute("data-dev-agent-hover"));
  };
  const selectorFor = (element) => {
    const parts = [];
    let current = element;
    while (current && current.nodeType === 1 && current !== document.body && parts.length < 5) {
      let part = current.tagName.toLowerCase();
      if (current.id) part += `#${CSS.escape(current.id)}`;
      else {
        const classes = [...current.classList].filter((name) => !name.startsWith("data-"));
        if (classes.length) part += `.${classes.slice(0, 2).map(CSS.escape).join(".")}`;
      }
      parts.unshift(part);
      current = current.parentElement;
    }
    return parts.join(" > ");
  };
  const refresh = () => {
    const hasData = Boolean(selected || transcript.trim());
    if (send) send.disabled = !hasData;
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
    toggle.setAttribute("aria-expanded", String(open));
    if (open && !selected) setStatus("請選取目前頁面的元素。");
  });
  close?.addEventListener("click", () => {
    stopRecognition();
    agent.hidden = true;
    toggle?.setAttribute("aria-expanded", "false");
  });
  const endSelection = (message) => {
    selecting = false;
    picker.hidden = true;
    clearOutline();
    setStatus(message);
    root.dispatchEvent(new CustomEvent("assistant-set-open", { detail: true }));
    select.focus();
  };
  select.addEventListener("click", () => {
    stopRecognition();
    selecting = true;
    picker.hidden = false;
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
  draft.addEventListener("input", () => { output.textContent = draft.value; });
  document.addEventListener("pointerover", (event) => {
    if (!selecting || root.contains(event.target)) return;
    clearOutline();
    event.target.setAttribute?.("data-dev-agent-hover", "true");
  }, true);
  document.addEventListener("click", (event) => {
    if (!selecting || root.contains(event.target)) return;
    event.preventDefault();
    event.stopPropagation();
    const element = event.target.closest?.("button, a, input, textarea, select, label, section, article, main, h1, h2, h3, p, li, div") || event.target;
    selected = { selector: selectorFor(element), text: element.matches("input, textarea, select, [contenteditable]")
      ? "（表單內容不擷取）" : (element.innerText || "").trim().replace(/\s+/g, " ").slice(0, 240) || "（沒有可讀文字）" };
    select.textContent = "重新選取頁面元素";
    draft.value = output.textContent = "";
    refresh();
    endSelection(`已選取：${selected.selector}`);
  }, true);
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
    stopRecognition();
    selected = null;
    transcript = "";
    draft.value = output.textContent = "";
    selecting = false;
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
      transcript.trim(),
      "請說明可能涉及的模板、路由或樣式檔，若無法從目前頁面判斷請明確說不知道。",
    ].join("\n\n");
    input.value = payload;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.focus();
    setStatus("內容已帶入小助手輸入框；請檢查後自行按送出。 ");
  });
});
