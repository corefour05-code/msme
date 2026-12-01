"""Start the Agentic AI MSME Loan Underwriting Desk.

    python run.py                 # http://127.0.0.1:5000
    UW_HOST=0.0.0.0 UW_PORT=8000 python run.py
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from web.app import create_app  # noqa: E402

app = create_app()

if __name__ == "__main__":
    host, port = os.getenv("UW_HOST", "127.0.0.1"), int(os.getenv("UW_PORT", "5000"))
    print(f"\n  Underwriting Desk running on http://{host}:{port}")
    print("  Demo logins:  officer / Officer@123   ·   analyst / Analyst@123   (override with UW_OFFICER_PASSWORD / UW_ANALYST_PASSWORD)\n")
    try:
        from waitress import serve
        serve(app, host=host, port=port, threads=8)
    except ImportError:
        app.run(host=host, port=port, threaded=True, debug=False)
