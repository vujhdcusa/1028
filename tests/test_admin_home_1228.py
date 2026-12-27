"""12-28 定案的管理員首頁：最上面一行字、三個問句標題的順序、「常用」一列的連結（全部為合成資料，不連線）。"""
from app import create_app
from app.extensions import db
from app.models import User


def _client():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        admin = User(username="home-admin", display_name="合成管理員", role="admin")
        admin.set_password("pw")
        db.session.add(admin)
        db.session.commit()
        admin_id = admin.id
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = admin_id
    return client


def test_titles_in_decided_order():
    page = _client().get("/admin/dashboard").get_data(as_text=True)
    order = ["管理員：顧系統，帳號、年度資料、使用狀況", "今天有什麼要處理？</h2>", "帳號都建好了嗎？</h2>",
             "系統有人在用嗎？各年級有多少學生？</h2>", ">常用</h2>"]
    spots = [page.index(text) for text in order]
    assert spots == sorted(spots)
    assert "系統一眼看" not in page and ">今天要處理</h2>" not in page


def test_common_links_order_and_open():
    client = _client()
    page = client.get("/admin/dashboard").get_data(as_text=True)
    block = page.split(">常用</h2>", 1)[1].split("<style>", 1)[0]
    labels = ["AI 總覽", "AI 執行紀錄與額度", "帳號管理", "一般設定", "操作紀錄", "年度資料檢查", "登入紀錄", "使用者回報"]
    spots = [block.index(f"<b>{label}</b>") for label in labels]
    assert spots == sorted(spots)
    hrefs = ["/admin/ai-overview", "/admin/ai-runs", "/admin/accounts", "/admin/settings", "/admin/audit-logs",
             "/admin/year-data", "/admin/login-logs", "/admin/feedback"]
    for href in hrefs:
        assert f'href="{href}"' in block, href
        assert client.get(href).status_code == 200, href


def test_nothing_folded_and_empty_states_have_words():
    page = _client().get("/admin/dashboard").get_data(as_text=True)
    body = page.split("data-system-overview", 1)[1].split("<style>", 1)[0]
    assert "<details" not in body
    assert "目前沒有要你處理的事。" in body or "data-admin-todo=" in body
    assert "data-accounts-empty" in body          # 只有管理員一個帳號時，帳號那一塊有一句說明
    assert "data-admin-chart" in body             # 統計圖照常畫出來
    assert "data-account-sentence" in body and "achart__stackbar" not in body  # 12-28：帳號組成改成一句話，不畫橫條


def test_download_button_wording():
    text = open("app/templates/admission_results_stats.html", encoding="utf-8").read()
    assert "下載升學名冊" in text and "下載名單（CSV）" not in text


def test_home_links_are_written_directly():
    """「AI 執行紀錄與額度」直接連到那一頁，不為了一個連結再跑一輪選單的權限判斷。"""
    text = open("app/templates/admin_dashboard.html", encoding="utf-8").read()
    assert "staff_nav_groups" not in text
    assert "url_for('admin.ai_runs_page')" in text
