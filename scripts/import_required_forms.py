"""把「簡章指定表件」從 CSV 匯入資料表 admission_required_forms（2026-12-12）。

CSV 欄位（第一列是標題，順序不限）：
    學校｜系所｜志願代碼｜學年度｜表件名稱｜附錄編號｜簡章頁碼｜由誰填寫｜必繳或選繳｜官方下載網址｜備註
範例檔：docs/05_交接與專案管理/簡章指定表件_匯入範例.csv

- 志願代碼＋學年度要和系統裡的志願一致（北商資管是 208003、116）；找不到的列會略過並列出原因。
- 同一個志願重新匯入會整批換掉舊資料，可以重複執行。
- 只寫這一張表，不動其他資料。

用法（在專案根目錄）：
    python scripts/import_required_forms.py 檔案.csv
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 1
    from app import create_app
    from app.services.admission_required_forms import import_forms_csv

    app = create_app()
    with app.app_context():
        result = import_forms_csv(argv[1])
    print(f"匯入 {result['imported']} 份表件，共 {result['programs']} 個志願。")
    for reason in result["skipped"]:
        print("略過 " + reason)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
