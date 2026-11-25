import os

from app import create_app

app = create_app()


if __name__ == "__main__":
    # 預設關閉除錯模式（11-26 驗收）：除錯模式出錯時可在網頁上執行程式，正式環境絕不能開；開發時自己設 FLASK_DEBUG=true
    debug = os.getenv("FLASK_DEBUG", "false").lower() in ("true", "1", "yes")
    app.run(debug=debug)
