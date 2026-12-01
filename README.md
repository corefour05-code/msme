# Agentic AI MSME Loan Underwriting Desk

Working Python application: login → application + documents (PDF / DOC / DOCX / images / XLS / CSV / TXT) →
AI Orchestrator → six specialist agents → CAM report (PDF) e-mailed to the officer → human decision → activity log.

## Run
```
pip install -r requirements.txt        # plus system packages: tesseract-ocr, libreoffice (for .doc)
python run.py                          # http://127.0.0.1:5000
```
Logins: `officer / Officer@123` (can decide) · `analyst / Analyst@123` (can upload/run, cannot decide). Change via env vars.

Try it: `python tools/make_sample_docs.py --alt` creates `sample_documents/mismatch/` (the jury scenario: declared ₹5,00,000/month,
bank ≈ ₹3,00,000/month, one ₹8,00,000 credit that leaves next day) and `alt_formats/` (same statement as xlsx, csv, docx, legacy doc, png, jpg, scanned pdf, txt).
Use applicant "Rajesh Kumar", "Sri Lakshmi Textiles", ₹10,00,000, 60 months, declared ₹5,00,000, EMI ₹15,000, 6 years.

## Files (one per agent)
| File | Agent | Model / library |
|---|---|---|
| agents/document_intelligence_agent.py | Document Intelligence | Tesseract OCR, pdfplumber, python-docx, openpyxl, regex NER, PAN/Aadhaar(Verhoeff)/GSTIN validators |
| agents/financial_analysis_agent.py | Financial Analysis | pandas + NumPy (reconciliation, outliers, trend, CV) |
| agents/fraud_detection_agent.py | Fraud Detection | scikit-learn IsolationForest + explainable rules |
| agents/risk_assessment_agent.py | Risk Assessment | DSCR engine + weighted scorecard (NumPy) |
| agents/compliance_agent.py | Compliance | rule engine, fuzzy name match, cross-document checks |
| agents/loan_structuring_agent.py | Loan Structuring | EMI/DSCR constraint solver |
| core/orchestrator.py | AI Orchestrator | task plan, A2A router, parallel execution, failure isolation |
| core/cam_report.py · core/mailer.py · core/activity_log.py | CAM PDF · e-mail · audit log | reportlab · smtplib |

## Honest notes
* **E-mail**: real SMTP when `SMTP_HOST` is set (tested against a live local SMTP server). Otherwise the full `.eml` is saved in `data/outbox/` and the UI/log say "not sent". Failures are shown, never hidden.
* **No trained credit model**: Risk uses a transparent scorecard because there is no labelled repayment data. Policy limits (`config.py`) are illustrative.
* **Fraud agent flags, never convicts**; the Loan agent never auto-rejects; only an officer decision changes a case's outcome.
* **OCR** quality depends on scan quality; low-confidence reads are flagged. Aadhaar is stored masked (last 4 digits).
* `UW_STEP_DELAY` only paces the UI so agents are visible one by one; set 0 for full speed.
* Demo passwords and the dev server are for exhibition use; set real secrets and use waitress/gunicorn behind HTTPS otherwise.

## Tests
`python tests/test_system.py` (13 tests: all file formats, A2A order, tamper detection, SMTP, login/CSRF/lockout, full web flow).
# msme
