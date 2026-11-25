// 共用開關的即時反應（2026-11-26 使用者：按下去都沒反應）。樣式見 css/switch.css。
// 1. 按鈕型（功能開關頁）：按下時先把開關翻到新狀態，再讓表單照常送出、重新載入頁面。
// 2. 勾選框型：表單有 data-switch-autosave 時，一按就自動儲存（只有一個開關的表單才用）。
(() => {
  document.addEventListener("click", (event) => {
    const button = event.target.closest("button.pill-switch[role='switch']");
    if (!button) return;
    if (button.getAttribute("aria-busy") === "true") { event.preventDefault(); return; }
    const on = button.getAttribute("aria-checked") !== "true";
    // 表單送出要在這次點擊之後才發生，先讓畫面翻過去，使用者馬上看得到有反應
    button.setAttribute("aria-checked", on ? "true" : "false");
    button.setAttribute("aria-busy", "true");
    const hint = button.parentElement && button.parentElement.querySelector("[data-switch-hint]");
    if (hint) hint.textContent = on ? "開啟中，正在儲存…" : "關閉中，正在儲存…";
  });
  document.addEventListener("change", (event) => {
    const box = event.target;
    if (!box.matches || !box.matches(".pill-switch__input")) return;
    const form = box.closest("form[data-switch-autosave]");
    if (!form) return;
    const hint = form.querySelector("[data-switch-hint]");
    if (hint) hint.textContent = "正在儲存…";
    if (form.requestSubmit) form.requestSubmit(); else form.submit();
  });
})();
