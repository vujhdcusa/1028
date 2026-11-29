// 網址指到收合段落（#candidate-schedules、#quota-part…）時打開它，頁內連結與表單送出後回來都適用（2026-11-30）
(() => {
  const openTarget = () => {
    const id = decodeURIComponent(location.hash.slice(1));
    let target = id && document.getElementById(id);
    if (!target) return;
    // #quota-part 是段落上方的標題：打開緊接著的那一段
    if (/^H\d$/.test(target.tagName) && target.id === "quota-part") target = target.nextElementSibling;
    const fold = target.querySelector(":scope > details.ap-fold");
    if (!fold) return;
    fold.open = true;
    target.scrollIntoView();
  };
  window.addEventListener("hashchange", openTarget);
  openTarget();
})();
