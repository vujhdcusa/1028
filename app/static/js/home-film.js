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
  var rows = isPhone ? 9 : 11, cols = isPhone ? 7 : 13, gapX = isPhone ? 104 : 150;
  var mid = Math.floor(cols / 2), sources = [], seaFolders = [];
  for (var r = rows - 1; r >= 0; r--) {
    for (var c = 0; c < cols; c++) {
      if (c === mid && r < 4) continue;
      var f = document.createElement("span");
      f.className = "film__seafolder" + (r > 6 ? " is-far" : "");
      cam.appendChild(f);
      seaFolders.push({ el: f, c: c, r: r });
      if (r < 2) sources.push({ el: f, c: c, r: r });
    }
  }
  if (sea) sea.appendChild(cam);

  // 2026-11-30 使用者：首頁資料夾又連在一起（11 月已經修過一次又出現）。
  // 原因：以前每排前後固定差 200px，透視越遠壓得越扁，後面幾排在畫面上的上下間距比資料夾本身還矮，就疊在一起；
  //       滑鼠讓視角往下偏時更嚴重；畫面越矮（筆電、平板）越早疊。改深度數字只能修一種螢幕，所以每次都會再出現。
  // 根治：不寫死深度，依「實際畫面高度、實際資料夾高度、視角最低的位置」算每一排的深度，
  //       保證每一排在畫面上的底邊一定比前一排的頂邊高（再留 6% 間隔）。任何螢幕尺寸、任何滑鼠位置都成立；
  //       改視窗大小時重算。tests/test_home_folder_sea.py 用真的瀏覽器在三種寬度量，疊在一起就失敗。
  var SEA_PERSPECTIVE = 640;   // 和 css/home-film.css 的 .film__sea perspective 一致
  var SEA_TOP = 0.64;          // .film__seafolder 的 top
  var SEA_ORIGIN_LOW = -0.08;  // 視角最低的位置：-12% 加上滑鼠最多往下 4%（見下方 pointermove）
  function seaDepths() {
    var H = (sea && sea.clientHeight) || window.innerHeight;
    var h = (seaFolders.length ? seaFolders[0].el.offsetHeight : 92) * 1.12;   // 含上緣頁籤（::before 往上 11%）
    var k = (1 + h / ((SEA_TOP - SEA_ORIGIN_LOW) * H)) * 1.06;
    var d = [0];
    for (var i = 1; i < rows; i++) d.push((SEA_PERSPECTIVE + d[i - 1]) * k - SEA_PERSPECTIVE);
    return d;
  }
  function placeSea() {
    var d = seaDepths();
    seaFolders.forEach(function (s) {
      s.el.style.transform = "translate3d(" + ((s.c - mid) * gapX + (s.r % 2 ? gapX * 0.18 : 0)) + "px,0," + (-d[s.r]).toFixed(0) + "px)";
    });
  }
  placeSea();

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

  // ---- ④ 資管科小助手：捲到第四幕時蹦出來；可以拖著走；點一下（或 Enter／空白鍵）打開介紹卡 ----
  var helper = film.querySelector("[data-helper]");
  var card = document.getElementById("helper-card");
  function placeCard() {
    if (!helper || !card) return;
    var b = helper.getBoundingClientRect(), w = Math.min(320, window.innerWidth - 32);
    var x = b.right + 12 + w > window.innerWidth - 16 ? b.left - w - 12 : b.right + 12;
    x = Math.max(16, Math.min(x, window.innerWidth - w - 16));
    var y = Math.max(80, Math.min(b.top, window.innerHeight - 340));
    card.style.setProperty("--cx", x + "px"); card.style.setProperty("--cy", y + "px");
  }
  function openCard(open) {
    if (!card) return;
    card.hidden = !open; helper.setAttribute("aria-expanded", String(open));
    if (open) placeCard();
  }
  if (helper) {
    var dx = 0, dy = 0, start = null, moved = false;
    helper.addEventListener("pointerdown", function (e) {
      start = { x: e.clientX, y: e.clientY, dx: dx, dy: dy }; moved = false;
      helper.setPointerCapture(e.pointerId);
    });
    helper.addEventListener("pointermove", function (e) {
      if (!start) return;
      var mx = e.clientX - start.x, my = e.clientY - start.y;
      if (!moved && Math.abs(mx) + Math.abs(my) < 6) return;
      moved = true; helper.classList.add("is-dragging");
      var hb = stage ? stage.getBoundingClientRect() : { width: window.innerWidth, height: window.innerHeight };
      dx = Math.max(-hb.width * 0.5, Math.min(hb.width * 0.4, start.dx + mx));
      dy = Math.max(-hb.height * 0.25, Math.min(hb.height * 0.5, start.dy + my));
      helper.style.setProperty("--dx", dx + "px"); helper.style.setProperty("--dy", dy + "px");
      if (card && !card.hidden) placeCard();
    });
    function end() { if (!start) return; helper.classList.remove("is-dragging"); if (!moved) openCard(card && card.hidden); start = null; }
    helper.addEventListener("pointerup", end);
    helper.addEventListener("pointercancel", function () { start = null; helper.classList.remove("is-dragging"); });
    helper.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openCard(card && card.hidden); } });
    if (card) {
      card.querySelector("[data-helper-close]").addEventListener("click", function () { openCard(false); helper.focus(); });
      document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !card.hidden) { openCard(false); helper.focus(); } });
    }
    if (reduce) helper.classList.add("is-popped");
  }

  // 短片後的六格功能：捲到才依序浮現
  var reveal = document.querySelector("[data-reveal]");
  if (reveal) {
    if (reduce || !("IntersectionObserver" in window)) { reveal.classList.add("is-in"); }
    else { var io = new IntersectionObserver(function (es) { es.forEach(function (e) { if (e.isIntersecting) { reveal.classList.add("is-in"); io.disconnect(); } }); }, { threshold: 0.2 }); io.observe(reveal); }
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
  var L0 = [], L1 = [], L2 = [];
  var sheets = Array.prototype.slice.call(film.querySelectorAll(".film__sheet"));
  var TAN30 = Math.tan(30 * Math.PI / 180);
  function rgb(str) { var m = (str || "").match(/\d+/g); return m ? [+m[0], +m[1], +m[2]] : BLUE; }

  function measure() {
    // 11-29 使用者：「小人擋到文字」「門票蓋到小字」「拼圖蓋到文字，請距離一行以上」。
    // 每一幕量字幕的底（不含捲動位移），加一行字的高度，給 CSS 當畫面元素最高能放到哪（--capb）。
    chapters.forEach(function (ch) {
      var cap = ch.querySelector(".film__cap"), lead = cap && cap.querySelector(".story-scene__lead");
      if (!cap) return;
      var lh = lead ? parseFloat(getComputedStyle(lead).lineHeight) || 32 : 32;
      ch.style.setProperty("--capb", Math.round(cap.offsetTop + cap.offsetHeight + lh) + "px");
    });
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
    // ③ 落點：第三幕的玻璃方片（img-001）。資料夾壓扁、側傾成方片，再交給真正的方片
    L2 = [];
    for (var b = 0; b < N; b++) {
      var sh = sheets[Math.round(b * (sheets.length - 1) / Math.max(1, N - 1))];
      if (!sh) { L2.push(L1[b]); continue; }
      var sw = sh.offsetWidth, shh = sh.offsetHeight;
      L2.push({ x: sh.offsetLeft, y: sh.offsetTop + sw / 2 * TAN30, w: sw, h: shh, c: rgb(getComputedStyle(sh).backgroundColor) });
    }
  }

  function clamp(v, a, b) { return Math.min(b, Math.max(a, v)); }
  function mix(a, b, t) { return a + (b - a) * t; }
  function ease(t) { return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; }

  var HOLD = 0.3;  // 每兩幕之間頭尾各 30% 停住（11-29：0.2→0.3，使用者：動畫跑太快）
  var lastP = -1, lastRaw = -1;
  function frame() {
    ticking = false;
    var rect = film.getBoundingClientRect();
    var vh = window.innerHeight;
    var span = Math.max(1, rect.height - vh);
    var raw = clamp(-rect.top / span, 0, 1) * (C - 1);
    // 2026-11-25 使用者：「太快，沒看到字就沒了」。每兩幕之間頭尾各 HOLD 的捲動距離畫面停住（停留區），
    // 中間才換幕；換幕用 ease 讓起步、收尾放慢。所有依 p 的動作（資料夾、小助手、字幕）一起跟著停。
    var seg = Math.min(Math.floor(raw), C - 2), f = raw - seg;
    var p = seg + ease(clamp((f - HOLD) / (1 - 2 * HOLD), 0, 1));
    // 11-29：停留區裡 p 不變，但進場的 --t 還在走（見下面 enter），所以要看 raw 有沒有變，不能只看 p
    if (Math.abs(raw - lastRaw) > 0.0005) {
      lastRaw = raw; lastP = p;
      for (var k = 0; k < C; k++) {
        var d = p - k, vis = clamp(1 - Math.abs(d) * 1.7, 0, 1);
        var ch = chapters[k];
        // 11-29 使用者：「拍一張全部一次出現，沒有一張一張慢慢浮現」「拼圖拼太快」。
        // 進場的 --t（-1 → 0）原本在換幕途中就跑完，停住時已全部出現。改成從上一幕開始離開，
        // 一路跑到這一幕停留區的最後才到 0：換幕途中先出現一部分，停住後再一張一張補上。
        // 最後一幕捲到底就是 C−1，沒有後面的停留區：進場要在捲到底之前跑完（11-29 使用者：「資料都還沒收進去變壓縮」）
        var endAt = Math.min(k + HOLD, C - 1 - 0.08);
        var enter = clamp((raw - (k - 1 + HOLD)) / (endAt - (k - 1 + HOLD)), 0, 1);
        var tt = raw <= endAt ? (k === 0 ? 0 : enter - 1) : clamp(d, 0, 1);
        ch.style.setProperty("--t", tt.toFixed(3));
        ch.style.setProperty("--tc", clamp(d, -1, 1).toFixed(3));   // 字幕照原本的時間到位，停住時不再移動
        ch.style.setProperty("--vis", vis.toFixed(3));
        // 字幕等畫面停穩才出現：離正中 1/6 幕以內才開始顯示，停住時完全清楚
        ch.style.setProperty("--rest", clamp(1 - Math.abs(d) * 6, 0, 1).toFixed(3));
        ch.classList.toggle("is-on", vis > 0.001);
        if (dots[k]) dots[k].classList.toggle("is-on", Math.round(p) === k);
      }
      if (sea) sea.style.setProperty("--lift", clamp(p * 2.5, 0, 1).toFixed(2));
      if (helper) {
        var near = p > 2.52 && p < 3.75;
        if (near && !helper.classList.contains("is-popped")) helper.classList.add("is-popped");
        if (!near && helper.classList.contains("is-popped") && (p < 2.3 || p > 3.9)) { helper.classList.remove("is-popped"); openCard(false); }
      }
      // 資料夾從海裡飛起來 → 排成隊列（②）→ 慢慢壓扁、側傾成玻璃方片（③）→ 交給真正的方片
      var o = p < 1 ? clamp(p * 4, 0, 1) : clamp(1 - (p - 1.86) * 7, 0, 1);
      layer.style.opacity = o.toFixed(3);
      if (o > 0 && L2.length) {
        for (var n2 = 0; n2 < N; n2++) {
          var A = L0[n2], B = L1[n2], S = L2[n2], el = flyers[n2];
          var t = ease(clamp(p * 1.3 - n2 * 0.3 / N, 0, 1));                        // 一個接一個起飛，彼此錯開
          var m = ease(clamp((p - 1.08) * 1.6 - n2 * 0.25 / N, 0, 1));             // 變成方片，也錯開
          var x = mix(mix(A.x, B.x, t), S.x, m), y = mix(mix(A.y, B.y, t), S.y, m);
          var w = mix(A.w, B.w, t), ry = mix(mix(A.ry, B.ry, t), 0, m);
          var sx = mix(w, S.w, m) / 100, sy = mix(w * 0.78, S.h, m) / 78;
          var c1 = [mix(A.c[0], B.c[0], t), mix(A.c[1], B.c[1], t), mix(A.c[2], B.c[2], t)];
          var col = [mix(c1[0], S.c[0], m) | 0, mix(c1[1], S.c[1], m) | 0, mix(c1[2], S.c[2], m) | 0];
          el.style.transform = "translate3d(" + x.toFixed(1) + "px," + y.toFixed(1) + "px,0) perspective(700px) rotateY(" + ry.toFixed(1) +
            "deg) skewY(" + (-30 * m).toFixed(1) + "deg) scale(" + sx.toFixed(3) + "," + sy.toFixed(3) + ")";
          el.style.backgroundColor = "rgb(" + col.join(",") + ")";
          el.style.opacity = (1 - 0.45 * m).toFixed(3);
          el.style.setProperty("--m", m.toFixed(3));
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
  function remeasure() { clearTimeout(timer); timer = setTimeout(function () { placeSea(); measure(); lastP = -1; lastRaw = -1; schedule(); }, 120); }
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
