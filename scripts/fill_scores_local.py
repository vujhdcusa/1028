"""用這台電腦上的免費 AI（Ollama）補還沒有評分項目的校系，不會連到付費 AI。

用法：python scripts/fill_scores_local.py 115 [只補哪一所學校]
要先開著 Ollama。讀寫哪個資料庫看 .env 的設定。結果一律待核准。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.services import admission_score_reader as reader  # noqa: E402
from app.services import ai_gateway  # noqa: E402

if __name__ == "__main__":
    with create_app().app_context():
        print(reader.fill(int(sys.argv[1]), ai_gateway.CALLERS["ollama"], school=sys.argv[2] if len(sys.argv) > 2 else None,
                          report=lambda line: print(line, flush=True)))
