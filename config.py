"""Central configuration. Everything can be overridden with environment variables
(see .env.example). Policy numbers are ILLUSTRATIVE demo values, not a real bank policy."""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("UW_DATA_DIR", BASE_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
REPORT_DIR = DATA_DIR / "reports"
OUTBOX_DIR = DATA_DIR / "outbox"
DB_PATH = DATA_DIR / "underwriting.db"
FONT_DIR = BASE_DIR / "assets" / "fonts"

for _d in (DATA_DIR, UPLOAD_DIR, REPORT_DIR, OUTBOX_DIR):
    _d.mkdir(parents=True, exist_ok=True)


def _secret_key() -> str:
    env = os.getenv("UW_SECRET_KEY")
    if env:
        return env
    f = DATA_DIR / ".secret_key"
    if f.exists():
        return f.read_text().strip()
    key = secrets.token_hex(32)
    f.write_text(key)
    try:
        f.chmod(0o600)
    except OSError:
        pass
    return key


SECRET_KEY = _secret_key()
BASE_URL = os.getenv("UW_BASE_URL", "http://localhost:5000")

# ---- uploads -------------------------------------------------------------
ALLOWED_EXTENSIONS = {
    "pdf", "doc", "docx", "rtf", "odt", "txt", "csv", "xls", "xlsx", "ods",
    "png", "jpg", "jpeg", "tif", "tiff", "bmp", "webp", "gif",
}
MAX_FILE_MB = 20
MAX_FILES_PER_APPLICATION = 25

# ---- demo pacing (seconds between visible stages; 0 disables) -------------
STEP_DELAY = float(os.getenv("UW_STEP_DELAY", "0.8"))

# ---- ILLUSTRATIVE credit policy -------------------------------------------
POLICY = {
    "min_vintage_years": 2,
    "min_dscr": 1.25,
    "max_loan_amount": 5_000_000,
    "min_statement_months": 6,
    "revenue_variance_flag": 0.20,     # declared vs bank-evidenced gap that triggers A2A investigation
    "large_txn_floor": 100_000,        # amounts below this are never treated as "unusual large"
    "cash_structuring_band": (40_000, 49_999),
    "indicative_rate": 12.5,           # used by Risk agent for the proposed-EMI part of DSCR
    "default_tenure_months": 60,
    "rate_bands": {                    # annual % by risk category (min, max)
        "Low": (10.5, 11.75),
        "Medium": (12.0, 13.5),
        "High": (14.0, 16.0),
    },
    "stress_revenue_drop": 0.20,
    "risk_amount_cap": {"Low": 1.0, "Medium": 1.0, "High": 0.6},   # share of the request a risk grade may support
}

# ---- mail -----------------------------------------------------------------
SMTP = {
    "host": os.getenv("SMTP_HOST", ""),
    "port": int(os.getenv("SMTP_PORT", "587")),
    "user": os.getenv("SMTP_USER", ""),
    "password": os.getenv("SMTP_PASSWORD", ""),
    "from": os.getenv("SMTP_FROM", os.getenv("SMTP_USER", "underwriting-desk@localhost")),
    "security": os.getenv("SMTP_SECURITY", "starttls").lower(),  # starttls | ssl | none
    "timeout": int(os.getenv("SMTP_TIMEOUT", "20")),
}

# ---- seed users (change passwords via env before any real use) -------------
SEED_USERS = [
    {
        "username": "officer",
        "full_name": "Credit Officer",
        "email": os.getenv("OFFICER_EMAIL", "officer@example.com"),
        "role": "officer",
        "password": os.getenv("UW_OFFICER_PASSWORD", "Officer@123"),
    },
    {
        "username": "analyst",
        "full_name": "Branch Analyst",
        "email": os.getenv("ANALYST_EMAIL", "analyst@example.com"),
        "role": "analyst",
        "password": os.getenv("UW_ANALYST_PASSWORD", "Analyst@123"),
    },
]
