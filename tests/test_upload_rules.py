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
    "pdf_edit.py": 1,  # 12-02 上傳前調整 PDF（只在記憶體處理、不存檔）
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


def test_image_with_another_image_extension_is_accepted():
    """12-01 實測：WebP 內容、副檔名 .png 的圖（手機另存常見）要能上傳；不是圖片的內容照樣擋。"""
    import pytest
    from app.services import input_guard
    webp = b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"0" * 16
    jpeg = b"\xff\xd8\xff\xe0" + b"0" * 16
    input_guard.check_file_content("scan.png", webp)
    input_guard.check_file_content("scan.png", jpeg)
    input_guard.check_file_content("scan.jpg", b"\x89PNG\r\n\x1a\n" + b"0" * 16)
    with pytest.raises(ValueError):
        input_guard.check_file_content("scan.png", b"MZ\x90\x00" + b"0" * 16)
    with pytest.raises(ValueError):
        input_guard.check_file_content("scan.pdf", webp)
    with pytest.raises(ValueError):
        input_guard.check_file_content("scan.png", b"RIFF\x10\x00\x00\x00WAVEfmt " + b"0" * 16)
