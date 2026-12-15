// Agent 組織圖（/admin/agent/org）：點左邊一張卡，右邊換成它的定義，並把它會用到（或用到它）的卡標出來。
// 沒有 JavaScript 時，右邊會把每個 Agent 的定義都列出來，內容一樣看得到。
(function () {
  const root = document.querySelector("[data-agent-org]");
  if (!root) return;
  const nodes = [...root.querySelectorAll("[data-org-node]")];
  const details = [...root.querySelectorAll("[data-org-detail]")];
  const hint = root.querySelector("[data-org-hint]");

  function select(slug, move) {
    const chosen = nodes.find((node) => node.dataset.orgNode === slug);
    if (!chosen) return;
    const linked = (chosen.dataset.orgUses || "").split(" ").filter(Boolean);
    nodes.forEach((node) => {
      node.setAttribute("aria-pressed", String(node === chosen));
      node.toggleAttribute("data-org-linked", linked.includes(node.dataset.orgNode));
    });
    details.forEach((detail) => detail.toggleAttribute("data-org-current", detail.dataset.orgDetail === slug));
    if (hint) hint.hidden = true;
    if (move) {
      const shown = details.find((detail) => detail.dataset.orgDetail === slug);
      // 手機是上下排：選了之後把定義捲進畫面
      if (shown && window.matchMedia("(max-width: 900px)").matches) shown.scrollIntoView({ block: "start", behavior: "smooth" });
    }
  }

  root.setAttribute("data-org-ready", "");
  nodes.forEach((node) => node.addEventListener("click", () => select(node.dataset.orgNode, true)));
  root.querySelectorAll("[data-org-jump]").forEach((button) =>
    button.addEventListener("click", () => select(button.dataset.orgJump, false)));
  if (nodes.length) select(nodes[0].dataset.orgNode, false);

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
      }
      if (person) {
        person.dataset.state = item.state;
        person.querySelector("[data-person-state]").textContent = item.state_label;
      }
    });
    root.querySelector("[data-org-progress-title]").textContent =
      data.running ? `正在查：${data.finished}／${data.total}` : `查完了：${data.total} 個都結束了`;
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
        refresh();
      })
      .catch(() => window.setTimeout(poll, 10000));  // 網路斷一下就晚點再問
  }
  if (running()) poll();
})();
