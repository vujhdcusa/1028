# 集中建立資料庫與遷移等 Flask 擴充物件，由應用程式初始化時綁定。
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()
migrate = Migrate()
