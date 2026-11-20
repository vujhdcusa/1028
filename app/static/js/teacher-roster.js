/**
 * 導師班級總覽表：純前端排序與即時篩選。
 * - 依欄位排序（點表頭切換升冪／降冪）
 * - 即時篩選（搜尋學號／姓名、「只看有待確認」勾選）
 */
(function () {
  function initTeacherRoster() {
    var table = document.getElementById("teacher-roster-table");
    if (!table) return;

    var tbody = table.querySelector("tbody");
    if (!tbody) return;

    var searchInput = document.getElementById("roster-search");
    var pendingFilter = document.getElementById("roster-filter-pending");
    var headers = table.querySelectorAll("th.sortable");

    var currentSortKey = null;
    var currentSortDir = "asc";

    function getRows() {
      return Array.prototype.slice.call(tbody.querySelectorAll("tr:not(#roster-empty-row)"));
    }

    // 篩選功能：同時考量文字搜尋與「只看有待確認」
    function applyFilter() {
      var query = searchInput ? searchInput.value.trim().toLowerCase() : "";
      var onlyPending = pendingFilter ? pendingFilter.checked : false;
      var rows = getRows();
      var visibleCount = 0;

      rows.forEach(function (row) {
        var studentNoCell = row.querySelector(".cell-student-no");
        var studentNameCell = row.querySelector(".cell-student-name");
        var pendingCell = row.querySelector(".cell-pending");

        var studentNo = studentNoCell ? studentNoCell.textContent.trim().toLowerCase() : "";
        var studentName = studentNameCell ? studentNameCell.textContent.trim().toLowerCase() : "";
        var pendingVal = pendingCell ? parseFloat(pendingCell.getAttribute("data-num") || "0") : 0;

        var textMatch = !query || studentNo.indexOf(query) !== -1 || studentName.indexOf(query) !== -1;
        var pendingMatch = !onlyPending || pendingVal > 0;

        if (textMatch && pendingMatch) {
          row.style.display = "";
          visibleCount++;
        } else {
          row.style.display = "none";
        }
      });

      var emptyRow = document.getElementById("roster-empty-row");
      if (visibleCount === 0) {
        if (!emptyRow) {
          emptyRow = document.createElement("tr");
          emptyRow.id = "roster-empty-row";
          var td = document.createElement("td");
          td.colSpan = 10;
          td.className = "muted text-center py-3";
          td.style.textAlign = "center";
          td.style.padding = "1.5rem";
          td.textContent = "沒有符合篩選條件的學生。";
          emptyRow.appendChild(td);
          tbody.appendChild(emptyRow);
        }
        emptyRow.style.display = "";
      } else if (emptyRow) {
        emptyRow.style.display = "none";
      }
    }

    if (searchInput) {
      searchInput.addEventListener("input", applyFilter);
    }
    if (pendingFilter) {
      pendingFilter.addEventListener("change", applyFilter);
    }

    // 取得儲存格用以排序的數值或文字
    function getCellValue(row, sortKey, sortType) {
      var cellClass = "cell-" + sortKey.replace(/([A-Z])/g, "-$1").toLowerCase();
      var cell = row.querySelector("." + cellClass);
      if (!cell) return sortType === "number" ? 0 : "";

      if (sortType === "number") {
        var numAttr = cell.getAttribute("data-num");
        if (numAttr !== null && numAttr !== "") {
          return parseFloat(numAttr) || 0;
        }
        var clean = cell.textContent.replace(/[^\d.-]/g, "");
        return parseFloat(clean) || 0;
      }
      return cell.textContent.trim();
    }

    // 點擊表頭排序
    headers.forEach(function (th) {
      var btn = th.querySelector(".table-sort-btn") || th;
      btn.addEventListener("click", function () {
        var sortKey = th.getAttribute("data-sort-key");
        var sortType = th.getAttribute("data-sort-type") || "string";

        if (currentSortKey === sortKey) {
          currentSortDir = currentSortDir === "asc" ? "desc" : "asc";
        } else {
          currentSortKey = sortKey;
          currentSortDir = "asc";
        }

        // 更新表頭指標
        headers.forEach(function (h) {
          var ind = h.querySelector(".sort-indicator");
          if (h === th) {
            h.setAttribute("aria-sort", currentSortDir === "asc" ? "ascending" : "descending");
            if (ind) ind.textContent = currentSortDir === "asc" ? "▲" : "▼";
          } else {
            h.setAttribute("aria-sort", "none");
            if (ind) ind.textContent = "↕";
          }
        });

        var rows = getRows();
        rows.sort(function (a, b) {
          var valA = getCellValue(a, sortKey, sortType);
          var valB = getCellValue(b, sortKey, sortType);

          var cmp = 0;
          if (sortType === "number") {
            cmp = valA - valB;
          } else {
            cmp = String(valA).localeCompare(String(valB), "zh-Hant");
          }
          return currentSortDir === "asc" ? cmp : -cmp;
        });

        // 重新依排序順序掛載列
        rows.forEach(function (row) {
          tbody.appendChild(row);
        });

        var emptyRow = document.getElementById("roster-empty-row");
        if (emptyRow) {
          tbody.appendChild(emptyRow);
        }
      });
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initTeacherRoster);
  } else {
    initTeacherRoster();
  }
})();
