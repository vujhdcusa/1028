"""校系簡章指定、由學生另行填寫的官方表單。"""

NTUB_FORMS_PAGE = "https://imd.ntub.edu.tw/p/405-1043-94127,c1512.php?Lang=zh-tw"
NTUB_PROSPECTUS = "https://www.jctv.ntut.edu.tw/downloads/116/enter/116enter_general.pdf#page=77"

_DOWNLOAD = "https://imd.ntub.edu.tw/app/index.php?Action=downloadfile"
NTUB_FORMS = (
    {
        "label": "表 A 自我推薦摘要表",
        "url": (_DOWNLOAD
                + "&file=Y2dsZThDYTAyWmxrOEc0TjRvRmFURTBRTGFOajVQK1Q4dVRkNmxheGxuOW8xZGUxTUFYdUp6N0wyMjNmQm9kaGdnajRnZlNKQWpPQ2M3SWZmVktDNGZuUmYwYXBHVU1TcWFmYmRqelBkY1k9"
                + "&fname=WGQ4eUxHSXVjV1R6WkpVdXdzRzE4dmoyZ0VWblhUNEY3YTFkNWsrNFA1R1RpOFlDQTlJNVYyWGZiSDMxbVA5dyttK2QyS1FZYlRYZDVxdUlMTFVXOU8vViszTDl1NWlTYjZqYVdoYm5BNkorNmVJZmkxMWc3SUd3MzdxOUJoSTV4Y1pWR3QzTnRNdzE0UHdGb3BBR2dDbFVIK0lUWVhBNlpQSnhBSEgxWkJrPQ==&cg=1512"),
    },
    {
        "label": "表 B 課程學習成果工作內容與貢獻度表",
        "url": (_DOWNLOAD
                + "&file=Y2dsZThDYTAyWmxrOEc0TjRvRmFURTBRTGFOajVQK1Q4dVRkNmxheGxuK0t5T3U5WnhZazMyNytTVzUxeVhUcmdnajRnZlNKQWpPQ2M3SWZmVktDNGZuUmYwYXBHVU1TcWFmYmRqelBkY1k9"
                + "&fname=WS95bXk3QkFIU0ZVakJsaCtRU0JzMjN3R1ROSU1OUm1mNVBrd25lcnc3c2xFcGthc2JibFN2YTdhdEcyMTlLbXhSMHZuVzEvZTBVNDBtVGxmejVZMFE1YnEzRS9XU3Q4eWZUelRvUFhYYzZrNFA1MkttOXNNRU1LNTFJdlo3NUlkdkt2M1gwVUI0R2FBUFVsSmtoUGNiWGtqSmdZTXdvL2NhYmYyeDhKWUFBMUhjM01wNy9uTFhEK2dNRWsrMmdKY0d0eUk5Sm1NNCtQNVFCaXlUaWQ2QT09&cg=1512"),
    },
)


# 列出這個校系簡章要求學生另外準備的表件（例如推薦函、切結書）
# 功能 S-57、S-59、S-60、S-63、S-66、S-67、T-19｜共用程式
def required_forms(program):
    if (program.admission_year, program.program_code, program.school_name) != (
        116, "208003", "國立臺北商業大學",
    ):
        return None
    return {"items": NTUB_FORMS, "official_page": NTUB_FORMS_PAGE, "prospectus": NTUB_PROSPECTUS}
