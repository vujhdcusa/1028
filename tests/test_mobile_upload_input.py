"""手機上傳框：透明的檔案欄位要蓋滿整個框，點框才會跳出選檔（2026-11-25 使用者實測成績單選不了檔）。
另外確認插大學校都在學校目錄裡（地圖要有座標才畫得出點）。僅為測試資料。"""
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_student_v2_hide_rule_skips_dropzone_input():
    css = (ROOT / "app/static/css/student-v2/shell.css").read_text(encoding="utf-8")
    assert 'html[data-ui="student-v2"]:not([data-staff-ui]) input[type="file"]:not([class*="rz-visually-hidden"]):not(.dropzone__input)' in css
    # 設計評審 X4：教職員頁（有 data-staff-ui）不縮檔案欄位
    assert '[data-ui="student-v2"] input[type="file"]:not([class*="rz-visually-hidden"]) {' not in css


def test_every_transfer_school_has_coordinates():
    with open(ROOT / "app/content/schools.csv", encoding="utf-8-sig") as f:
        directory = {row["學校"].strip(): row for row in csv.DictReader(f)}
    with open(ROOT / "app/content/admission_transfer_demo.csv", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    school_key = next(k for k in rows[0] if "學校" in k)
    missing = sorted({r[school_key].strip() for r in rows if r[school_key].strip() not in directory})
    assert not missing, f"學校目錄缺這些插大學校：{missing}"


def test_upload_compression_script_is_loaded_and_shared_with_drop_upload():
    """11-27 使用者：公開站上傳圖片、證照卡頓。共用程式在每頁載入，學生上傳頁的進度條送出前也會先壓縮。（僅為測試資料）"""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    assert "js/upload-progress.js" in (root / "app/templates/base.html").read_text(encoding="utf-8")
    shared = (root / "app/static/js/upload-progress.js").read_text(encoding="utf-8")
    assert "window.uploadShrink = shrink" in shared and "MAX_SIDE = 2400" in shared
    assert "var COMPRESS = false;" in shared  # 11-27 使用者決定保留原檔，預設不壓縮
    assert "window.uploadShrink" in (root / "app/static/js/student-v2-drop.js").read_text(encoding="utf-8")
