/* 首頁六幕連成一段動畫（2026-11-25 使用者要求）：
   依 Canva 第 1～5 頁與參考圖（藍色資料夾海＋小人物、資料隊列、彩色資料夾、層疊方片），
   同一組資料夾一路跟著捲動飛行：散落 → 連成一條路 → 排進專一到專五 → 走向三個下一站 → 被聚焦 → 組成資料包。
   每一幕的落點讀那一幕原本元素的位置，手機、平板、電腦都會對齊；構圖與顏色不變。
   效能（使用者回報很卡）：落點只在載入、改變視窗大小時量一次並存成「頁面座標」；捲動時只改 transform 與 opacity
   （交給顯示卡，不重排版面）。資料夾最大約 120px，飛到卡片中央後淡出、讓卡片浮現，不會蓋滿畫面。
   要求減少動態效果、或選了「精簡」特效時不播放，維持原本的靜態六幕。 */
(function () {
  "use strict";
  var body = document.body;
  if (!body || body.dataset.page !== "public-home") return;
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var lite = document.documentElement.getAttribute("data-perf") === "lite";
  if (reduce || lite || !window.requestAnimationFrame) return;

  var scenes = Array.prototype.slice.call(document.querySelectorAll("[data-story-step]"));
  if (scenes.length !== 6) return;
  var isPhone = window.innerWidth < 600;
  var N = isPhone ? 12 : 16;          // 手機少飛幾個
  var BASE_W = 100, BASE_H = 78;      // 資料夾的基本大小；實際大小用 scale 調，不改寬高
  var MAX_W = isPhone ? 84 : 120;
  var BLUE = [74, 112, 204], PAPER = [241, 237, 228], GRAY = [216, 212, 204];

  var layer = document.createElement("div");
  layer.className = "story-flight";
  layer.setAttribute("aria-hidden", "true");
  var flyers = [];
  for (var k = 0; k < N; k++) {
    var el = document.createElement("span");
    el.className = "story-flight__folder";
    el.style.width = BASE_W + "px";
    el.style.height = BASE_H + "px";
    layer.appendChild(el);
    flyers.push(el);
  }
  var srcPerson = scenes[0].querySelector(".story-person");
  var person = srcPerson ? srcPerson.cloneNode(true) : null;
  if (person) { person.classList.remove("story-person"); person.classList.add("story-flight__person"); layer.appendChild(person); }
  body.appendChild(layer);
  document.documentElement.classList.add("story-live");

  function q(scene, sel) { return Array.prototype.slice.call(scene.querySelectorAll(sel)); }
  function rgb(value) { var m = /rgba?\((\d+),\s*(\d+),\s*(\d+)/.exec(value || ""); return m ? [+m[1], +m[2], +m[3]] : BLUE; }
  // 頁面座標（加上目前捲動量），只在量測時呼叫
  function pageBox(e) { var r = e.getBoundingClientRect(); return { x: r.left + window.scrollX, y: r.top + window.scrollY, w: r.width, h: r.height }; }
  function fit(b, rot, o, c, primary) {   // 把資料夾放在 b 的中央，最大 MAX_W
    var w = Math.min(b.w, MAX_W), h = w / 1.28;
    return { x: b.x + (b.w - w) / 2, y: b.y + (b.h - h) / 2, w: w, rot: rot, o: o, c: c, primary: !!primary };
  }

  var layouts = [], centers = [], personPts = null, docH = 0;
  function measure() {
    var fs = q(scenes[0], ".story-folder");
    var L = [];
    // 第一幕：資料夾海（取前 N 個資料夾的原位）
    L.push(fs.slice(0, N).map(function (f) {
      var b = pageBox(f);
      return { x: b.x, y: b.y, w: b.w, rot: parseFloat(f.style.getPropertyValue("--r")) || 0, o: 1, c: BLUE };
    }));
    // 第二幕：沿著那條路的五個點，每點疊幾個
    var gs = q(scenes[1], ".link-map__folder").map(pageBox);
    var l2 = [];
    for (var a = 0; a < N; a++) {
      var g = gs[a % gs.length], j = Math.floor(a / gs.length);
      l2.push({ x: g.x + j * 5, y: g.y - j * 5, w: g.w, rot: (j - 1) * 4, o: j === 0 ? 1 : Math.max(0, 0.8 - j * 0.2), c: BLUE });
    }
    L.push(l2);
    // 第三～六幕：飛到卡片中央後淡出，讓卡片浮現；其餘的夾在卡片上緣
    var defs = [[".stop", -5], [".ticket", 0], [".focus-card", 0], [".bundle-stack span", 0]];
    defs.forEach(function (d, idx) {
      var els = q(scenes[idx + 2], d[0]);
      var boxes = els.map(pageBox);
      var colors = els.map(function (e) {
        if (idx === 0) return rgb(getComputedStyle(e).backgroundColor);
        if (idx === 1) return PAPER;
        if (idx === 2) return e.classList.contains("is-match") ? BLUE : GRAY;
        return BLUE;
      });
      var out = [];
      for (var a2 = 0; a2 < N; a2++) {
        var bi = a2 % boxes.length, b = boxes[bi], jj = Math.floor(a2 / boxes.length);
        if (jj === 0) { out.push(fit(b, d[1], 1, colors[bi], true)); continue; }
        if (idx === 3 || jj > 2) { out.push(fit(b, 0, 0, colors[bi])); continue; }   // 最後一幕全收進方片；每張卡最多夾兩個
        var sw = Math.min(b.w * 0.36, 64), sh = sw / 1.28;
        out.push({ x: b.x + b.w - sw - 10 - jj * 8, y: b.y - sh * 0.9 - jj * 3, w: sw, rot: d[1] + (jj % 2 ? 5 : -5), o: 0.7 - jj * 0.15, c: colors[bi] });
      }
      L.push(out);
    });
    layouts = L;
    centers = scenes.map(function (s) { var b = pageBox(s); return b.y + Math.min(b.h, window.innerHeight) / 2; });
    if (srcPerson && gs.length) personPts = { start: pageBox(srcPerson), first: gs[0], last: gs[gs.length - 1] };
    docH = document.documentElement.scrollHeight;
  }

  function mix(a, b, t) { return a + (b - a) * t; }
  function ease(t) { return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; }

  function where(scrollY) {
    var vh = window.innerHeight;
    var mid = scrollY + vh * 0.5;
    // 最後一幕在頁尾，中線到不了它的中央：越接近頁尾，中線越往下推
    var near = Math.min(1, Math.max(0, 1 - (docH - (scrollY + vh)) / (vh * 0.8)));
    mid += Math.max(0, centers[5] - mid) * near;
    if (mid <= centers[0]) return { i: 0, t: 0 };
    for (var i = 0; i < 5; i++) {
      if (mid <= centers[i + 1]) {
        var raw = (mid - centers[i]) / (centers[i + 1] - centers[i]);
        return { i: i, t: Math.min(1, Math.max(0, (raw - 0.18) / 0.64)) };   // 每一幕中央附近停住
      }
    }
    return { i: 5, t: 0 };
  }

  var px = 0, py = 0;   // 封面景深：跟著滑鼠微微移動
  window.addEventListener("pointermove", function (e) {
    if (window.scrollY > window.innerHeight) return;
    px = (e.clientX / window.innerWidth - 0.5) * 2; py = (e.clientY / window.innerHeight - 0.5) * 2; schedule();
  }, { passive: true });

  var lastKey = "";
  function frame() {
    ticking = false;
    var sy = window.scrollY;
    var pos = where(sy);
    var t = ease(pos.t);
    var key = pos.i + ":" + t.toFixed(3) + ":" + Math.round(sy) + ":" + px.toFixed(2) + py.toFixed(2);
    if (key === lastKey) return;
    lastKey = key;
    var A = layouts[pos.i], B = layouts[Math.min(5, pos.i + 1)];
    var landA = 1 - t, landB = t;     // 這一幕、下一幕卡片的浮現程度
    for (var n = 0; n < N; n++) {
      var a = A[n], b = B[n];
      var x = mix(a.x, b.x, t), y = mix(a.y, b.y, t) - sy, w = mix(a.w, b.w, t), rot = mix(a.rot, b.rot, t);
      var oa = a.primary ? a.o * (1 - landA) : a.o;
      var ob = b.primary ? b.o * (1 - landB) : b.o;
      var o = mix(oa, ob, t);
      if (pos.i === 0 && t < 0.05) { var depth = (n % 5 + 1) / 5; x += px * 10 * depth; y += py * 6 * depth; }
      var f = flyers[n];
      f.style.transform = "translate3d(" + x.toFixed(1) + "px," + y.toFixed(1) + "px,0) rotate(" + rot.toFixed(1) + "deg) scale(" + (w / BASE_W).toFixed(3) + ")";
      f.style.opacity = o.toFixed(2);
      var c = a.c === b.c ? a.c : [mix(a.c[0], b.c[0], t) | 0, mix(a.c[1], b.c[1], t) | 0, mix(a.c[2], b.c[2], t) | 0];
      f.style.backgroundColor = "rgb(" + c.join(",") + ")";
    }
    for (var s = 2; s < 6; s++) {
      var land = pos.i === s ? landA : pos.i + 1 === s ? landB : 0;
      scenes[s].style.setProperty("--land", land.toFixed(2));
    }
    if (person && personPts) {   // 小人物：第一幕站著，第二幕沿路走到最後一個資料夾，之後淡出
      var P = personPts, xx, yy, po = 1;
      if (pos.i === 0) { xx = mix(P.start.x, P.first.x + P.first.w * 0.3, t); yy = mix(P.start.y, P.first.y - P.start.h * 0.85, t); }
      else if (pos.i === 1) { xx = mix(P.first.x, P.last.x, t) + P.first.w * 0.3; yy = mix(P.first.y, P.last.y, t) - P.start.h * 0.85; po = 1 - Math.max(0, (t - 0.7) / 0.3); }
      else { xx = P.last.x; yy = P.last.y; po = 0; }
      person.style.transform = "translate3d(" + xx.toFixed(1) + "px," + (yy - sy).toFixed(1) + "px,0)";
      person.style.width = P.start.w + "px";
      person.style.opacity = po.toFixed(2);
      person.classList.toggle("is-walking", pos.i <= 1 && pos.t > 0.02 && pos.t < 0.98);
    }
  }

  var ticking = false;
  function schedule() { if (!ticking) { ticking = true; requestAnimationFrame(frame); } }
  var resizeTimer = 0;
  function remeasure() { clearTimeout(resizeTimer); resizeTimer = setTimeout(function () { measure(); lastKey = ""; schedule(); }, 120); }
  window.addEventListener("scroll", schedule, { passive: true });
  window.addEventListener("resize", remeasure);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(remeasure);
  window.addEventListener("load", remeasure);
  measure();
  schedule();
})();
