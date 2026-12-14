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
})();
