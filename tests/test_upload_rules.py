"""上傳防呆規定（docs/05_交接與專案管理/上傳防呆規定_2026-12-01.md）的把關測試。

系統裡每一個收檔案的路由都登記在下面。新增上傳點時這個測試會失敗，
提醒你先照規定加上檢查（副檔名、空檔、內容相符、大小、文件判斷），再把它登記進來。
"""
import re
from pathlib import Path

ROUTES = Path(__file__).resolve().parents[1] / "app" / "routes"

# 檔名 → 這個檔裡收檔案的地方有幾處（2026-12-01 盤點）
REGISTERED = {
    "admin.py": 2,
    "admin_batch_ai.py": 1,
    "admin_schools.py": 1,
    "attendance.py": 1,
    "award.py": 1,
    "certificate.py": 1,
    "forms.py": 2,
    "main.py": 1,
    "student.py": 7,
}


def test_every_upload_point_is_registered():
    found = {}
    for path in sorted(ROUTES.glob("*.py")):
        count = len(re.findall(r"request\.files", path.read_text(encoding="utf-8")))
        if count:
            found[path.name] = count
    assert found == REGISTERED, (
        "收檔案的地方和登記的不一樣。新增或移除上傳點時，請先照《上傳防呆規定_2026-12-01.md》檢查，"
        "再更新 tests/test_upload_rules.py 的 REGISTERED 與規定文件裡的表格。"
    )
