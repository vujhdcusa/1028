// 長清單工具列的「篩選」開關（2026-11-30 走查 W01～W03）。
// 篩選區平常收起；網址上已有篩選條件時，伺服器端就會直接展開（沒有這支程式也看得到目前條件）。
(() => {
  document.querySelectorAll("[data-list-filter-toggle]").forEach((button) => {
    const panel = document.getElementById(button.getAttribute("aria-controls"));
    if (!panel) return;
    button.addEventListener("click", () => {
      const open = panel.hidden;
      panel.hidden = !open;
      button.setAttribute("aria-expanded", open ? "true" : "false");
      if (open) {
        const first = panel.querySelector("select, input, a");
        if (first) first.focus({ preventScroll: true });
      }
    });
  });
})();
