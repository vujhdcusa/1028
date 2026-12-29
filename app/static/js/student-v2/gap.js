// 學生端 v2：缺件檢查頁（2026-11-11）
// 收合區塊仍支援直接前往導師確認與下載位置。
(() => {
  const page = document.querySelector(".g2gap");
  const button = page.querySelector("[data-gap-fold]");
  const sections = [...page.querySelectorAll("[data-gap-section]")];
  const sync = () => {
    button.textContent = sections.some(section => section.open) ? "全部收合" : "全部展開";
  };
  button.hidden = false;
  button.addEventListener("click", () => {
    const open = !sections.some(section => section.open);
    sections.forEach(section => { section.open = open; });
    sync();
  });
  sections.forEach(section => section.addEventListener("toggle", sync));
  function reveal(hash) {
    const target = document.getElementById(hash.slice(1));
    if (!target || !page.contains(target)) return;
    for (let section = target.closest("details"); section; section = section.parentElement.closest("details")) {
      section.open = true;
    }
    target.scrollIntoView({ block: "start" });
  }
  document.addEventListener("click", event => {
    const link = event.target.closest('a[href^="#"]');
    if (link && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) reveal(link.hash);
  });
  window.addEventListener("hashchange", () => reveal(location.hash));
  if (location.hash) reveal(location.hash);
  // 12-01 走查：從備審預覽按「下載…表單」跳過來時，頁面載完後圖表、動畫還會改變高度，捲過頭 492px → 載完再對準一次
  window.addEventListener("load", () => { if (location.hash) setTimeout(() => reveal(location.hash), 80); });
  sync();
})();

// 備審目錄的加權長條捲進畫面才依序長出來。
(function () {
  const toc = document.querySelector(".g2gap [data-toc-bars]");
  if (!toc || window.matchMedia("(prefers-reduced-motion: reduce)").matches || !("IntersectionObserver" in window)) return;
  toc.querySelectorAll(".toc__bar i").forEach((bar, i) => bar.style.setProperty("--delay", `${i * 0.08}s`));
  toc.classList.add("is-waiting");
  const io = new IntersectionObserver((entries) => {
    if (entries.some((e) => e.isIntersecting)) {
      setTimeout(() => toc.classList.remove("is-waiting"), 30);
      io.disconnect();
    }
  }, { threshold: 0.2 });
  io.observe(toc);
  // 保底：分頁在背景、觀察器沒觸發時，幾秒後也一定顯示，不能停在 0
  setTimeout(() => { io.disconnect(); toc.classList.remove("is-waiting"); }, 4000);
})();
