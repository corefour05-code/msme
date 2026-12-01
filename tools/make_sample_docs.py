"""Generate demo applicant documents in many formats.

    python tools/make_sample_docs.py                     # ./sample_documents/mismatch  (the jury scenario)
    python tools/make_sample_docs.py --scenario clean    # consistent applicant, no flags
    python tools/make_sample_docs.py --alt               # also write the same statement as xlsx/csv/docx/doc/jpg/scanned-pdf/txt

Scenario "mismatch": declared revenue ₹5,00,000/month, bank recurring credits ≈ ₹3,00,000/month and one
illustrative ₹8,00,000 credit that leaves the account the next day (needs investigation – not proof of fraud).
All names and numbers are fictitious; identifiers carry valid checksums so the validators can be exercised.
"""
from __future__ import annotations

import argparse
import csv
import random
import shutil
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.validators import make_aadhaar, make_gstin  # noqa: E402

PAN = "BQRPK4821L"
GSTIN = make_gstin("33", PAN)
AADHAAR11 = "23456789012"
AADHAAR = make_aadhaar(AADHAAR11)
OWNER = "RAJESH KUMAR"
BUSINESS = "Sri Lakshmi Textiles"
ACCOUNT_NO = "50100123456789"
IFSC = "HDFC0001234"
START, END = date(2026, 4, 1), date(2026, 9, 30)
CUSTOMERS = ["ABC GARMENTS", "SUNRISE EXPORTS", "KAVERI APPARELS", "METRO RETAIL", "LOTUS FASHIONS", "NEW AGE TEXTILES"]


def f2(x: float) -> str:
    return f"{x:,.2f}"


def build_transactions(scenario: str, seed: int = 7) -> tuple[list[dict], float]:
    rnd = random.Random(seed)
    monthly_credit_target = 300_000
    opening = 180_000.0
    ev: list[tuple[date, str, float, str]] = []   # (date, desc, amount, 'CR'|'DR')
    for m in range(6):
        y, mo = 2026, 4 + m
        target = monthly_credit_target * rnd.uniform(0.97, 1.03)
        cuts = sorted(rnd.uniform(0.1, 0.9) for _ in range(5))
        parts = [b - a for a, b in zip([0] + cuts, cuts + [1])]
        for k, share in enumerate(parts):
            amt = round(target * share / 100) * 100
            ev.append((date(y, mo, rnd.randint(2, 26)), f"NEFT-CR-{CUSTOMERS[(k + m) % 6]}-REF{y}{mo:02d}{rnd.randint(1000, 9999)}", float(amt), "CR"))
        ev.append((date(y, mo, 1 + rnd.randint(0, 2)), f"NEFT-DR-SRI VENKATESWARA YARNS-REF{y}{mo:02d}{rnd.randint(1000, 9999)}", round(rnd.uniform(86000, 96000), -2), "DR"))
        ev.append((date(y, mo, 12), f"NEFT-DR-KAVITHA DYEING WORKS-REF{y}{mo:02d}{rnd.randint(1000, 9999)}", round(rnd.uniform(24000, 30000), -2), "DR"))
        ev.append((date(y, mo, 28), f"SALARY PAYROLL STAFF-REF{y}{mo:02d}{rnd.randint(1000, 9999)}", round(rnd.uniform(66000, 72000), -2), "DR"))
        ev.append((date(y, mo, 7), "ELECTRICITY BESCOM BILL PAYMENT", round(rnd.uniform(16000, 20000), -2), "DR"))
        ev.append((date(y, mo, 5), "FACTORY RENT TRANSFER", 25000.0, "DR"))
        ev.append((date(y, mo, 20), "GST PAYMENT CHALLAN", round(rnd.uniform(8000, 10000), -2), "DR"))
        ev.append((date(y, mo, 15), "EMI HDFC LOAN 000123", 15000.0, "DR"))
        ev.append((date(y, mo, 9), "ATM CASH WDL", 10000.0, "DR"))
    if scenario == "mismatch":
        ev.append((date(2026, 8, 28), "RTGS-CR-PRIME TRADELINK PVT LTD-REF20260828", 800_000.0, "CR"))
        ev.append((date(2026, 8, 29), "RTGS-DR-GLOBAL ENTERPRISES-REF20260829", 790_000.0, "DR"))
    ev.sort(key=lambda e: (e[0], e[3] == "DR"))
    bal, rows = opening, []
    for d, desc, amt, kind in ev:
        bal += amt if kind == "CR" else -amt
        rows.append({"date": d, "desc": desc, "debit": amt if kind == "DR" else None,
                     "credit": amt if kind == "CR" else None, "balance": round(bal, 2)})
    return rows, opening


def statement_lines(rows, opening):
    head = ["HDFC BANK LTD", "STATEMENT OF ACCOUNT",
            f"Account Name: {BUSINESS}", f"Account Number: {ACCOUNT_NO}", f"IFSC: {IFSC}",
            f"Period: {START:%d-%m-%Y} to {END:%d-%m-%Y}", f"Opening Balance: {f2(opening)}", ""]
    body = [f"{r['date']:%d-%m-%Y}  {r['desc']}  " + (f2(r['debit']) if r['debit'] else f2(r['credit'])) + f"  {f2(r['balance'])}" for r in rows]
    return head + ["Date  Narration  Withdrawal / Deposit  Balance"] + body + ["", f"Closing Balance: {f2(rows[-1]['balance'])}"]


def write_statement_pdf(path: Path, rows, opening):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    ss = getSampleStyleSheet()
    S = [Paragraph("HDFC BANK LTD", ss["Title"]), Paragraph("STATEMENT OF ACCOUNT", ss["Heading2"]),
         Paragraph(f"Account Name: {BUSINESS}<br/>Account Number: {ACCOUNT_NO}<br/>IFSC: {IFSC}<br/>"
                   f"Period: {START:%d-%m-%Y} to {END:%d-%m-%Y}<br/>Opening Balance: {f2(opening)}", ss["BodyText"]), Spacer(1, 8)]
    data = [["Date", "Narration", "Withdrawal", "Deposit", "Balance"]]
    for r in rows:
        data.append([f"{r['date']:%d-%m-%Y}", r["desc"], f2(r["debit"]) if r["debit"] else "", f2(r["credit"]) if r["credit"] else "", f2(r["balance"])])
    t = Table(data, colWidths=[60, 230, 62, 62, 66], repeatRows=1)
    t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 6.5), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey)]))
    S += [t, Spacer(1, 6), Paragraph(f"Closing Balance: {f2(rows[-1]['balance'])}", ss["BodyText"])]
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=24, rightMargin=24, topMargin=30, bottomMargin=30).build(S)


def write_gst_docx(path: Path, scenario: str, rnd_seed: int = 3):
    import docx
    rnd = random.Random(rnd_seed)
    d = docx.Document()
    d.add_heading("GSTR-3B – Monthly Return Summary", 1)
    d.add_paragraph(f"GSTIN: {GSTIN}")
    d.add_paragraph(f"Legal Name: {OWNER.title()}")
    d.add_paragraph(f"Trade Name: {BUSINESS}")
    d.add_paragraph("Table 3.1 – Details of outward supplies and inward supplies liable to reverse charge")
    t = d.add_table(rows=1, cols=5)
    for i, h in enumerate(["Return Period", "Taxable Value", "IGST", "CGST", "SGST"]):
        t.rows[0].cells[i].text = h
    total = 0
    base = 480_000 if scenario == "mismatch" else 300_000
    for m, name in enumerate(["Apr", "May", "Jun", "Jul", "Aug", "Sep"]):
        tv = round(base * rnd.uniform(0.96, 1.04), -2); total += tv
        row = t.add_row().cells
        row[0].text = f"{name}-2026"; row[1].text = f2(tv); row[2].text = "0.00"; row[3].text = f2(tv * 0.025); row[4].text = f2(tv * 0.025)
    d.add_paragraph(f"Total Taxable Value: {f2(total)}")
    d.save(path)


def write_itr_pdf(path: Path, scenario: str):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate
    ss = getSampleStyleSheet()
    turnover = 5_800_000 if scenario == "mismatch" else 3_600_000
    lines = ["INCOME TAX DEPARTMENT", "Income Tax Return Acknowledgement – ITR-4 (Sugam)", "Assessment Year: 2026-27",
             f"Name of Assessee: {OWNER.title()}", f"PAN: {PAN}", "Acknowledgement Number: 482915736204815",
             "Verification: e-Verified through Aadhaar OTP",
             f"Total Turnover: {f2(turnover)}", f"Net Profit: {f2(turnover * 0.08)}",
             f"Gross Total Income: {f2(turnover * 0.08)}", f"Total Income: {f2(turnover * 0.08 - 50000)}",
             "Total Tax Paid: 18,200.00"]
    SimpleDocTemplate(str(path), pagesize=A4).build([Paragraph(l, ss["BodyText"]) for l in lines])


def write_kyc_png(path: Path):
    from PIL import Image, ImageDraw, ImageFont
    font_path = Path(__file__).resolve().parent.parent / "assets" / "fonts" / "DejaVuSans.ttf"
    fnt = ImageFont.truetype(str(font_path), 30)
    big = ImageFont.truetype(str(font_path), 36)
    img = Image.new("RGB", (1300, 760), "white")
    d = ImageDraw.Draw(img)
    y = 40
    for text, f in [("INCOME TAX DEPARTMENT", big), ("GOVT. OF INDIA", fnt), (f"Name: {OWNER}", fnt),
                    (f"Permanent Account Number: {PAN}", fnt), ("Date of Birth: 14/05/1985", fnt), ("", fnt),
                    ("Government of India", big), (f"Name: {OWNER}", fnt), ("Date of Birth: 14/05/1985", fnt),
                    (f"Aadhaar No: {AADHAAR[:4]} {AADHAAR[4:8]} {AADHAAR[8:]}", big), ("Unique Identification Authority of India", fnt)]:
        d.text((50, y), text, fill="black", font=f); y += 62
    img.save(path)


def write_alternates(out: Path, rows, opening):
    out.mkdir(parents=True, exist_ok=True)
    # xlsx
    import openpyxl
    wb = openpyxl.Workbook(); ws = wb.active
    ws.append(["Statement of Account", BUSINESS]); ws.append([f"Account Number: {ACCOUNT_NO}"]); ws.append([f"Opening Balance: {f2(opening)}"])
    ws.append(["Date", "Narration", "Debit", "Credit", "Balance"])
    for r in rows:
        ws.append([r["date"], r["desc"], r["debit"], r["credit"], r["balance"]])
    wb.save(out / "bank_statement.xlsx")
    # csv
    with open(out / "bank_statement.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["Date", "Narration", "Debit", "Credit", "Balance"])
        for r in rows:
            w.writerow([f"{r['date']:%d-%m-%Y}", r["desc"], r["debit"] or "", r["credit"] or "", r["balance"]])
    # txt
    (out / "bank_statement.txt").write_text("\n".join(statement_lines(rows, opening)))
    # docx (+ legacy .doc via LibreOffice)
    import docx
    d = docx.Document()
    for l in statement_lines(rows, opening)[:7]:
        d.add_paragraph(l)
    t = d.add_table(rows=1, cols=5, style="Table Grid")
    for i, h in enumerate(["Date", "Narration", "Debit", "Credit", "Balance"]):
        t.rows[0].cells[i].text = h
    for r in rows:
        c = t.add_row().cells
        c[0].text = f"{r['date']:%d-%m-%Y}"; c[1].text = r["desc"]; c[2].text = f2(r["debit"]) if r["debit"] else ""
        c[3].text = f2(r["credit"]) if r["credit"] else ""; c[4].text = f2(r["balance"])
    d.save(out / "bank_statement.docx")
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if exe:  # legacy .doc: LibreOffice's DOC export flattens tables, so use one paragraph per row
        tmp = Path(tempfile.mkdtemp())
        dd = docx.Document()
        for l in statement_lines(rows, opening):
            dd.add_paragraph(l)
        dd.save(tmp / "bank_statement_legacy.docx")
        prof = tempfile.mkdtemp()
        subprocess.run([exe, f"-env:UserInstallation=file://{prof}", "--headless", "--convert-to", "doc", "--outdir", str(out),
                        str(tmp / "bank_statement_legacy.docx")], capture_output=True, timeout=120)
    # image statement (photo-style) + scanned PDF
    from PIL import Image, ImageDraw, ImageFont
    font_path = Path(__file__).resolve().parent.parent / "assets" / "fonts" / "DejaVuSansMono.ttf"
    font_path = font_path if font_path.exists() else Path(__file__).resolve().parent.parent / "assets" / "fonts" / "DejaVuSans.ttf"
    fnt = ImageFont.truetype(str(font_path), 24)
    lines = statement_lines(rows, opening)
    img = Image.new("RGB", (1800, 40 + 36 * len(lines)), "white"); dr = ImageDraw.Draw(img)
    for i, l in enumerate(lines):
        dr.text((30, 20 + 36 * i), l, fill="black", font=fnt)
    img.save(out / "bank_statement_scan.png"); img.convert("RGB").save(out / "bank_statement_scan.jpg", quality=88)
    img.save(out / "bank_statement_scanned.pdf", "PDF", resolution=150)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", choices=["mismatch", "clean"], default="mismatch")
    ap.add_argument("--out", default=None)
    ap.add_argument("--alt", action="store_true", help="also write alternate formats of the bank statement")
    a = ap.parse_args()
    out = Path(a.out or Path(__file__).resolve().parent.parent / "sample_documents" / a.scenario)
    out.mkdir(parents=True, exist_ok=True)
    rows, opening = build_transactions(a.scenario)
    write_statement_pdf(out / "bank_statement.pdf", rows, opening)
    write_gst_docx(out / "gst_return.docx", a.scenario)
    write_itr_pdf(out / "itr_acknowledgement.pdf", a.scenario)
    write_kyc_png(out / "kyc_pan_aadhaar.png")
    if a.alt:
        write_alternates(out / "alt_formats", rows, opening)
    declared = 500_000 if a.scenario == "mismatch" else 300_000
    print(f"Sample documents written to {out}")
    print(f"Use: applicant '{OWNER.title()}', business '{BUSINESS}', loan ₹10,00,000, 60 months, declared monthly revenue ₹{declared:,}, existing EMI ₹15,000, vintage 6 years")


if __name__ == "__main__":
    main()
