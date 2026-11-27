/* #23 減少動態效果：CSS 的設定管不到程式指定的 behavior:"smooth"，這裡統一改成直接跳。
   全站多處呼叫平滑捲動，集中在這裡處理，新寫的程式也自動適用。要在其他程式之前載入。 */
(function () {
  "use strict";
  if (!window.matchMedia) { return; }
  var query = window.matchMedia("(prefers-reduced-motion: reduce)");
  function calm(options) {
    if (query.matches && options && typeof options === "object" && options.behavior === "smooth") {
      return Object.assign({}, options, { behavior: "instant" });
    }
    return options;
  }
  [[Element.prototype, ["scrollIntoView", "scroll", "scrollTo", "scrollBy"]], [window, ["scroll", "scrollTo", "scrollBy"]]]
    .forEach(function (pair) {
      pair[1].forEach(function (name) {
        var original = pair[0][name];
        if (typeof original !== "function") { return; }
        pair[0][name] = function () {
          var args = Array.prototype.slice.call(arguments);
          if (args.length === 1) { args[0] = calm(args[0]); }
          return original.apply(this, args);
        };
      });
    });
})();
