/* 自傳檢查（2026-11-25 使用者決定：固定詞表，不呼叫 AI）。
   在 A4 紙上方（儲存狀態那一行底下）放一個「檢查」區，邊打字邊更新：
   - 還有幾處【請補：…】沒填（AI 草稿在材料不夠的地方留的空格）；
   - 哪一段有像範本的句子，句子用黃底列出，點一下跳到那一段。
   不放進 A4 紙裡面，免得影響分頁與列印。詞表由伺服器放在 #bio-paragraphs-container 的 data-cliches
   （和 app/services/autobiography_style.py 的 CLICHES 同一份）。學生在 A4 紙上打的字會同步回隱藏的段落文字框，這裡讀那些文字框。 */
(function () {
  "use strict";
  var box = document.getElementById("bio-paragraphs-container");
  if (!box) return;
  var phrases = (box.getAttribute("data-cliches") || "").split("|").filter(Boolean);
  var notOnly = /不僅[^。！？]{0,30}更/;
  var blankRe = /【請補[:：]?[^】]*】|（請補上[^）]*）/g;
  var blankOnly = /^(【請補[:：]?[^】]*】|（請補上[^）]*）)$/;

  function hits(text) {
    var out = [];
    (text.match(/[^。！？!?\n]+[。！？!?]?/g) || []).forEach(function (sentence) {
      sentence = sentence.trim();
      if (!sentence || blankOnly.test(sentence)) return;
      var phrase = null;
      for (var i = 0; i < phrases.length; i++) { if (sentence.indexOf(phrases[i]) !== -1) { phrase = phrases[i]; break; } }
      if (!phrase && notOnly.test(sentence)) phrase = "不僅…更…";
      if (phrase) out.push({ sentence: sentence, phrase: phrase });
    });
    return out;
  }

  // 檢查區放在「第 N 版・儲存狀態」那一行底下（A4 紙上方）；放進 A4 工作區會被紙蓋住
  var panel = document.createElement("section");
  panel.className = "bio-check";
  panel.setAttribute("aria-live", "polite");
  panel.setAttribute("aria-label", "自傳檢查");
  panel.hidden = true;
  var savebar = document.querySelector(".bio-savebar");
  if (savebar) savebar.after(panel); else box.before(panel);

  function jump(idx) {
    var target = document.querySelector('[data-inline-paragraph="' + idx + '"]');
    var field = target && target.previousElementSibling && target.previousElementSibling.matches("textarea") ? target.previousElementSibling
      : box.querySelector('textarea.bio-para-textarea[data-para-idx="' + idx + '"]');
    if (field && window.bioFold) window.bioFold.reveal(field);   // 手機 A4 收起的章先展開
    if (field) { field.scrollIntoView({ block: "center", behavior: "smooth" }); field.focus({ preventScroll: true }); }
  }

  function render() {
    var fields = box.querySelectorAll("textarea.bio-para-textarea");
    var blanks = 0, groups = [];
    fields.forEach(function (ta) {
      blanks += (ta.value.match(blankRe) || []).length;
      var found = hits(ta.value);
      if (found.length) groups.push({ idx: ta.getAttribute("data-para-idx"), title: ta.getAttribute("aria-label") || "", found: found });
    });
    panel.textContent = "";
    if (!blanks && !groups.length) { panel.hidden = true; return; }
    if (blanks) {
      var b = document.createElement("p");
      b.className = "bio-check__blanks";
      b.innerHTML = "還有 <b>" + blanks + "</b> 處【請補】沒填：這些是只有你知道的細節（哪一次、幾個人、卡在哪），補上後自傳才會像你。";
      panel.appendChild(b);
    }
    if (groups.length) {
      var head = document.createElement("p");
      head.className = "bio-check__head";
      head.textContent = "這幾句像範本，試著換成你自己的說法：";
      panel.appendChild(head);
      var list = document.createElement("ul");
      list.className = "bio-cliche";
      groups.forEach(function (g) {
        g.found.forEach(function (hit) {
          var li = document.createElement("li");
          var go = document.createElement("button");
          go.type = "button"; go.className = "bio-cliche__go";
          go.textContent = "第 " + (Number(g.idx) + 1) + " 段";
          go.addEventListener("click", function () { jump(g.idx); });
          var mark = document.createElement("mark");
          mark.textContent = hit.sentence;
          var why = document.createElement("small");
          why.textContent = "「" + hit.phrase + "」";
          li.appendChild(go); li.appendChild(mark); li.appendChild(why);
          list.appendChild(li);
        });
      });
      panel.appendChild(list);
    }
    panel.hidden = false;
  }

  var timer = 0;
  box.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(render, 250); });
  render();
})();
