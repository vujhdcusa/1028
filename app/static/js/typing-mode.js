/* 處理輸入時的版面模式切換。 */
(function () {
  "use strict";

  var MOBILE_QUERY = "(max-width: 899px)";
  var mobile = window.matchMedia(MOBILE_QUERY);
  var blurTimer = null;
  var activeTyping = false;

  function isTextControl(element) {
    if (!element) return false;
    if (element.isContentEditable) return true;
    if (element.matches && element.matches("textarea")) return true;
    if (!element.matches || !element.matches("input")) return false;
    var type = (element.getAttribute("type") || "text").toLowerCase();
    return !["checkbox", "radio", "button", "submit", "reset", "file", "image", "hidden"].includes(type);
  }

  function setTyping(value) {
    activeTyping = Boolean(value);
    document.body.classList.toggle("is-typing", activeTyping);
  }

  function keyboardLikelyOpen() {
    if (!mobile.matches || !window.visualViewport) return false;
    return window.innerHeight - window.visualViewport.height > 120;
  }

  function updateTyping() {
    if (keyboardLikelyOpen()) setTyping(true);
  }

  function markBottomBars() {
    if (!mobile.matches) {
      document.querySelectorAll("[data-typing-bottom]").forEach(function (element) {
        element.removeAttribute("data-typing-bottom");
      });
      return;
    }
    Array.from(document.querySelectorAll("body *")).forEach(function (element) {
      // 手機側欄抽屜是整條高的固定元件，會被誤判成底部列；在裡面打字（例如改選單名稱）時整個側欄被藏掉（11-29）
      if (element.matches(".sv2-tabbar, .assistant__toggle, .tour-invite, .sidebar, .sidebar-scrim")) return;
      // 12-01 使用者「手機端不能用編輯」：實習履歷放大編輯是整個畫面的固定層（.rz-layout），被當成底部列，
      // 一點輸入框整份履歷就被藏起來、焦點馬上掉。全螢幕層與比半個畫面還高的固定元件都不是底部列。
      if (element.matches(".rz-layout, .rz-zoom-bar, dialog")) return;
      var style = window.getComputedStyle(element);
      if (style.position !== "fixed" && style.position !== "sticky") return;
      // 黏在上方的工具列（例如自傳 A4 工具列）剛好排在第一屏底部時，不能當成底部功能列藏起來（2026-11-25 測試報告 T01）
      if (style.position === "sticky" && style.bottom === "auto") return;
      var rect = element.getBoundingClientRect();
      var viewportHeight = window.visualViewport ? window.visualViewport.height : window.innerHeight;
      var horizontal = rect.width >= window.innerWidth * 0.45;
      var atBottom = rect.bottom >= viewportHeight - 16 && rect.top >= 0;
      var short = rect.height <= viewportHeight * 0.5;
      if (horizontal && atBottom && short) element.setAttribute("data-typing-bottom", "");
    });
  }

  document.addEventListener("focusin", function (event) {
    if (!mobile.matches || !isTextControl(event.target)) return;
    if (blurTimer) window.clearTimeout(blurTimer);
    setTyping(true);
    var target = event.target;
    window.setTimeout(function () {
      if (mobile.matches && target) {
        var page = document.body.getAttribute("data-page") || "";
        if (page === "student-internship-resume") {
          var rect = target.getBoundingClientRect();
          var absTop = window.scrollY + rect.top;
          window.scrollTo({ top: Math.max(0, absTop - 90), behavior: "instant" });
        } else {
          target.scrollIntoView({ block: "center", behavior: "auto" });
        }
      }
    }, 100);
  });

  document.addEventListener("focusout", function () {
    if (!mobile.matches) return;
    if (blurTimer) window.clearTimeout(blurTimer);
    blurTimer = window.setTimeout(function () {
      var active = document.activeElement;
      if (!isTextControl(active) && !keyboardLikelyOpen()) setTyping(false);
    }, 250);
  });

  if (window.visualViewport) {
    window.visualViewport.addEventListener("resize", function () {
      updateTyping();
      markBottomBars();
      if (!keyboardLikelyOpen()) {
        window.setTimeout(function () {
          if (!isTextControl(document.activeElement) && !keyboardLikelyOpen()) setTyping(false);
        }, 250);
      }
    });
  }
  window.addEventListener("resize", markBottomBars);

  var readingPages = ["student-autobiography", "student-internship-resume"];
  var bodyPage = document.body.getAttribute("data-page") || "";
  var lastScrollY = window.scrollY;

  function updateReadingMode() {
    if (!readingPages.includes(bodyPage)) return;
    var scrollY = window.scrollY;
    var maxScroll = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
    var atTop = scrollY <= 80;
    var atBottom = maxScroll - scrollY <= 80;
    var upwardDistance = lastScrollY - scrollY;

    // 效能（2026-11-25）：classList.add／remove 即使狀態沒變也會寫入 class 屬性並讓整個 body 重算樣式，
    // 捲動時每個事件都會觸發；先比對再寫入。（原本「上捲超過 40」與其他情況做的事相同，合併為同一條）
    var reading = !(atTop || atBottom);
    if (reading !== document.body.classList.contains("is-reading")) {
      document.body.classList.toggle("is-reading", reading);
    }
    lastScrollY = scrollY;
  }

  window.addEventListener("scroll", function () {
    updateReadingMode();
  }, { passive: true });

  document.addEventListener("DOMContentLoaded", function () {
    markBottomBars();
    updateReadingMode();
  });

  markBottomBars();
  updateReadingMode();
  updateTyping();
})();
