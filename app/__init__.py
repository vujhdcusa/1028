import click
from flask import Flask, has_request_context, request, session
from flask.sessions import SecureCookieSessionInterface
from werkzeug.middleware.proxy_fix import ProxyFix

from app.config import Config
from app.extensions import db, migrate
from app.security import init_security


class _SecureOnHttps(SecureCookieSessionInterface):
    """登入 cookie：這次連線是 https（含經 ngrok／Cloudflare 通道進來的）就加上 Secure，
    瀏覽器之後不會用沒加密的連線送出它。本機 http://localhost 照舊，不用另外設定。
    （12-22 攻擊測試：公開站走 https，cookie 卻沒有 Secure）"""

    def get_cookie_secure(self, app):
        return bool(app.config["SESSION_COOKIE_SECURE"] or (has_request_context() and request.is_secure))


def create_app(config_overrides=None):
    app = Flask(__name__)
    app.session_interface = _SecureOnHttps()
    from app.services.autobiography_service import fact_brief
    app.add_template_filter(fact_brief, "fact_brief")  # 自傳素材卡片只顯示短版（11-26）
    from app.services import autobiography_style
    app.add_template_global(lambda draft: autobiography_style.count_blanks(getattr(draft, "content_json", draft) or {}), "bio_blanks")
    app.add_template_global(autobiography_style.CLICHES, "bio_cliches")

    app.config.from_object(Config)
    if config_overrides:
        app.config.update(config_overrides)
    if app.config["TRUST_PROXY"]:
        # 只採用最後一層可信代理提供的外部協定與主機。
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=0, x_proto=1, x_host=1)
    # 自動化測試沒指定時在請求裡直接辨識，既有測試上傳後就能拿到辨識結果
    # 雙重驗證：自動化測試與本機展示站（帳號密碼公開在登入頁）預設不強制，仍可自己到帳號選單開啟
    if (app.config.get("TESTING") or app.config.get("LOCAL_DEMO_MODE")) and "TWO_FACTOR_REQUIRED" not in (config_overrides or {}):
        app.config["TWO_FACTOR_REQUIRED"] = False
    # 管理員：只有自動化測試預設不強制；本機展示站 11-28 起也要（密碼公開，風險評鑑 R1）
    if app.config.get("TESTING") and "ADMIN_TWO_FACTOR_REQUIRED" not in (config_overrides or {}):
        app.config["ADMIN_TWO_FACTOR_REQUIRED"] = False
    if app.config.get("TESTING") and "OCR_QUEUE_MODE" not in (config_overrides or {}):
        app.config["OCR_QUEUE_MODE"] = "inline"
    if app.config.get("TESTING") and "AUTOBIOGRAPHY_BACKUP_MODE" not in (config_overrides or {}):
        app.config["AUTOBIOGRAPHY_BACKUP_MODE"] = "inline"
        app.config.setdefault("AUTOBIOGRAPHY_BACKUP_RETRY_DELAYS", (0,))
    if app.config.get("DOCUMENT_OCR_ENGINE") == "rapidocr" and app.config.get("OCR_ENGINE") is None:
        from app.services.document_analysis_service import RapidOcrEngine

        app.config["OCR_ENGINE"] = RapidOcrEngine(
            tier=app.config.get("OCR_MODEL_TIER", "server"),
            device=app.config.get("OCR_DEVICE", "cpu"),
            dml_device_id=app.config.get("OCR_DML_DEVICE_ID", 0),
        )

    db.init_app(app)
    migrate.init_app(app, db)
    init_security(app)
    from app.services import ascii_fields  # 12-02 只能打英數字的欄位：伺服器端再檢查一次
    ascii_fields.init_app(app)

    from app.services.credential_analysis import traditional_text
    app.add_template_filter(traditional_text, "traditional_text")
    from app.services.ocr_trace import describe_step
    app.add_template_filter(describe_step, "ocr_step")
    from app.services.agent_engine import taipei_time
    app.add_template_filter(taipei_time, "taipei_time")
    from app.services.autobiography_service import fact_brief
    app.add_template_filter(fact_brief, "fact_brief")  # 自傳素材卡片只顯示短版（11-26）
    from app.services.link_preview import embed_url, source_label
    from app.services.file_name import short_name
    app.add_template_filter(short_name, "short_name")  # 太長的檔名只顯示頭尾
    app.add_template_filter(embed_url, "embed_url")  # 雲端連結嵌入預覽
    app.add_template_filter(source_label, "source_label")
    from app.services.journey_service import LEARNING_OUTCOME_CATEGORIES
    app.jinja_env.globals["LEARNING_OUTCOME_CATEGORIES"] = LEARNING_OUTCOME_CATEGORIES
    from app.services.admission_score_reader import total_of
    app.add_template_global(total_of, "total_of")  # 12-14：總成績怎麼算（筆試、面試、書審各佔多少，照抄簡章）
    from app.services.prospectus_scoring import official_quota, official_scoring, technical_bonus
    app.jinja_env.globals["prospectus_source"] = official_scoring  # 12-02：簡章官方配分的頁碼與截圖
    app.jinja_env.globals["prospectus_quota"] = official_quota  # 12-02 晚：簡章寫的招生名額（沒有資料回傳 None）
    from app.services.admission_service import program_notices
    from app.services.school_form_preview import can_preview
    app.jinja_env.globals["can_preview_form"] = can_preview  # 學校指定表件有沒有圖可以看
    from app.services.admission_links import channel_pages
    app.jinja_env.globals["channel_pages"] = channel_pages  # 各校二技、轉學考招生專頁
    from app.services.technical_bonus_calc import school_year as bonus_year
    app.jinja_env.globals["bonus_year"] = bonus_year  # 優待加分表現在用哪一個學年度
    from app.services.prospectus_pages import image_url
    app.jinja_env.globals["prospectus_image_url"] = image_url  # 簡章截圖的網址
    from app.services.application_limits import for_program as application_limits
    app.jinja_env.globals["application_limits"] = application_limits  # 12-20：各校最多報幾個系、要不要統測成績
    app.jinja_env.globals["program_notices"] = program_notices  # 校系的版本提醒（全站就用那一年時不顯示）
    app.jinja_env.globals["technical_bonus_source"] = technical_bonus  # 12-02：技優甄審證照、競賽優待加分

    def teacher_title(name):
        """名字後面加「老師」；名字本身已經是「陳導師」「王老師」這類稱謂時不重複加（避免「陳導師 老師」）。"""
        name = (name or "").strip()
        return name if name.endswith(("老師", "導師", "主任", "教授")) else f"{name} 老師"
    app.add_template_filter(teacher_title, "teacher_title")
    from app.content.portfolio_tips import tips_for as portfolio_tips_for
    app.add_template_global(portfolio_tips_for, "portfolio_tips_for")
    # 自傳待補空格數與套話詞表（2026-11-25）：學生自傳頁、送審進度、導師審閱頁共用
    from app.services import autobiography_style
    app.add_template_global(lambda draft: autobiography_style.count_blanks(getattr(draft, "content_json", draft) or {}), "bio_blanks")
    app.add_template_global(autobiography_style.CLICHES, "bio_cliches")

    from app.routes.main import main_bp
    from app.routes.admin import admin_bp
    from app.routes.student import student_bp
    from app.routes.calendar import calendar_bp
    from app.routes.review import review_bp
    from app.routes.staff import staff_bp
    from app.routes.teacher import teacher_bp
    from app.routes.assistant import assistant_bp
    from app.routes.award import award_bp
    from app.routes.attendance import attendance_bp
    from app.routes.admission_result import admission_result_bp
    from app.routes.proposal_preview import proposal_preview_bp
    from app.routes.transfer_credit import transfer_credit_bp
    from app.routes.google_docs import google_docs_bp
    from app.routes.storage import storage_bp
    from app.routes.agent_plan import agent_plan_bp
    from app.routes.graduation import graduation_bp
    from app.routes.forms import forms_bp
    from app.routes.announcement import announcement_bp
    from app import models

    from app.routes import transfer_review  # register case routes before blueprints
    from app.routes import admin_batch_ai  # 批次新增學生、AI 執行紀錄
    from app.routes import admin_ai_hub  # 「AI 與 Agent」分類的頁面（G 批）
    from app.routes import admin_year_data  # 年度資料檢查
    from app.routes import admin_upkeep  # 規則與年度資料
    from app.routes import admin_curriculum_edit  # 科目表上傳與手動修改
    from app.routes import word_template  # 學校 Word 表的範本
    from app.routes import admin_school_forms  # 2026-12-28 核准附錄表件

    app.register_blueprint(main_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(calendar_bp)
    app.register_blueprint(review_bp)
    app.register_blueprint(staff_bp)
    app.register_blueprint(teacher_bp)
    app.register_blueprint(assistant_bp)
    app.register_blueprint(award_bp)
    app.register_blueprint(attendance_bp)
    app.register_blueprint(admission_result_bp)
    app.register_blueprint(proposal_preview_bp)
    app.register_blueprint(transfer_credit_bp)
    app.register_blueprint(google_docs_bp)
    app.register_blueprint(storage_bp)
    app.register_blueprint(agent_plan_bp)
    app.register_blueprint(graduation_bp)
    app.register_blueprint(forms_bp)
    from app.routes.admin_schools import admin_schools_bp
    app.register_blueprint(admin_schools_bp)
    from app.routes.admin_security import admin_security_bp
    app.register_blueprint(admin_security_bp)
    from app.routes.two_factor import two_factor_bp
    app.register_blueprint(two_factor_bp)
    from app.routes.account_password import account_password_bp
    app.register_blueprint(account_password_bp)
    from app.routes.password_reset import password_reset_bp  # 忘記密碼（2026-12-02）
    app.register_blueprint(password_reset_bp)
    from app.routes.term_review import term_review_bp
    app.register_blueprint(term_review_bp)
    from app.routes.identity import identity_bp  # 2026-11-28 身分組
    app.register_blueprint(identity_bp)
    from app.routes.feedback import feedback_bp  # 2026-12-01 回報問題給專題小組（頂端列信封按鈕）
    app.register_blueprint(feedback_bp)
    from app.routes.system_updates import system_updates_bp  # 2026-12-24 系統更新公告
    app.register_blueprint(system_updates_bp)
    from app.routes.technical_bonus import technical_bonus_bp  # 2026-12-02 證照競賽加分（技優甄審優待加分表）
    app.register_blueprint(technical_bonus_bp)
    from app.routes.scoring_lookup import scoring_lookup_bp  # 2026-12-14 查各校配分（導師、科辦）
    app.register_blueprint(scoring_lookup_bp)
    from app.routes.package_upload import package_upload_bp  # 2026-12-28 學生上傳自己改好的備審（只收 Word）
    app.register_blueprint(package_upload_bp)
    from app.routes.school_form_view import school_form_view_bp  # 2026-12-28 導師、科主任看學生填的學校指定表件
    app.register_blueprint(school_form_view_bp)
    from app.routes.work_viewer import work_viewer_bp  # 2026-12-28 導師、科主任在學生頁直接看作品內容
    app.register_blueprint(work_viewer_bp)
    from app.routes.menu_guide import menu_guide_bp  # 2026-12-01 操作說明（每個選單的滑鼠操作動畫）
    app.register_blueprint(menu_guide_bp)
    from app.routes.excel_guide import excel_guide_bp  # 2026-12-01 Excel 欄位說明（下載選單旁的連結）
    app.register_blueprint(excel_guide_bp)
    from app.routes.admin_maintenance import admin_maintenance_bp  # 2026-12-01 系統維護（找程式、維護中、功能總覽）
    app.register_blueprint(admin_maintenance_bp)
    from app.routes.pdf_edit import pdf_edit_bp  # 2026-12-02 上傳前調整 PDF（轉向、裁切；不存檔）
    app.register_blueprint(pdf_edit_bp)
    from app.services import maintenance  # 2026-12-01 維護中開關：非管理員看紅色大框、送出被擋
    maintenance.init_app(app)

    @app.cli.command("seed-roster")
    def seed_roster_command():
        """灌入高峰時期名單（老師、科助真名；學生假名）。可重複執行，不會重複新增。"""
        from app.services import roster_seed
        added = roster_seed.seed()
        from datetime import date
        from app.services import deferred_graduation  # 11-29 延畢生標示（獨立函式）
        from app.services.journey_service import academic_year_of
        added["deferred_marked"] = deferred_graduation.mark_demo_students(academic_year_of(date.today()) - 5)
        db.session.commit()
        print("已新增：" + "、".join(f"{k} {v}" for k, v in added.items()))

    @app.cli.command("import-skill-relevance")
    def import_skill_relevance_command():
        """匯入技優簡章附錄二對照表（app/content/technical_bonus_relevance_116.json）到 admission_skill_relevance；可重複執行。"""
        from app.services import technical_bonus_calc
        print(f"已匯入附錄二對照表 {technical_bonus_calc.import_seed()} 列。")

    @app.cli.command("reset-2fa")
    @click.argument("username")
    def reset_two_factor_command(username):
        """手機遺失時重設某個帳號的雙重驗證（只有能登入伺服器的人能用）。"""
        from app.models import User
        from app.services import two_factor
        user = User.query.filter_by(username=username).first()
        if user is None:
            print(f"找不到帳號 {username}。")
            return
        two_factor.reset(user, None, reason="cli")  # 驗證碼、備用碼、通行金鑰一起清掉
        db.session.commit()
        print(f"已重設 {username} 的雙重驗證（含通行金鑰），下次登入要重新設定。")
    app.register_blueprint(announcement_bp)

    @app.cli.command("im-news-refresh")
    def im_news_refresh_command():
        """公開首頁「資管科最新活動」：立刻重抓官網（平常首頁會在超過一天時自動在背景重抓）。"""
        from app.services import im_news
        print("已更新" if im_news.refresh() else "抓不到官網，沿用上一次的內容")

    @app.cli.command("agent-check")
    def agent_check_command():
        """招生資料 Agent：檢查所有官方來源有沒有更新（給排程用）。"""
        from app.models import User
        from app.services.admission_agent_service import check_all
        admin = User.query.filter_by(role="admin").order_by(User.id).first()
        if not admin:
            print("找不到管理者帳號，無法記錄執行者。")
            return
        for task in check_all(admin):
            result = task.error_message or ("有更新" if task.result_json.get("changed") else "沒有更新")
            print(f"來源 {task.target_id}：{result}")

    @app.cli.command("agent-patrol")
    def agent_patrol_command():
        """升學 Agent 背景巡查：檢查官方來源、把更新擷取成候選校系（給排程用）。"""
        from app.models import User
        from app.services.agent_patrol import run_patrol
        admin = User.query.filter_by(role="admin").order_by(User.id).first()
        if not admin:
            print("找不到管理者帳號，無法記錄執行者。")
            return
        result = run_patrol(admin)
        mode = "AI 決定步驟" if result["mode"] == "ai" else "固定流程"
        print(f"升學 Agent 巡查（{mode}）：{result['summary']}")

    if app.config["OCR_QUEUE_MODE"] == "thread":
        from app.services.ocr_queue import recover_on_startup
        recover_on_startup(app)

    from app.services.staff_nav import current_href, staff_nav_groups, student_crumb, student_current_href, student_grade, student_locks, student_nav_groups
    app.jinja_env.globals.update(staff_nav_groups=staff_nav_groups, staff_nav_current=current_href,
                                 student_nav_groups=student_nav_groups, student_nav_locks=student_locks, student_grade=student_grade,
                                 student_nav_current=student_current_href, student_nav_crumb=student_crumb)
    # 鉛筆功能（11-29）：學生自己的選單排法
    from app.services import nav_prefs as _nav_prefs
    app.jinja_env.globals.update(student_nav_prefs=_nav_prefs.load, apply_nav_sidebar=_nav_prefs.apply_sidebar,
                                 nav_tab_keys=_nav_prefs.tab_keys, nav_bubble_order=_nav_prefs.bubble_order,
                                 nav_edit_model=_nav_prefs.edit_model, nav_label=_nav_prefs.label)
    # 12-01 防呆：日期欄的 min、max 提示（後端另外用 input_guard 檢查）
    from app.services import input_guard as _input_guard
    app.context_processor(_input_guard.template_globals)

    error_texts = {
        400: ("資料沒有存", "送出的資料有問題，這次沒有存。請回上一頁重新整理後再試一次。"),
        401: ("請先登入", "這一頁要登入後才能看。你目前還沒有登入，請先登入再繼續。"),
        403: ("沒有權限", "你的帳號不能看這一頁。如果你覺得應該可以，請洽導師或系統管理員。"),
        404: ("找不到這一頁", "網址可能打錯了，或這筆資料不是你的、已經不存在。"),
        # 12-02 走查：直接打開 /logout 這類只能按按鈕送出的網址，原本是英文的 405 Method Not Allowed
        405: ("這個網址不能直接打開", "這個動作要在頁面上按按鈕才能做（例如登出要按右上角選單裡的「登出」）。請回上一頁或回首頁。"),
        429: ("太頻繁了", "短時間內送出太多次，請稍等一下再試。"),
        500: ("系統暫時出了問題", "這次操作沒有完成，資料不會因此遺失。請稍後再試一次；如果一直出現，請把剛才做的步驟告訴系統管理員。"),
    }
    staff_error_texts = {
        403: ("沒有權限", "你的帳號看不到這一頁。這一頁依角色開放（例如全年級資料只給主任、副主任，系統設定只給管理員）；如果你覺得應該可以，請洽系統管理員。"),
        404: ("找不到這一頁", "網址可能打錯了、這筆資料已經不存在，或不是你能看的資料（例如別班的學生）。請按「回我的工作台」，或從選單挑要做的功能。"),
    }

    def friendly_error(error):
        """400、401、403、404 改成中文頁面（10-27 實測問題 5；400 為 11-18 補）；狀態碼不變，給程式讀的請求照樣回 JSON。"""
        from flask import jsonify, render_template, request, url_for
        from app.routes.main import get_current_user
        title, message = error_texts[error.code]
        if error.code == 500:
            # 細節只進伺服器紀錄，不給使用者看
            app.logger.error("未處理的錯誤", exc_info=getattr(error, "original_exception", None) or error)
            # 寫入失敗（例如資料庫被鎖住）後交易要先復原，不然下面查使用者又出錯，畫面只剩英文 500（11-30 巡檢）
            db.session.rollback()
        back = None
        if error.code == 400:
            # 2026-11-18 四角色實走：表單填錯時原本跳出英文「Bad Request」空白頁。
            # 程式寫的中文原因直接顯示；Flask 預設的英文說明（例如表單過期）改用通用說明。
            description = getattr(error, "description", "") or ""
            if any("\u4e00" <= char <= "\u9fff" for char in description):
                message = description
            referrer = request.referrer or ""
            back = referrer if referrer.startswith(request.host_url) else None
        denied_reason = None
        if error.code == 403:
            # 12-28 大測試 F-03：程式寫了中文原因的 403（例如主任關掉的科助權限）直接顯示原因，和 400 同一個做法。
            description = getattr(error, "description", "") or ""
            if any("\u4e00" <= char <= "\u9fff" for char in description):
                message = denied_reason = description
        if request.accept_mimetypes.best == "application/json":
            return jsonify(error=title, message=message), error.code
        if error.code == 400 and error.description == "Invalid CSRF token":
            from app.routes.main import retry_expired_login
            retry = retry_expired_login()
            if retry is not None:
                return retry
        from flask import session
        from app.services.admin_guard import LOGGED_OUT
        next_path = request.full_path.rstrip("?") if error.code == 401 and request.method == "GET" else None
        user = get_current_user()
        if error.code == 403 and request.method == "GET" and user is not None:
            # 主任端走查 2026-11-26：同一個瀏覽器換帳號登入後按「上一頁」，會回到上一個角色的工作台網址而看到「沒有權限」。
            # 打開的是別的角色的工作台時，直接帶回自己的工作台，不顯示錯誤。
            from app.services.feature_switches import HOME_ENDPOINTS
            dashboards = {url_for(endpoint) for endpoint in HOME_ENDPOINTS.values()}
            own = HOME_ENDPOINTS.get(user.role)
            if own and request.path in dashboards and request.path != url_for(own):
                from flask import redirect
                return redirect(url_for(own))
        admin_logged_out = error.code == 401 and bool(session.pop(LOGGED_OUT, None))
        home_url = None
        if user is not None and user.role in ("teacher", "staff", "admin"):
            # 教職員的錯誤頁：說明依角色寫清楚，並回自己的工作台（不是公開首頁）
            title, message = staff_error_texts.get(error.code, (title, message))
            if denied_reason:
                message = denied_reason
            home_url = url_for({"teacher": "main.teacher_dashboard", "staff": "main.staff_dashboard", "admin": "main.admin_dashboard"}[user.role])
        return render_template("error_page.html", user=user, code=error.code, title=title,
                               message=message, next_path=next_path, admin_logged_out=admin_logged_out,
                               back=back, home_url=home_url), error.code

    for code in error_texts:
        app.register_error_handler(code, friendly_error)

    from sqlalchemy.exc import DataError

    def value_out_of_range(error):
        """12-01 防呆全站保險：數字太大（SQLite 溢位）或資料庫回報數值超出範圍、文字太長（正式站 MySQL），
        以前是「系統暫時出了問題」500；現在退回這次寫入、顯示白話的 400，請使用者改小或縮短。"""
        from werkzeug.exceptions import BadRequest
        db.session.rollback()
        app.logger.warning("輸入超出範圍，已擋下", exc_info=error)
        from flask import request
        if request.method in ("GET", "HEAD") and any(
                isinstance(value, int) and value > 2**63 - 1 for value in (request.view_args or {}).values()):
            # 12-28 大測試 T-10：只是打開頁面（網址裡的編號打成一長串數字）沒有東西要存，當成找不到這一頁
            from werkzeug.exceptions import NotFound
            return friendly_error(NotFound())
        return friendly_error(BadRequest(description="輸入的數字太大或文字太長，這次沒有存。請改小或縮短後再送出一次。"))

    app.register_error_handler(OverflowError, value_out_of_range)
    app.register_error_handler(DataError, value_out_of_range)

    from app.services.storage_service import StorageSaveFailed

    def file_not_saved(error):
        """12-24 回報 F-378：檔案寫不進去時退回這次操作，用中文說明，不要 500。"""
        from werkzeug.exceptions import BadRequest
        db.session.rollback()
        return friendly_error(BadRequest(description=str(error)))

    app.register_error_handler(StorageSaveFailed, file_not_saved)

    @app.errorhandler(413)
    def file_too_large(_error):
        from flask import render_template, request
        from app.routes.main import get_current_user
        limit_mb = app.config["MAX_CONTENT_LENGTH"] // (1024 * 1024)
        back = request.referrer if request.referrer and request.referrer.startswith(request.host_url) else None
        return render_template("upload_too_large.html", user=get_current_user(), limit_mb=limit_mb, back=back), 413

    @app.url_defaults
    def static_version(endpoint, values):
        """CSS、JS 網址自動加 ?v=檔案修改時間（2026-11-13）：改了樣式，手機瀏覽器不會還用舊的快取。"""
        if endpoint != "static" or "v" in values or not str(values.get("filename", "")).endswith((".css", ".js")):
            return
        import os
        try:
            values["v"] = int(os.path.getmtime(os.path.join(app.static_folder, values["filename"])))
        except OSError:
            pass

    # 11-27：升學 Agent 定期自動巡查（預設每半年；測試時不啟動）
    from app.services import agent_scheduler
    agent_scheduler.start(app)
    # 11-30：資管科最新活動 Agent 排程（預設每天；測試時不啟動）
    from app.services import im_news
    im_news.start(app)
    # 12-14：資源回收桶滿 30 天清除（測試時不啟動）
    from app.services import trash_service
    trash_service.start(app)

    # 12-28 攻擊測試 X-06：回應的 Server 標頭不寫出伺服器軟體與版本。
    # 展示站用的開發用伺服器原本每個回應都寫 Werkzeug/x.y Python/x.y，而且是伺服器自己加的，
    # 在 after_request 蓋不掉（會變成兩行），所以改掉它報的名稱。換成正式的 WSGI 伺服器時這段沒有作用。
    try:
        from werkzeug.serving import WSGIRequestHandler
        WSGIRequestHandler.version_string = lambda self: "portfolio"
    except Exception:  # 沒有這個類別（換了伺服器）就不處理
        pass

    @app.after_request
    def _security_headers(response):
        """基本安全標頭（11-26 驗收補上）：不讓別的網站把本站框進去、瀏覽器不猜檔案類型、外連不帶完整網址。"""
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        # 12-28 攻擊測試 X-06：多一層基本的內容安全政策。只放不會影響現有畫面的三條：
        # 別的網站不能把本站框進去、不能用 <base> 改掉相對網址、外掛內容（<object>/<embed>）只收本站的。
        # 12-28 測試報告 F006：再加 script-src，外部程式只收 Google 登入與雲端硬碟挑檔這兩個網址，其他網站的程式一律不載入。
        # 頁面裡有內嵌的程式，所以仍要留 'unsafe-inline'；要拿掉得先逐頁把內嵌程式搬到 js 檔。
        response.headers.setdefault("Content-Security-Policy",
                                    "frame-ancestors 'self'; base-uri 'self'; object-src 'self'; "
                                    "script-src 'self' 'unsafe-inline' https://apis.google.com https://accounts.google.com")
        if request.is_secure:  # 12-22：走 https 時要瀏覽器之後都用 https 連這個網址
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        # 12-01：登入後的頁面不讓瀏覽器留存，登出後按「上一頁」才不會看到上一位的畫面。
        # 只管網頁與資料回應；樣式、圖片等靜態檔照常留存。已經自己設定的頁面不覆蓋。
        if session.get("user_id") and response.mimetype in ("text/html", "application/json"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    # 12-02 多人同時使用測試：每一頁帶出約 52 個靜態檔（樣式、程式、圖示），瀏覽器原本每次換頁都要
    # 重新向伺服器確認一遍，而且全部不壓縮（首頁第一次開要下載 1 MB 多）。40 個人同時用，
    # 光這些確認就佔掉大部分連線。改成：
    #   ・網址帶 ?v=（樣式、程式；檔案一改網址就變）→ 瀏覽器留一年，不再回頭問
    #   ・沒帶版本的靜態檔（圖片）→ 留一小時
    #   ・網頁、樣式、程式、JSON、SVG → 瀏覽器說能解壓縮才壓（圖片、PDF、下載檔不動）
    GZIP_TYPES = ("text/html", "text/css", "text/javascript", "application/javascript",
                  "application/json", "image/svg+xml", "text/plain")

    @app.after_request
    def _static_cache_and_gzip(response):
        from flask import request
        if request.endpoint == "static" and response.status_code in (200, 304):
            response.headers["Cache-Control"] = ("public, max-age=31536000, immutable" if request.args.get("v")
                                                 else "public, max-age=3600")
        try:
            if (response.status_code != 200 or response.mimetype not in GZIP_TYPES
                    or "gzip" not in request.headers.get("Accept-Encoding", "").lower()
                    or response.headers.get("Content-Encoding") or response.headers.get("Content-Range")
                    or "attachment" in response.headers.get("Content-Disposition", "")
                    or (response.is_streamed and request.endpoint != "static")):
                return response
            import gzip
            response.direct_passthrough = False
            body = response.get_data()
            if len(body) < 1024:
                return response
            response.set_data(gzip.compress(body, 5))
            response.headers["Content-Encoding"] = "gzip"
            response.headers["Content-Length"] = str(len(response.get_data()))
            response.vary.add("Accept-Encoding")
        except Exception:  # noqa: BLE001  壓縮失敗就照原樣送，不能讓頁面壞掉
            return response
        return response

    return app
