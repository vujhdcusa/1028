"""產生「頁面與程式檔對照表」（docs/05_交接與專案管理/頁面與程式檔對照表.md）。

用法：python scripts/build_page_map.py
只讀程式碼，不碰任何資料庫；用記憶體資料庫建立網站物件，取得網址表。
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402
from app.services import code_map  # noqa: E402


def main():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    out = ROOT / "docs" / "05_交接與專案管理" / "頁面與程式檔對照表.md"
    out.write_text(code_map.to_markdown(app), encoding="utf-8")
    print(f"已寫入 {out.relative_to(ROOT)}，共 {len(code_map.pages(app))} 個頁面")


if __name__ == "__main__":
    main()
