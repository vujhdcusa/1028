// 學生端 v2：畢業門檻工作台（2026-11-11 建立，2026-11-16 改成工作台）
// 1. 十格學期條：點格子只顯示那一學期的細節（沒有 JS 時，所有有不及格的學期細節都直接列出）
// 2. 積木牆（11-29 取代圓環）：積木從上方掉下來疊好、色塊長到實際比例，數字跟著跳；系統設定「減少動態」時直接顯示
// 3. 點積木 → 下面換成那一塊的細項；第一次打開已達成的會畫勾；勾「我覺得我過了」的課會寫進給導師的訊息
// 4. 「問導師」「請科辦確認」這類下一步：把內容先填進下方詢問框
(function () {
  const root = document.querySelector(".g2grad");
  if (!root) return;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const strip = root.querySelector("[data-term-strip]");
  if (strip) {
    const cells = [...strip.querySelectorAll(".g2-term")];
    const panels = [...root.querySelectorAll(".g2-detail")];
    const show = (cell) => {
      cells.forEach((c) => c.setAttribute("aria-pressed", String(c === cell)));
      const id = cell.getAttribute("aria-controls");
      panels.forEach((p) => { p.hidden = p.id !== id; });
    };
    cells.forEach((cell) => cell.addEventListener("click", () => show(cell)));
    // 預設打開：最近一個有不及格的學期；沒有的話，打開最近結束的學期
    const ended = cells.filter((c) => !c.classList.contains("future"));
    const first = [...ended].reverse().find((c) => c.classList.contains("warn")) || ended[ended.length - 1];
    if (first) show(first);
    if (!reduce) strip.classList.add("is-animated");
  }

  // ---- 總覽動畫：環、量表、數字 ----
  const top = root.querySelector("[data-gd-top]");
  const grow = [...root.querySelectorAll("[data-credit-bars], [data-gd-ring]")];
  const counters = [...root.querySelectorAll("[data-count]")];
  const countUp = (el) => {
    const end = Number(el.dataset.count);
    if (!Number.isFinite(end) || end <= 0 || document.hidden) return;
    // 11-26：第一個畫面開始畫時才從 0 跳起；動畫沒跑，數字維持伺服器印的正確值（不會卡在 0）
    let start = null;
    const dur = 1300;
    const tick = (now) => {
      if (start === null) start = now;
      const t = Math.min((now - start) / dur, 1);
      el.textContent = String(Math.round(end * (1 - Math.pow(1 - t, 3))));
      if (t < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  };
  if (top && !reduce && "IntersectionObserver" in window) {
    grow.forEach((el) => el.classList.add("is-waiting"));
    let started = false;
    const go = () => {
      if (started) return;
      started = true;
      setTimeout(() => grow.forEach((el) => el.classList.remove("is-waiting")), 40);
      counters.forEach(countUp);
    };
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) { go(); io.disconnect(); }
    }, { threshold: 0.25 });
    io.observe(top);
    // 保底：分頁在背景、觀察器沒觸發時，幾秒後也一定顯示實際值，不能停在 0
    setTimeout(() => { io.disconnect(); if (!started) { started = true; grow.forEach((el) => el.classList.remove("is-waiting")); } }, 4000);
  }

  // ---- 積木牆（11-29）：點一塊積木，下面只顯示那一塊的細項 ----
  // 沒有 JS 時所有細項都列出來；有 JS 才收成「一次看一塊」，預設打開第一個還沒達成的（模板已把它排在最前面）
  const panels = [...root.querySelectorAll("[data-gd-block]")];
  const bricks = [...root.querySelectorAll("[data-open-block]")];
  const showPanel = (key, brick, scroll) => {
    const panel = panels.find((p) => p.dataset.gdBlock === key);
    if (!panel) return;
    panels.forEach((p) => { p.hidden = p !== panel; p.classList.toggle("is-shown", p === panel); });
    bricks.forEach((b) => b.setAttribute("aria-current", String(b === brick || (!brick && b.dataset.openBlock === key && !b.dataset.slot))));
    // 證照積木：把點到的那一張在細項裡框起來
    panel.querySelectorAll(".g2-slot").forEach((slot) => {
      slot.classList.toggle("is-picked", Boolean(brick && brick.dataset.slot !== undefined && slot.dataset.slot === brick.dataset.slot));
    });
    if (panel.dataset.result === "met" && !panel.dataset.seen && !reduce) { // 已達成的第一次打開時畫勾
      panel.dataset.seen = "1";
      panel.classList.remove("is-new-met");
      void panel.offsetWidth;
      panel.classList.add("is-new-met");
    }
    if (scroll) {
      const box = panel.getBoundingClientRect();
      if (box.top < 0 || box.top > window.innerHeight * 0.6) {
        panel.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
      }
      panel.focus({ preventScroll: true });
    }
  };
  if (panels.length && bricks.length) {
    const hint = root.querySelector("[data-gb-hint]");
    if (hint) hint.hidden = false;
    showPanel(panels[0].dataset.gdBlock, null, false);
    bricks.forEach((brick) => {
      brick.addEventListener("click", (event) => {
        event.preventDefault();
        showPanel(brick.dataset.openBlock, brick, true);
      });
    });
  }

  // ---- 「我覺得我過了」：勾起來的課自動寫進給導師的訊息 ----
  panels.forEach((panel) => {
    const button = panel.querySelector("[data-claim-btn]");
    const boxes = [...panel.querySelectorAll("input[data-claim]")];
    if (!button || !boxes.length) return;
    const base = button.dataset.prefill;
    const label = button.textContent;
    const item = button.dataset.itemName || "";
    boxes.forEach((box) => box.addEventListener("change", () => {
      const picked = boxes.filter((b) => b.checked).map((b) => b.value);
      button.classList.toggle("is-picked", picked.length > 0);
      if (picked.length) {
        button.dataset.prefill = `畢業門檻的${item}顯示這些課還沒過或還沒修，但我已經修過及格了，請導師幫我確認：${picked.join("、")}。`;
        button.textContent = `請導師確認勾選的 ${picked.length} 門`;
      } else {
        button.dataset.prefill = base;
        button.textContent = label;
      }
    }));
  });

  // ---- 下一步：要問人的，先把內容填進詢問框 ----
  const ask = root.querySelector("#gd-ask");
  const note = ask ? ask.querySelector("textarea[name=note]") : null;
  root.querySelectorAll("[data-prefill]").forEach((button) => {
    button.addEventListener("click", (event) => {
      if (!note) return;
      event.preventDefault();
      if (!note.value.trim() || note.dataset.filled === "1") {
        note.value = button.dataset.prefill;
        note.dataset.filled = "1";
      }
      ask.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "center" });
      ask.classList.remove("is-flash");
      void ask.offsetWidth;
      ask.classList.add("is-flash");
      note.focus({ preventScroll: true });
    });
  });
  if (note) note.addEventListener("input", () => { note.dataset.filled = "0"; });
})();
