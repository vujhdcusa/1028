from app.models import Portfolio
from app.services import package_exclusion


def test_project_category_is_recognized_without_keywords():
    record = Portfolio(title="學習系統", category="project", status="confirmed")
    assert "project" in package_exclusion.portfolio_keys(record)


def test_project_is_available_as_a_student_record_category():
    from app.services.journey_service import EXPERIENCE_CATEGORIES, CATEGORY_LABELS
    assert "project" in EXPERIENCE_CATEGORIES
    assert CATEGORY_LABELS["project"] == "專題與作品集"


def test_safe_reader_rejects_private_and_unsupported_hosts(monkeypatch):
    import socket
    import pytest
    from app.services.project_link_reader import fetch, ReadError
    with pytest.raises(ReadError):
        fetch("http://127.0.0.1/")
    with pytest.raises(ReadError):
        fetch("https://github.com@127.0.0.1/")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))])
    with pytest.raises(ReadError, match="非公開"):
        fetch("https://github.com/example/repo")


def test_create_project_add_links_and_require_reconfirmation(tmp_path):
    from tests.test_student_portfolio import portfolio_app, login
    from app.extensions import db
    from app.models import PortfolioEvidence
    app = portfolio_app(tmp_path)
    client = app.test_client()
    login(client)
    response = client.post("/student/portfolio", data={"category": "project", "title": "學習系統", "school_year": "3", "confirm": "1"})
    assert response.status_code == 302
    with app.app_context():
        record = Portfolio.query.filter_by(title="學習系統").one()
        record_id = record.id
        assert record.status == "confirmed"
    for url in ("https://github.com/example/example", "https://www.canva.com/design/example"):
        assert client.post(f"/student/portfolio/{record_id}/evidence", data={"external_url": url}).status_code == 302
    with app.app_context():
        assert db.session.get(Portfolio, record_id).status == "draft"
        assert PortfolioEvidence.query.filter_by(portfolio_id=record_id).count() == 2
    edit_page = client.get(f"/student/portfolio/{record_id}/edit").get_data(as_text=True)
    assert "https://github.com/example/example" in edit_page
    with app.app_context():
        link_ids = [item.id for item in PortfolioEvidence.query.filter_by(portfolio_id=record_id).order_by(PortfolioEvidence.id)]
    # 連結不放進檔案格子（沒有檢視、下載），只在作品連結區給「移除連結」
    for link_id in link_ids:
        assert f"/student/evidence/{link_id}/delete" in edit_page
        assert f"/student/evidence/{link_id}/view" not in edit_page
        assert f'/student/evidence/{link_id}"' not in edit_page  # 下載網址
    assert client.get(f"/student/portfolio/{record_id}/analyze").status_code == 200
    assert client.post(f"/student/portfolio/{record_id}/confirm").status_code == 302
    with app.app_context():
        assert db.session.get(Portfolio, record_id).status == "confirmed"


def test_student_can_remove_wrong_project_link(tmp_path):
    from tests.test_student_portfolio import portfolio_app, login
    from app.extensions import db
    from app.models import AuditLog, PortfolioEvidence
    app = portfolio_app(tmp_path)
    client = app.test_client()
    login(client)
    client.post("/student/portfolio", data={"category": "project", "title": "貼錯網址的作品", "school_year": "3", "confirm": "1"})
    with app.app_context():
        record_id = Portfolio.query.filter_by(title="貼錯網址的作品").one().id
    client.post(f"/student/portfolio/{record_id}/evidence", data={"external_url": "https://github.com/wrong/repo", "link_name": "貼錯的"})
    client.post(f"/student/portfolio/{record_id}/evidence", data={"external_url": "https://github.com/right/repo", "link_name": "正確的"})
    client.post(f"/student/portfolio/{record_id}/confirm")
    with app.app_context():
        wrong = PortfolioEvidence.query.filter_by(portfolio_id=record_id, external_url="https://github.com/wrong/repo").one()
        wrong_id = wrong.id
        assert db.session.get(Portfolio, record_id).status == "confirmed"

    response = client.post(f"/student/evidence/{wrong_id}/delete")
    assert response.status_code == 302
    assert "project-links-title" in response.headers["Location"]
    with app.app_context():
        assert db.session.get(PortfolioEvidence, wrong_id).deleted_at is not None  # 只標記，資料列保留
        assert db.session.get(Portfolio, record_id).status == "draft"
        assert AuditLog.query.filter_by(action="evidence.delete", target_id=wrong_id).count() == 1
    page = client.get(f"/student/portfolio/{record_id}/edit").get_data(as_text=True)
    assert "https://github.com/wrong/repo" not in page
    assert "https://github.com/right/repo" in page
    analyze = client.get(f"/student/portfolio/{record_id}/analyze").get_data(as_text=True)
    assert "https://github.com/wrong/repo" not in analyze


def test_project_analysis_requires_owner_and_redacts_before_ai(tmp_path, monkeypatch):
    from tests.test_student_portfolio import portfolio_app, login
    from app.extensions import db
    from app.models import User, PortfolioEvidence
    from app.services import ai_gateway, project_link_reader
    app = portfolio_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="student").one()
        p = Portfolio(student_id=student.id, title="學習系統", category="project", status="confirmed")
        db.session.add(p); db.session.flush()
        e = PortfolioEvidence(portfolio_id=p.id, evidence_type="link", display_name="說明", external_url="https://github.com/example/repo")
        db.session.add(e); db.session.commit(); pid, eid = p.id, e.id
    monkeypatch.setattr(project_link_reader, "fetch", lambda url: "學生 111534199 開發一個能整理學習資料的系統。")
    def fake_ai(prompt, schema, **kwargs):
        assert "111534199" not in prompt
        return {"evidence": "不存在的引文", "summary": "整理資料", "uncertain": "技術尚不清楚"}, "fake"
    monkeypatch.setattr(ai_gateway, "generate_json", fake_ai)
    client = app.test_client(); login(client)
    r = client.post(f"/student/portfolio/{pid}/analyze", data={"evidence_id": eid})
    assert r.status_code == 200
    assert "無法核對模型提供的原文" in r.get_data(as_text=True)
    client.post("/logout"); login(client, "other")
    assert client.get(f"/student/portfolio/{pid}/analyze").status_code == 404  # 12-28 大測試 S-14：別人的改回 404


def test_project_readiness_counts_only_confirmed(tmp_path):
    from tests.test_student_portfolio import portfolio_app
    from app.extensions import db
    from app.models import User
    from app.services.gap_service import student_evidence
    app = portfolio_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="student").one()
        item = Portfolio(student_id=student.id, title="學習系統", category="project", status="draft")
        db.session.add(item); db.session.commit()
        assert student_evidence(student)["project_count"] == 0
        item.status = "confirmed"; db.session.commit()
        evidence = student_evidence(student)
        assert evidence["project_count"] == 1
        assert evidence["totals"]["activity"] == 0


def test_one_confirmed_project_counts_as_complete(tmp_path):
    from tests.test_student_portfolio import portfolio_app
    from app.extensions import db
    from app.models import User
    from app.services.gap_service import _key_level, student_evidence
    app = portfolio_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="student").one()
        assert _key_level("project", "專題作品", student_evidence(student), student, None) == 0.0
        db.session.add(Portfolio(student_id=student.id, title="學習系統", category="project", status="confirmed"))
        db.session.commit()
        assert _key_level("project", "專題作品", student_evidence(student), student, None) == 1.0


def test_reader_refuses_redirects_and_oversized_pages(monkeypatch):
    import socket
    import pytest
    from app.services import project_link_reader as reader
    class FakeSocket:
        def sendall(self, value): pass
        def settimeout(self, value): pass
        def close(self): pass
    class Context:
        def wrap_socket(self, sock, server_hostname): return sock
    class Response:
        status = 302
        def __init__(self, sock): self.count = 0
        def begin(self): pass
        def getheader(self, name, default=""): return "text/html" if name == "Content-Type" else default
        def read1(self, size):
            self.count += 1
            return b"a" * size
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))])
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: FakeSocket())
    monkeypatch.setattr(reader.ssl, "create_default_context", lambda: Context())
    monkeypatch.setattr(reader.http.client, "HTTPResponse", Response)
    with pytest.raises(reader.ReadError, match="302"):
        reader.fetch("https://www.canva.com/design/example")
    Response.status = 200
    with pytest.raises(reader.ReadError, match="大小"):
        reader.fetch("https://www.canva.com/design/example")


def test_public_content_redacts_known_person_and_labeled_details():
    from app.services.project_link_reader import redact_public_text
    from app.services.deidentify import known_values
    text = "姓名：林小美\n聯絡人：王大明\n電話：0912345678\n學號：111534199\n地址：臺北市中正區和平路12號"
    result = redact_public_text(text, known_values(display_name="林小美", student_no="111534199"))
    for value in ("林小美", "王大明", "0912345678", "111534199", "臺北市中正區和平路12號"):
        assert value not in result


def test_teacher_sees_project_under_its_year():
    from tests.test_teacher_journey_map import teacher_journey_app
    from app.extensions import db
    app, student_id = teacher_journey_app()
    with app.app_context():
        db.session.add(Portfolio(student_id=student_id, title="學習系統", category="project", school_year=3,
                                 description="資料整理", status="confirmed"))
        db.session.commit()
    client = app.test_client()
    client.post("/login", data={"username": "journey-teacher", "password": "pw"})
    response = client.get(f"/teacher/students/{student_id}")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "學習系統" in html
    assert "專題與作品集" in html


def test_project_fit_includes_project_requirement(monkeypatch):
    from types import SimpleNamespace
    from app.services.activity_fit import _uses_by_category
    monkeypatch.setattr("app.services.activity_fit.channel_label", lambda program: "測試管道")
    program = SimpleNamespace(school_name="測試學校", department_name="資訊管理系", admission_category="二技")
    gap = {"items": [{"have": [], "missing": [], "documents": ["project"], "weight": 30, "name": "專業成果"}]}
    assert _uses_by_category([(program, gap)])["project"][0]["weight"] == 30


def test_teacher_sees_project_link_as_link_not_unpreviewable_file():
    from tests.test_teacher_journey_map import teacher_journey_app
    from app.extensions import db
    from app.models import PortfolioEvidence
    app, student_id = teacher_journey_app()
    with app.app_context():
        record = Portfolio(student_id=student_id, title="學習系統", category="project", school_year=3, status="confirmed")
        db.session.add(record); db.session.flush()
        db.session.add(PortfolioEvidence(portfolio_id=record.id, evidence_type="link", display_name="程式碼",
                                         external_url="https://github.com/example/learning"))
        db.session.commit()
    client = app.test_client()
    client.post("/login", data={"username": "journey-teacher", "password": "pw"})
    html = client.get(f"/teacher/students/{student_id}").get_data(as_text=True)
    evidence_part = html.split('id="teacher-evidence"', 1)[1].split("</section>", 1)[0]
    assert 'href="https://github.com/example/learning"' in evidence_part
    assert "無法預覽" not in evidence_part


def _analysis_setup(tmp_path, monkeypatch):
    from tests.test_student_portfolio import portfolio_app, login
    from app.extensions import db
    from app.models import User, PortfolioEvidence
    from app.services import project_link_reader
    app = portfolio_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="student").one()
        p = Portfolio(student_id=student.id, title="相同照片檢查", category="project", status="confirmed")
        db.session.add(p); db.session.flush()
        e = PortfolioEvidence(portfolio_id=p.id, evidence_type="link", display_name="說明", external_url="https://github.com/example/repo")
        db.session.add(e); db.session.commit(); pid, eid = p.id, e.id
    monkeypatch.setattr(project_link_reader, "fetch", lambda url: "這個系統會找出相同的照片。")
    client = app.test_client(); login(client)
    return app, client, pid, eid


def test_analysis_preselects_first_link(tmp_path, monkeypatch):
    """11-26：沒選網址時按鈕送不出去、畫面沒反應，所以預設選好第一個。"""
    app, client, pid, eid = _analysis_setup(tmp_path, monkeypatch)
    page = client.get(f"/student/portfolio/{pid}/analyze").get_data(as_text=True)
    assert f'value="{eid}" required checked' in page


def test_analysis_says_ai_is_not_enabled_instead_of_try_later(tmp_path, monkeypatch):
    """11-26：沒開 AI 時要說出真正原因，不是「請稍後再試」。"""
    app, client, pid, eid = _analysis_setup(tmp_path, monkeypatch)
    app.config.update(AI_ENABLED=False)
    text = client.post(f"/student/portfolio/{pid}/analyze", data={"evidence_id": eid}).get_data(as_text=True)
    assert "系統還沒有開啟 AI 小助手" in text and "請稍後再試" not in text


def test_analysis_shows_provider_reason_when_ai_fails(tmp_path, monkeypatch):
    from app.services import ai_gateway
    app, client, pid, eid = _analysis_setup(tmp_path, monkeypatch)
    app.config.update(AI_ENABLED=True, AI_PROVIDER="ollama")
    def down(text, schema):
        raise ai_gateway.AIUnavailable("連不上")
    monkeypatch.setitem(ai_gateway.CALLERS, "ollama", down)
    text = client.post(f"/student/portfolio/{pid}/analyze", data={"evidence_id": eid}).get_data(as_text=True)
    assert "本機 Ollama" in text and "連不上" in text


def test_env_can_turn_on_local_ollama_with_chosen_model(tmp_path, monkeypatch):
    """展示站每次重建資料庫，啟動檔用環境變數開本機 AI 與模型。"""
    from app.services import ai_gateway
    app, client, pid, eid = _analysis_setup(tmp_path, monkeypatch)
    app.config.update(AI_ENABLED=True, AI_PROVIDER="ollama", AI_OLLAMA_MODEL="qwen2.5-coder:7b")
    with app.app_context():
        assert ai_gateway.order() == ["ollama"]
        assert ai_gateway.model("ollama") == "qwen2.5-coder:7b"
        app.config.update(AI_OLLAMA_MODEL="")
        assert ai_gateway.model("ollama") == "qwen3.5:9b"


def test_github_reader_collects_description_language_files_and_extra_docs(monkeypatch):
    """11-26：原本只讀 README（CR3 只有 171 字）；改成一起讀簡介、語言、檔案清單與其他說明檔。僅為測試資料。"""
    import base64
    from app.services import project_link_reader as reader
    def b64(text):
        return {"content": base64.b64encode(text.encode("utf-8")).decode("ascii")}
    calls = []
    responses = {
        "/repos/demo/photo": {"description": "找出相同照片的小工具", "language": "Python"},
        "/repos/demo/photo/readme": {"path": "README.md", **b64("# 相同照片檢查\n簡短說明")},
        "/repos/demo/photo/git/trees/HEAD?recursive=1": {"tree": [
            {"type": "blob", "path": "README.md", "size": 20},
            {"type": "blob", "path": "README2.md", "size": 200},
            {"type": "blob", "path": "AGENTS.md", "size": 500},
            {"type": "blob", "path": "docs/空白.md", "size": 0},
            {"type": "blob", "path": ".idea/misc.xml", "size": 10},
            {"type": "blob", "path": "main.py", "size": 48}]},
        "/repos/demo/photo/contents/README2.md": b64("這是一個 Python 桌面應用程式，用 Pillow 比對照片內容。"),
    }
    def fake_api(path):
        calls.append(path)
        if path not in responses:
            raise reader.ReadError("網站回應 404")
        return responses[path]
    monkeypatch.setattr(reader, "_api", fake_api)
    text = reader.fetch("https://github.com/demo/photo.git")
    assert "簡介：找出相同照片的小工具" in text and "主要語言：Python" in text
    assert "main.py" in text and ".idea" not in text
    assert "【README2.md】" in text and "Pillow" in text
    assert not any("AGENTS.md" in c or "空白" in c for c in calls)  # 給 AI 工具的指示檔、空檔不讀


def test_github_reader_reports_private_or_missing_repo(monkeypatch):
    import pytest
    from app.services import project_link_reader as reader
    def missing(path):
        raise reader.ReadError("網站回應 404，可能需要登入、拒絕存取或要求轉址。")
    monkeypatch.setattr(reader, "_api", missing)
    with pytest.raises(reader.ReadError, match="404"):
        reader.fetch("https://github.com/demo/private")


def test_analysis_summary_is_split_into_lines(tmp_path, monkeypatch):
    """模型用「/」串成一行、還把 uncertain 混進摘要時，整理成四行。僅為測試資料。"""
    from app.services import ai_gateway
    app, client, pid, eid = _analysis_setup(tmp_path, monkeypatch)
    monkeypatch.setattr(ai_gateway, "generate_json", lambda *a, **k: ({
        "evidence": "這個系統會找出相同的照片。",
        "summary": "用途：找相同照片。/使用技術：Python/主要功能：分組顯示。/目前進度：主程式未完成。/uncertain：不確定速度。",
        "uncertain": "不確定速度。"}, "fake"))
    text = client.post(f"/student/portfolio/{pid}/analyze", data={"evidence_id": eid}).get_data(as_text=True)
    assert "用途：找相同照片。\n使用技術：Python\n主要功能：分組顯示。\n目前進度：主程式未完成。</p>" in text
    assert "無法確認的部分" not in text and "不確定速度" not in text  # 12-02 使用者：這一段不顯示


def test_analysis_fills_empty_fields_directly_but_keeps_student_text(tmp_path, monkeypatch):
    """12-02 使用者「直接貼連結，由 AI 填寫表格，不要讓人填寫」：讀完直接填空著的欄位，學生寫過的不蓋掉、「無法確認」不寫入。僅為測試資料。"""
    from app.extensions import db
    from app.services import ai_gateway
    app, client, pid, eid = _analysis_setup(tmp_path, monkeypatch)
    with app.app_context():
        record = db.session.get(Portfolio, pid); record.description = "我自己寫的簡介"; db.session.commit()
    monkeypatch.setattr(ai_gateway, "order", lambda: ["gemini"])
    monkeypatch.setattr(ai_gateway, "generate_json", lambda *a, **k: ({
        "evidence": "這個系統會找出相同的照片。", "summary": "用途：找相同照片。", "uncertain": "",
        "title": "相同照片整理工具", "description": "小助手的簡介", "role": "無法確認",
        "achievement": "看不出具體數字", "domain_tags": "影像處理、無法確認、Python", "learned": "AI 不該代寫"}, "fake"))
    page = client.post(f"/student/portfolio/{pid}/analyze", data={"evidence_id": eid}).get_data(as_text=True)
    assert "已幫你填進作品：相關領域" in page
    with app.app_context():
        record = db.session.get(Portfolio, pid)
        assert record.title == "相同照片檢查"  # 學生取的名稱不蓋掉
        assert record.description == "我自己寫的簡介"
        assert not record.role and not record.achievement and not record.learned
        assert record.domain_tags == "影像處理、Python" and record.status == "draft"


def test_project_link_is_read_and_filled_right_away(tmp_path, monkeypatch):
    """12-02：作品連結放在表單上面、不再問連結名稱；新增網址後小助手直接讀、把空欄位填好，回編輯頁。"""
    from tests.test_student_portfolio import portfolio_app, login
    from app.extensions import db
    from app.models import PortfolioEvidence
    from app.services import ai_gateway, project_link_reader
    monkeypatch.setattr(project_link_reader, "fetch", lambda url: "photo sorter")
    monkeypatch.setattr(ai_gateway, "order", lambda: ["gemini"])
    monkeypatch.setattr(ai_gateway, "generate_json", lambda *a, **k: ({
        "evidence": "photo sorter", "summary": "用途：整理照片", "uncertain": "",
        "title": "照片整理工具", "description": "把重複照片分組。"}, "fake"))
    app = portfolio_app(tmp_path)
    client = app.test_client(); login(client)
    # 新增頁只貼網址、名稱空著也能存，名稱先用網址推
    assert client.post("/student/portfolio", data={"category": "project", "title": "", "external_url": "https://github.com/example/photo-sorter"}).status_code == 302
    with app.app_context():
        pid = Portfolio.query.filter_by(title="photo-sorter").one().id
    page = client.get(f"/student/portfolio/{pid}/edit").get_data(as_text=True)
    assert 'name="link_name"' not in page
    assert page.index('id="project-links-title"') < page.index('id="record-form"')
    response = client.post(f"/student/portfolio/{pid}/evidence", data={"external_url": "https://www.canva.com/design/example"})
    assert response.headers["Location"].endswith(f"/student/portfolio/{pid}/edit")
    with app.app_context():
        link = PortfolioEvidence.query.filter_by(portfolio_id=pid, external_url="https://www.canva.com/design/example").one()
        assert link.display_name == "https://www.canva.com/design/example"
        record = db.session.get(Portfolio, pid)
        assert record.title == "照片整理工具"  # 網址推出來的暫時名稱換成小助手讀到的
        assert record.description == "把重複照片分組。" and record.status == "draft"


def test_uploaded_transcript_name_opens_original_file(tmp_path):
    """12-02 使用者「為甚麼沒辦法預覽內容」：成績單頁「我上傳的文件」的檔名要能點開原檔。僅為測試資料。"""
    from tests.test_student_portfolio import portfolio_app, login
    from app.extensions import db
    from app.models import SourceDocument, User
    app = portfolio_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="student").one()
        doc = SourceDocument(owner_id=student.id, document_type="transcript", display_name="測試成績單.pdf",
                             file_path="x", sha256="a" * 64, status="extracted")
        db.session.add(doc); db.session.commit(); doc_id = doc.id
    client = app.test_client(); login(client)
    page = client.get("/student/learning-profile").get_data(as_text=True)
    assert f'href="/student/learning-profile/documents/{doc_id}/view" target="_blank" rel="noopener" title="在新分頁看上傳的原檔">測試成績單.pdf</a>' in page
