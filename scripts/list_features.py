"""列出系統全部功能（2026-12-01 使用者：先知道程式到底有多少功能，再在後端程式碼加功能編號）。

做法：從 Flask 的網址表讀出每一個網址，依網址開頭分成身分（學生、導師、科辦、管理員、共用），
「看得到的頁面」（GET）當一個功能，同一頁底下的送出動作（只收 POST 的網址）算進那個功能。
選單上的中文名稱從程式裡 `("名稱", url_for("端點"))` 的寫法抓；抓不到就用函式說明第一行。

用法（在專案根目錄）：
  .venv\\Scripts\\python.exe scripts\\list_features.py
輸出：docs/05_交接與專案管理/功能清單與編號_<今天>.md（只讀程式，不連資料庫、不改任何東西）
"""

import datetime
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from app import create_app  # noqa: E402
from app.services import feature_catalog  # noqa: E402


def main():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://"})
    catalog = feature_catalog.build(app)
    today = datetime.date.today().isoformat()
    lines = [f"# 系統功能清單與編號（{today}，由 `scripts/list_features.py` 從程式產生）", "",
             "- 怎麼算：一個「看得到的頁面」算一個功能；同一頁底下的儲存、送出、刪除等動作算進那個功能。",
             "- 編號：S 學生、T 導師、F 科辦、A 系統管理員、C 共用。前端、後端、資料庫共用同一個編號，用標籤分層（使用者 12-01 決定）："
             "畫面模板最上面 `{# 功能 S-06 匯入獎懲｜畫面 #}`、後端函式上方 `# 功能 S-06 匯入獎懲｜程式`、資料表定義上方 `# 功能 S-06、S-07｜資料表`。"
             "報告時在 Antigravity 按 Ctrl+Shift+F 搜尋「S-06」，三層一起列出。後端已寫註解的沿用註解編號，新增的接在後面，舊編號不會跑掉。",
             "- 名稱：有選單名稱的用選單名稱，沒有的用程式函式說明或頁面標題，再沒有的人工補。",
             f"- 總數：網址 {catalog['rules']} 個 = 頁面 {len(catalog['pages'])} 個 + 送出動作 {catalog['actions']} 個。",
             "- 類型：「功能」是使用者會操作的頁面；「附屬」是下載檔、Google 授權回來、進度查詢、看原檔這類跟著主功能走的網址。", "",
             "| 身分 | 功能 | 附屬 | 送出動作 |", "| --- | --- | --- | --- |"]
    total = [0, 0, 0]
    for prefix, name, items in catalog["groups"]:
        main_n = sum(1 for p in items if p["kind"] == "功能")
        acts = sum(len(p["actions"]) for p in items)
        total = [total[0] + main_n, total[1] + len(items) - main_n, total[2] + acts]
        lines.append(f"| {prefix} {name} | {main_n} | {len(items) - main_n} | {acts} |")
    lines.append(f"| 合計 | {total[0]} | {total[1]} | {total[2]} |")
    for prefix, name, items in catalog["groups"]:
        if not items:
            continue
        lines += ["", f"## {prefix} {name}（{len(items)} 個頁面）", "",
                  "| 編號 | 功能 | 類型 | 網址 | 後端程式（檔案:行） | 送出動作 |", "| --- | --- | --- | --- | --- | --- |"]
        for page in items:
            acts = "、".join(f"`{a.rsplit('/', 1)[-1]}`" for a in page["actions"])
            act_text = f"{len(page['actions'])}：{acts}" if page["actions"] else "0"
            lines.append(f"| {page['code']} | {page['title']} | {page['kind']} "
                         f"| `{page['rule']}` | `{page['src']}:{page['line']}` | {act_text} |")
    out = ROOT / "docs" / "05_交接與專案管理" / f"功能清單與編號_{today}.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(out.relative_to(ROOT).as_posix(), catalog["rules"], len(catalog["pages"]), catalog["actions"])


if __name__ == "__main__":
    main()
