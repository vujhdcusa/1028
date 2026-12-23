// Agent 組織圖（/admin/agent/org）：點人頭直接跳出視窗（說明＋查詢條件）；勾選派工；派出去之後問進度。
(function () {
  const root = document.querySelector("[data-agent-org]");
  if (!root) return;
  const dialogs = [...root.querySelectorAll("[data-org-detail]")];
  function open(key) {
    dialogs.forEach((dialog) => { if (dialog.open) dialog.close(); });
    const dialog = dialogs.find((item) => item.dataset.orgDetail === key);
    if (!dialog) return;
    dialog.showModal();
    dialog.scrollTop = 0;
  }
  root.querySelectorAll("[data-org-node]").forEach((node) => node.addEventListener("click", () => open(node.dataset.orgNode)));
  root.querySelectorAll("[data-org-jump]").forEach((button) => button.addEventListener("click", () => open(button.dataset.orgJump)));
  dialogs.forEach((dialog) => dialog.addEventListener("click", (event) => {
    const box = dialog.getBoundingClientRect();
    const outside = event.target === dialog && (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom);
    if (outside || event.target.closest("[data-org-close]")) dialog.close();  // 點旁邊、按 ×、按 Esc 都能關
  }));
  if (root.dataset.open) open(root.dataset.open);

  // ---------- 勾選派工：一個、幾個、整組、全部 ----------
  const picks = [...root.querySelectorAll("[data-org-pick]")];
  const count = root.querySelector("[data-org-count]");
  const send = root.querySelector("[data-org-send]");
  const running = () => root.hasAttribute("data-running");
  function refresh() {
    const total = picks.filter((box) => box.checked).length;
    count.textContent = total ? `已勾 ${total} 個` : "勾選要派的 Agent";
    send.disabled = running() || !total;
    root.querySelectorAll("[data-org-group]").forEach((button) => {
      const boxes = [...button.closest("[data-org-column]").querySelectorAll("[data-org-pick]")];
      button.textContent = boxes.every((box) => box.checked) ? "整組取消" : "整組勾選";
    });
  }
  function setAll(boxes, on) { boxes.forEach((box) => { box.checked = on; }); refresh(); }
  picks.forEach((box) => box.addEventListener("change", refresh));
  [["[data-org-all]", true], ["[data-org-none]", false]].forEach(([name, on]) => {
    const button = root.querySelector(name);
    button.hidden = false;
    button.addEventListener("click", () => setAll(picks, on));
  });
  root.querySelectorAll("[data-org-group]").forEach((button) => {
    button.hidden = false;
    button.addEventListener("click", () => {
      const boxes = [...button.closest("[data-org-column]").querySelectorAll("[data-org-pick]")];
      setAll(boxes, !boxes.every((box) => box.checked));
    });
  });
  root.querySelector("[data-org-form]").addEventListener("submit", (event) => {
    const chosen = picks.filter((box) => box.checked);
    const ai = chosen.filter((box) => box.dataset.ai === "1").length;
    const cost = ai ? `其中 ${ai} 個會用到 AI，可能會扣額度。` : "這次不會用到 AI 額度。";
    if (!window.confirm(`派 ${chosen.length} 個 Agent 去查？${cost}會一個查完再換下一個。`)) event.preventDefault();
  });
  root.querySelectorAll("[data-org-condition]").forEach((form) => form.addEventListener("submit", (event) => {
    form.querySelector("[data-org-batch-year]").value = root.querySelector("[data-org-form] select").value;
    const run = event.submitter && event.submitter.hasAttribute("data-org-run");
    if (run && form.dataset.ai === "1" && !window.confirm("這個 Agent 會用到 AI，可能會扣額度。要派它去查嗎？")) event.preventDefault();
  }));
  refresh();

  // ---------- 派出去之後：每 3 秒問一次進度 ----------
  function show(data) {
    data.items.forEach((item) => {
      const row = root.querySelector(`[data-progress="${item.key}"]`);
      const person = root.querySelector(`[data-person="${item.key}"]`);
      if (row) {
        row.dataset.state = item.state;
        row.querySelector("[data-progress-state]").textContent = item.state_label;
        row.querySelector("[data-progress-note]").textContent = item.note;
        const used = row.querySelector("[data-progress-usage]");
        if (used) used.textContent = item.usage_text || "";
      }
      if (person) {
        person.dataset.state = item.state;
        person.querySelector("[data-person-state]").textContent = item.state_label;
      }
    });
    root.querySelector("[data-org-progress-title]").textContent =
      data.running ? `正在查：${data.finished}／${data.total}` : `查完了：${data.total} 個都結束了`;
    // 派工總結：全部結束才顯示；文字用 textContent 放，不當成 HTML
    const box = root.querySelector("[data-org-summary]");
    if (box && data.summary) {
      box.querySelector("[data-org-summary-text]").textContent = data.summary.text;
      box.querySelector("[data-org-summary-reminder]").textContent = data.summary.reminder;
      const total = box.querySelector("[data-org-summary-usage]");
      if (total) total.textContent = data.summary.usage_text ? `這一批的 AI 用量：${data.summary.usage_text}。` : "";
      const list = box.querySelector("[data-org-summary-attention]");
      list.textContent = "";
      data.summary.attention.forEach((row) => {
        const line = document.createElement("li");
        line.textContent = `要你看：${row.label}（${row.state_label}）${row.note}`;
        list.appendChild(line);
      });
      box.hidden = false;
    } else if (box) { box.hidden = true; }
  }
  function poll() {
    fetch(root.dataset.statusUrl, { headers: { Accept: "application/json" } })
      .then((response) => { if (!response.ok) throw new Error(response.status); return response.json(); })
      .then((data) => {
        show(data);
        if (data.running) { window.setTimeout(poll, 3000); return; }
        root.removeAttribute("data-running");
        const stop = root.querySelector("[data-org-stop]");
        if (stop) stop.remove();
        root.querySelectorAll("[data-org-run]").forEach((button) => { button.disabled = false; });
        refresh();
      })
      .catch(() => window.setTimeout(poll, 10000));  // 網路斷一下就晚點再問
  }
  if (running()) poll();
})();
