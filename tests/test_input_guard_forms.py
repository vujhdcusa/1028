"""12-01 防呆測試：各表單的文字長度、數字範圍。（僅為測試資料）"""
from app.models import Portfolio
from tests.test_student_records import login, records_app


def test_portfolio_title_over_column_limit_is_rejected(tmp_path):
    """名稱欄資料表最多 150 字；以前後端沒擋，正式站 MySQL 會報錯當掉。"""
    app = records_app(tmp_path)
    client = app.test_client()
    login(client)
    response = client.post("/student/portfolio", data={"title": "長" * 151, "category": "activity"})
    assert response.status_code == 400 and "名稱最多 150 字" in response.get_data(as_text=True)
    ok = client.post("/student/portfolio", data={"title": "長" * 150, "category": "activity"})
    assert ok.status_code in (200, 302)
    with app.app_context():
        assert [len(p.title) for p in Portfolio.query.all()] == [150]


def test_huge_numbers_in_url_show_friendly_400_not_500():
    """12-01 防呆全站保險：網址或表單的數字超大（例如 ?uid=99999999999999999999），以前資料庫溢位變 500。"""
    from app import create_app
    from app.extensions import db
    from app.models import User
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        admin = User(username="guard-admin2", display_name="測試管理員", role="admin")
        admin.set_password("pw")
        db.session.add(admin)
        db.session.commit()
    client = app.test_client()
    client.post("/admin/login", data={"username": "guard-admin2", "password": "pw"})
    response = client.get("/admin/accounts?uid=99999999999999999999")
    assert response.status_code == 400
    assert "數字太大或文字太長" in response.get_data(as_text=True)
    assert client.get("/admin/accounts").status_code == 200  # 交易已復原，之後照常


def test_project_type_school_year_range():
    """12-01 防呆：專題類型的學年度以前負數、超大數字都收。"""
    from app import create_app
    from app.extensions import db
    from app.models import ProjectType, User
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        admin = User(username="guard-admin3", display_name="測試管理員", role="admin")
        admin.set_password("pw")
        db.session.add(admin)
        db.session.commit()
    client = app.test_client()
    client.post("/admin/login", data={"username": "guard-admin3", "password": "pw"})
    for year in ("-5", "0", "100000"):
        response = client.post("/admin/project-types", data={"code": "guard", "name": "防呆測試", "school_year": year})
        assert response.status_code == 400
    with app.app_context():
        assert ProjectType.query.filter_by(code="guard").count() == 0


def test_empty_evidence_file_is_rejected(tmp_path):
    """12-01 防呆：活動與經歷的佐證，0 位元組的空檔以前會被收下。"""
    import io
    from app.models import PortfolioEvidence
    app = records_app(tmp_path)
    client = app.test_client()
    login(client)
    response = client.post("/student/portfolio", content_type="multipart/form-data", data={
        "title": "防呆測試活動", "category": "activity", "evidence_file": (io.BytesIO(b""), "award.pdf")})
    assert response.status_code == 400 and "檔案是空的" in response.get_data(as_text=True)
    ok = client.post("/student/portfolio", data={"title": "防呆測試活動", "category": "activity"})
    assert ok.status_code == 302
    with app.app_context():
        portfolio_id = Portfolio.query.one().id
    empty = client.post(f"/student/portfolio/{portfolio_id}/evidence", content_type="multipart/form-data",
                        data={"file": (io.BytesIO(b""), "award.pdf")})
    # 12-02 走查第 24 項：佐證加不進去時回原頁說明（不再整頁錯誤頁）
    assert empty.status_code == 302 and "檔案是空的" in client.get(empty.location).get_data(as_text=True)
    with app.app_context():
        assert PortfolioEvidence.query.count() == 0
