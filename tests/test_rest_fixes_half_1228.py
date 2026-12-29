"""12-28 大測試「上一輪只修一半」的三條（T-05、F-14、E-24）與順手修的三件的測試。以下帳號、校系、文字皆僅為測試資料。"""
import errno
import os
import re
import threading
from pathlib import Path

from app import create_app
from app.extensions import db
from app.models import (AdmissionProgram, AutobiographyComment, ClassAdvisor, LearningProfileOutput, Notification,
                        StudentProfile, User)
from app.services import autobiography_service, internship_uploads

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "app" / "static" / "css"
TEMPLATES = ROOT / "app" / "templates"


# ---- T-05：同一則段落註解同一瞬間送 4 次，只能多 1 則

def test_t05_four_simultaneous_identical_comments_store_one(tmp_path):
    # 用檔案型 SQLite：每條執行緒各有自己的連線，才測得到「先查再寫」中間被插隊
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///" + (tmp_path / "half.db").as_posix(),
                      "TESTING": True, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        stu = User(username="half-stu", display_name="測試學生甲", role="student")
        tea = User(username="half-tea", display_name="測試導師", role="teacher")
        for user in (stu, tea):
            user.set_password("pw")
        db.session.add_all([stu, tea])
        db.session.flush()
        db.session.add_all([
            StudentProfile(user_id=stu.id, student_no="DEMO-HALF", class_name="測試甲班", admission_year=110),
            ClassAdvisor(teacher_id=tea.id, class_name="測試甲班", school_year=115),
        ])
        program = AdmissionProgram(program_code="HALF", admission_year=115, school_name="測試科技大學",
                                   department_name="資訊管理系", status="published")
        db.session.add(program)
        db.session.flush()
        output = LearningProfileOutput(student_id=stu.id, output_type=autobiography_service.OUTPUT_TYPE, content_json={
            "program_id": program.id, "version": 1, "editor_role": "ai", "provider": "demo", "facts": [], "answers": {},
            "paragraphs": [{"title": "學習動機", "text": "我想讀資管（僅為測試資料）。", "sources": []},
                           {"title": "未來規劃", "text": "我想做系統分析（僅為測試資料）。", "sources": []}],
        }, source_snapshot_json={})
        db.session.add(output)
        db.session.commit()
        url = f"/teacher/students/{stu.id}/autobiography/{output.id}/comments"
        db.session.remove()

    clients = []
    for _ in range(4):
        client = app.test_client()
        assert client.post("/login", data={"username": "half-tea", "password": "pw"}).status_code in (302, 303)
        clients.append(client)
    gate, codes = threading.Barrier(4), []

    def send(client):
        gate.wait(timeout=10)
        codes.append(client.post(url, data={"paragraph": 1, "text": "這裡請補例子（僅為測試資料）"}).status_code)

    threads = [threading.Thread(target=send, args=(client,)) for client in clients]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert codes == [302, 302, 302, 302]
    with app.app_context():
        assert AutobiographyComment.query.count() == 1
        assert Notification.query.count() == 1
        db.session.remove()
        db.engine.dispose()


# ---- F-14：組數多時色塊表縮一級，字不小於 12px

def test_f14_dense_heat_table_rule_keeps_text_at_least_12px():
    css = (CSS / "staff-meeting.css").read_text(encoding="utf-8")
    block = css.split("@media (min-width: 641px) {\n  .mchart table.mchart__heat--dense".replace("\n", "\r\n" if "\r\n" in css else "\n"), 1)
    assert len(block) == 2, "找不到 .mchart__heat--dense 的規則"
    dense = block[1].split("@media (max-width: 640px)", 1)[0]
    sizes = [float(value) * 16 for value in re.findall(r"font-size:\s*([.\d]+)rem", dense)]
    assert sizes and min(sizes) >= 12
    partial = (TEMPLATES / "partials" / "meeting_charts.html").read_text(encoding="utf-8")
    assert '{% if rows|length > 8 %} mchart__heat--dense{% endif %}' in partial


# ---- E-24：管理員首頁折線圖座標字，手機 375 寬時至少 12px

def test_e24_admin_chart_axis_text_is_at_least_12px_on_phone():
    css = (CSS / "admin-chart.css").read_text(encoding="utf-8")
    size = float(re.search(r"\.achart__axis \{ font-size: ([.\d]+)px", css).group(1))
    # 圖的 viewBox 是 300 寬；手機 375 寬時圖實際約 342px 寬（上一輪實量 10px 變 11.4px，即放大 1.14 倍）
    assert size * 1.14 >= 12


# ---- (a) Word 轉 PDF：暫存資料夾和存檔位置不同磁碟時也要搬得過去

def test_convert_to_pdf_moves_result_across_drives(tmp_path, monkeypatch):
    source, target = tmp_path / "a.docx", tmp_path / "out" / "a.preview.pdf"
    source.write_bytes(b"docx")
    target.parent.mkdir()
    monkeypatch.setattr(internship_uploads, "_soffice", lambda: "soffice")

    def fake_run(args, **_):
        out_dir = args[args.index("--outdir") + 1]
        (Path(out_dir) / "a.pdf").write_bytes(b"%PDF-1.4 half")

    def other_drive(*_args, **_kwargs):      # 模擬跨磁碟：改名一律失敗（Windows 是 WinError 17）
        raise OSError(errno.EXDEV, "不能跨磁碟改名（僅為測試）")

    import subprocess
    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(os, "rename", other_drive)
    monkeypatch.setattr(Path, "replace", other_drive)
    assert internship_uploads.convert_to_pdf(source, target) is True
    assert target.read_bytes() == b"%PDF-1.4 half"


# ---- (b) 管理員校系頁展開區不留英文 Agent

def test_admin_programs_template_has_no_agent_wording_on_screen():
    page = (TEMPLATES / "admin_programs.html").read_text(encoding="utf-8")
    shown = re.sub(r"\{#.*?#\}|<!--.*?-->|\{%.*?%\}|\{\{.*?\}\}", "", page, flags=re.S)   # 只看畫面上的字
    shown = re.sub(r"<[^>]+>", "", shown)
    assert "Agent" not in shown
    assert "待核准（程式抓回來）" in page and "程式從簡章整理的重點" in page


# ---- (c) A-02：只看候選時核准，那一筆不在轉回的清單裡，網址不帶錨點

def _programs_app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        db.create_all()
        admin = User(username="half-admin", display_name="測試管理員", role="admin")
        admin.set_password("pw")
        db.session.add(admin)
        row = AdmissionProgram(program_code="999101", admission_year=115, school_name="測試科技大學",
                               department_name="候選系（僅為測試資料）", admission_category="管理類四", status="candidate")
        db.session.add(row)
        db.session.commit()
        pid = row.id
    client = app.test_client()
    client.post("/login", data={"username": "half-admin", "password": "pw"})
    return client, pid


def test_approve_under_candidate_filter_has_no_anchor_and_card_is_gone():
    client, pid = _programs_app()
    where = client.post(f"/admin/programs/{pid}/toggle-status", data={"year": "115", "status": "candidate"}).headers["Location"]
    assert "#" not in where and "status=candidate" in where
    page = client.get(where).get_data(as_text=True)
    assert "已核准 測試科技大學 候選系" in page and f'id="program-{pid}"' not in page


def test_approve_without_filter_keeps_anchor_to_existing_card():
    client, pid = _programs_app()
    where = client.post(f"/admin/programs/{pid}/toggle-status", data={"year": "115"}).headers["Location"]
    assert where.endswith(f"#program-{pid}")
    assert f'id="program-{pid}"' in client.get(where.split("#")[0]).get_data(as_text=True)
    # 改回候選（沒篩選）那一筆也還在清單裡，照舊帶錨點
    back = client.post(f"/admin/programs/{pid}/toggle-status", data={"year": "115", "status": "candidate"}).headers["Location"]
    assert back.endswith(f"#program-{pid}")


def test_channel_links_are_all_real_urls():
    """招生連結檔裡有一列寫的是「首頁打不開」，不可以變成點了 404 的連結。"""
    from app.services import admission_links
    admission_links._channel_pages.cache_clear()
    pages = admission_links._channel_pages()
    assert pages and all(page["url"].startswith("http") for rows in pages.values() for page in rows)
    assert not admission_links.channel_pages("中華科技大學", ("二技",))
