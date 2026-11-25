/* 首頁 8 幕短片（2026-11-25）：畫面固定，捲動＝推進鏡頭。
   給每一幕 --t（-1 進場前、0 正中、1 離場後）與 --vis（0～1），各幕的動作寫在 css/home-film.css。
   另外負責：① 3D 資料夾海（參考 img-003）② 前排資料夾飛起來排成斜向隊列（參考 img-009）③ 短片後那段話逐字亮起。
   效能：位置只在載入與改變視窗大小時量；捲動時只改 transform、opacity 與 CSS 變數。
   要求減少動態時不跑短片（CSS 會改成一幕一幕排），只畫資料夾海與把那段話整段亮起。 */
(function () {
  "use strict";
  var film = document.querySelector("[data-film]");
  if (!film) return;
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var stage = film.querySelector("[data-film-stage]");
  var chapters = Array.prototype.slice.call(film.querySelectorAll("[data-ch]"));
  var dots = Array.prototype.slice.call(film.querySelectorAll(".film__dots li"));
  var C = chapters.length;
  var isPhone = window.innerWidth < 600;

  // ---- ① 3D 資料夾海：直立資料夾一排排往遠方，中間留走道給小人物 ----
  var sea = film.querySelector("[data-film-sea]");
  var cam = document.createElement("div");
  cam.className = "film__cam";
  var rows = isPhone ? 9 : 11, cols = isPhone ? 7 : 13, gapX = isPhone ? 104 : 150, depth = isPhone ? 210 : 200;
  var mid = Math.floor(cols / 2), sources = [];
  for (var r = rows - 1; r >= 0; r--) {
    for (var c = 0; c < cols; c++) {
      if (c === mid && r < 4) continue;
      var f = document.createElement("span");
      f.className = "film__seafolder" + (r > 6 ? " is-far" : "");
      f.style.transform = "translate3d(" + ((c - mid) * gapX + (r % 2 ? gapX * 0.18 : 0)) + "px,0," + (-r * depth) + "px)";
      cam.appendChild(f);
      if (r < 2) sources.push({ el: f, c: c, r: r });
    }
  }
  if (sea) sea.appendChild(cam);

  // ---- 短片後那段話：逐字亮起 ----
  var say = document.querySelector("[data-say]");
  var sayChars = [];
  if (say) {
    var text = say.textContent;
    say.textContent = "";
    for (var i = 0; i < text.length; i++) { var s = document.createElement("span"); s.textContent = text[i]; say.appendChild(s); sayChars.push(s); }
    say.setAttribute("data-split", "1");
    if (reduce) sayChars.forEach(function (x) { x.classList.add("is-lit"); });
  }
  if (reduce || !stage || !C) return;

  // ---- ② 飛行資料夾 ----
  // 2026-11-25 使用者回報資料夾黏成一排：數量與間距跟著螢幕寬度，相鄰兩個至少隔一個資料夾寬
  var isTablet = !isPhone && window.innerWidth < 900;
  var N = isPhone ? 7 : (isTablet ? 9 : 11);
  sources.sort(function (a, b) { return a.r - b.r || Math.abs(a.c - mid) - Math.abs(b.c - mid); });
  sources = sources.slice(0, N);
  // 由左到右對應隊列由左下到右上，飛行路線不交叉，半路才不會擠成一直排
  sources.sort(function (a, b) { return a.c - b.c || b.r - a.r; });
  sources.forEach(function (x) { x.el.classList.add("is-source"); });   // 這幾個會「飛起來」，原位跟著變淡
  var layer = film.querySelector("[data-film-flyers]");
  var flyers = [];
  for (var n = 0; n < N; n++) { var fl = document.createElement("span"); fl.className = "film__flyer"; layer.appendChild(fl); flyers.push(fl); }
  var BLUE = [79, 132, 220], BRIGHT = [56, 152, 236];
  var QUEUE = [[229, 183, 189], [223, 176, 127], [174, 191, 232], [212, 189, 114], [169, 182, 194]];
  var L0 = [], L1 = [];

  function measure() {
    var sr = stage.getBoundingClientRect();
    var saved = chapters[0].style.getPropertyValue("--t");
    chapters[0].style.setProperty("--t", "0");      // 鏡頭回到原位再量
    L0 = sources.map(function (s) {
      var b = s.el.getBoundingClientRect();
      return { x: b.left - sr.left, y: b.top - sr.top, w: b.width, ry: 0, c: BLUE };
    });
    chapters[0].style.setProperty("--t", saved);
    // 斜向隊列：左下往右上，越遠越小、側轉看得到厚度；中間空一格放一個亮藍色（參考 img-009）
    var W = sr.width, H = sr.height, half = Math.floor(N / 2);
    var base = isPhone ? Math.min(58, W * 0.15) : (isTablet ? Math.min(84, W * 0.11) : Math.min(100, W * 0.08));
    var x0 = isPhone ? 0.06 : (isTablet ? 0.10 : 0.30), x1 = isPhone ? 0.84 : 0.92;
    var y0 = isPhone ? 0.92 : 0.90, y1 = isPhone ? 0.45 : (isTablet ? 0.40 : 0.20);
    L1 = [];
    for (var a = 0; a < N; a++) {
      var uu = a / (N - 1);
      L1.push({ x: W * (x0 + (x1 - x0) * uu), y: H * (y0 + (y1 - y0) * uu) - base * 0.4,
                w: a === half ? base * 1.35 : base * (1 - uu * 0.35), ry: a === half ? -16 : -44,
                c: a === half ? BRIGHT : QUEUE[a % QUEUE.length] });
    }
  }

  function clamp(v, a, b) { return Math.min(b, Math.max(a, v)); }
  function mix(a, b, t) { return a + (b - a) * t; }
  function ease(t) { return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; }

  var lastP = -1;
  function frame() {
    ticking = false;
    var rect = film.getBoundingClientRect();
    var vh = window.innerHeight;
    var span = Math.max(1, rect.height - vh);
    var p = clamp(-rect.top / span, 0, 1) * (C - 1);
    if (Math.abs(p - lastP) > 0.0005) {
      lastP = p;
      for (var k = 0; k < C; k++) {
        var d = p - k, vis = clamp(1 - Math.abs(d) * 1.7, 0, 1);
        var ch = chapters[k];
        ch.style.setProperty("--t", clamp(d, -1, 1).toFixed(3));
        ch.style.setProperty("--vis", vis.toFixed(3));
        ch.classList.toggle("is-on", vis > 0.001);
        if (dots[k]) dots[k].classList.toggle("is-on", Math.round(p) === k);
      }
      if (sea) sea.style.setProperty("--lift", clamp(p * 2.5, 0, 1).toFixed(2));
      // 資料夾從海裡飛起來 → 排成隊列 → 到第三幕前淡出
      var o = p < 1 ? clamp(p * 4, 0, 1) : clamp(1 - (p - 1) * 2.4, 0, 1);
      layer.style.opacity = o.toFixed(3);
      if (o > 0) {
        for (var n2 = 0; n2 < N; n2++) {
          var A = L0[n2], B = L1[n2];
          var t = ease(clamp(p * 1.3 - n2 * 0.3 / N, 0, 1));   // 一個接一個起飛，彼此錯開
          var x = mix(A.x, B.x, t), y = mix(A.y, B.y, t), w = mix(A.w, B.w, t), ry = mix(A.ry, B.ry, t);
          var col = [mix(A.c[0], B.c[0], t) | 0, mix(A.c[1], B.c[1], t) | 0, mix(A.c[2], B.c[2], t) | 0];
          var el = flyers[n2];
          el.style.transform = "translate3d(" + x.toFixed(1) + "px," + y.toFixed(1) + "px,0) perspective(700px) rotateY(" + ry.toFixed(1) + "deg) scale(" + (w / 100).toFixed(3) + ")";
          el.style.backgroundColor = "rgb(" + col.join(",") + ")";
        }
      }
    }
    // 那段話逐字亮起
    if (sayChars.length) {
      var sr2 = say.getBoundingClientRect();
      var prog = clamp((vh * 0.85 - sr2.top) / (sr2.height + vh * 0.35), 0, 1);
      var lit = Math.round(prog * sayChars.length);
      for (var q = 0; q < sayChars.length; q++) sayChars[q].classList.toggle("is-lit", q < lit);
    }
  }

  var ticking = false;
  function schedule() { if (!ticking) { ticking = true; requestAnimationFrame(frame); } }
  var timer = 0;
  function remeasure() { clearTimeout(timer); timer = setTimeout(function () { measure(); lastP = -1; schedule(); }, 120); }
  window.addEventListener("scroll", schedule, { passive: true });
  window.addEventListener("resize", remeasure);
  window.addEventListener("load", remeasure);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(remeasure);
  // 視角跟著滑鼠稍微偏移（只在第一幕）
  window.addEventListener("pointermove", function (e) {
    if (lastP > 0.6 || !sea) return;
    sea.style.perspectiveOrigin = (50 + (e.clientX / window.innerWidth - 0.5) * 12).toFixed(1) + "% " + (-12 + (e.clientY / window.innerHeight - 0.5) * 8).toFixed(1) + "%";
  }, { passive: true });
  measure();
  schedule();
})();
