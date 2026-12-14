import re
from tests.test_award_certificates import cert_app, client_for
from app.services.upload_quality import resolution_check
from PIL import Image
import io


def test_staff_instructions_name_the_actual_approver(tmp_path):
    app = cert_app(tmp_path, awards_enabled=True)
    client = client_for(app, "assistant")
    for path in ("/staff/dashboard", "/staff/certificates"):
        response = client.get(path)
        assert response.status_code == 200
        instructions = re.findall(r"<p>(.*?)</p>", response.get_data(as_text=True), re.S)
        assert any(re.search(r"主任或副主任.*核准|核准.*由主任或副主任", message) for message in instructions)


def test_welcome_choices_have_explicit_accessible_names(tmp_path):
    app = cert_app(tmp_path)
    client = client_for(app, "stu")
    page = client.get("/student/welcome").get_data(as_text=True)
    # 11-30 cd346f15：拿掉和畫面文字不一致的 aria-label，改用按鈕上看得到的粗體字當名稱（讀屏念的和看到的一樣）
    choices = re.findall(r'<button[^>]*class="choice[^>]*>(.*?)</button>', page, re.S)
    assert len(choices) == 4
    assert all(re.search(r"<b>[^<]+</b>", inner) for inner in choices)
    assert not re.search(r'<button[^>]*class="choice[^>]*aria-label=', page)


def test_readable_image_warning_explains_action_without_pixel_jargon():
    image = io.BytesIO()
    Image.new("RGB", (2400, 1800)).save(image, format="PNG")
    result = resolution_check("transcript", image.getvalue(), "test.png")
    assert result["level"] == "low" and result["long_side"] == 2400
    assert "像素" not in result["message"]
    assert "對照原圖" in result["message"]


def test_preflight_uses_the_mail_settings_read_by_the_app():
    from scripts.preflight_check import RECOMMENDED
    assert {"MAIL_SMTP_HOST", "MAIL_SMTP_PORT", "MAIL_SMTP_USER", "MAIL_SMTP_PASSWORD", "MAIL_SENDER"} <= set(RECOMMENDED)


def test_preflight_storage_hint_names_the_value_the_app_reads():
    # 12-14：說明原本寫 google，程式（storage_service）認的是 google_drive，照說明填會一直存本機
    from scripts.preflight_check import RECOMMENDED
    assert "google_drive" in RECOMMENDED["STORAGE_BACKEND"] and "google_drive" in RECOMMENDED["GOOGLE_STORAGE_REDIRECT_URI"]
    assert '== "google_drive"' in open("app/services/storage_service.py", encoding="utf-8").read()
