"""以獨立假資料錄製操作示範；只使用 127.0.0.1:5195。"""
import io
import os
import sys
import threading
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
for key in ("AI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY", "GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET"):
    os.environ[key] = ""

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
from app import create_app
from app.extensions import db
from app.models import AuditLog, StudentProfile, User


def main():
    run_dir = ROOT / "logs" / "howto-recordings" / uuid.uuid4().hex
    run_dir.mkdir(parents=True)
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(run_dir / 'demo.sqlite').as_posix()}",
                      "UPLOAD_FOLDER": str(run_dir / "uploads"), "DOCUMENT_ANALYSIS_PROVIDER": "demo",
                      "TWO_FACTOR_REQUIRED": False, "ADMIN_TWO_FACTOR_REQUIRED": False,
                      "SESSION_COOKIE_NAME": "howto_session_5195"})
    with app.app_context():
        db.create_all()
        user = User(username="demo-student", display_name="測試學生", role="student")
        user.set_password("demo1234")
        db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=user.id, student_no="test-student", admission_year=113))
        db.session.add(AuditLog(user_id=user.id, action="student.welcome_done"))
        db.session.commit()
    server = make_server("127.0.0.1", 5195, app)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    frames = []
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="msedge", headless=True)
            page = browser.new_page(viewport={"width": 720, "height": 600}, device_scale_factor=1)
            page.add_init_script("""document.addEventListener('DOMContentLoaded', () => {
              const label = document.createElement('div');
              label.textContent = '僅為測試資料';
              label.style.cssText = 'position:fixed;bottom:0;left:0;z-index:99999;background:#fff;color:#111;padding:3px 8px;font-size:14px';
              document.body.appendChild(label);
            });""")
            def capture():
                page.wait_for_timeout(400)
                frames.append(Image.open(io.BytesIO(page.screenshot())).convert("RGB"))
            page.goto("http://127.0.0.1:5195/login")
            page.locator("details.auth__fallback summary").click()
            page.locator('input[name="username"]').fill("demo-student")
            page.locator('input[name="password"]').fill("demo1234")
            page.locator('input[name="password"]').press("Enter")
            page.goto("http://127.0.0.1:5195/student/learning-profile/upload")
            capture()
            sample = Image.new("RGB", (2500, 3500), "white")
            draw = ImageDraw.Draw(sample)
            draw.text((50, 60), "SAMPLE TRANSCRIPT - TEST DATA ONLY", fill="black")
            content = io.BytesIO()
            sample.save(content, format="PNG")
            page.locator('input[type="file"]').set_input_files({"name": "test-transcript.png", "mimeType": "image/png", "buffer": content.getvalue()})
            capture()
            page.get_by_role("button", name="上傳", exact=True).click()
            page.wait_for_url("**/review*", timeout=30000)
            capture()
            page.get_by_role("button", name="確認並儲存").last.scroll_into_view_if_needed()
            capture()
            page.get_by_role("button", name="確認並儲存").last.click()
            page.wait_for_load_state("networkidle")
            capture()
            browser.close()
        target = ROOT / "app" / "static" / "img" / "howto" / "student-upload-transcript-labelled.gif"
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            target = run_dir / target.name  # 重跑保留先前成品，不覆寫既有檔案。
        frames[0].save(target, save_all=True, append_images=frames[1:], duration=1500, loop=0, optimize=True)
        print(f"已錄製 {target}，{target.stat().st_size} 位元組")
    finally:
        server.shutdown()
        thread.join()


if __name__ == "__main__":
    main()



