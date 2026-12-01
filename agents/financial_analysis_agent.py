"""Agent 2 – Financial Analysis Agent.

Model / tooling : pandas + NumPy statistical analysis (monthly aggregation, robust outlier
                  detection via IQR/median, trend regression, coefficient of variation).
Does            : reconciles DECLARED revenue vs BANK-evidenced credits vs GST turnover vs ITR,
                  splits expenses, computes cash-flow health, and – when the declared/bank gap
                  breaches policy – asks the Orchestrator to route an investigation request to the
                  Fraud Detection Agent (A2A).
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from agents.base import AgentContext, AgentResult, BaseAgent
from core.utils import inr, safe_div

NON_BUSINESS_CREDIT = re.compile(
    r"\b(self|own\s*a/?c|own\s*account|loan|od\s*a/?c|cc\s*a/?c|disburs\w*|interest|int\.?\s*cr|refund|reversal|"
    r"fd\b|fixed\s*deposit|rd\b|mutual\s*fund|sip\b|dividend|capital\s*intro\w*|proprietor|sweep)\b", re.I)

DEBIT_CATEGORIES = [
    ("emi_loan", re.compile(r"\b(emi|loan|nach|ecs|instal\w*|repay\w*)\b", re.I)),
    ("tax_statutory", re.compile(r"\b(gst|tds|income\s*tax|cbdt|advance\s*tax|challan)\b", re.I)),
    ("payroll", re.compile(r"\b(salary|salaries|wages|payroll|epf|esi|labou?r)\b", re.I)),
    ("rent_utilities", re.compile(r"\b(rent|electric\w*|bescom|msedcl|tneb|power|water|telephone|airtel|jio|internet|broadband)\b", re.I)),
    ("cash_withdrawal", re.compile(r"\b(atm|cash\s*(?:wdl|withdrawal)|chq\s*self|self\s*cheque)\b", re.I)),
    ("owner_drawings", re.compile(r"\b(self|own\s*a/?c|drawings?|owner)\b", re.I)),
]
BOUNCE = re.compile(r"\b(return|bounce|insufficient|chq\s*ret|dishonou?r|inward\s*ret)\w*\b", re.I)


def categorize_debit(desc: str) -> str:
    for cat, rx in DEBIT_CATEGORIES:
        if rx.search(desc):
            return cat
    return "purchases_operating"


def outlier_threshold(amounts: pd.Series, floor: float) -> float:
    """Amounts above this are 'unusually large' for the account: > max(4×median, Q3+3·IQR), and never below the floor."""
    if len(amounts) < 4:
        return max(floor, float(amounts.max()) * 10 if len(amounts) else floor)
    q1, q3 = np.percentile(amounts, [25, 75])
    return max(floor, 4 * float(amounts.median()), float(q3 + 3 * (q3 - q1)))


class FinancialAnalysisAgent(BaseAgent):
    key = "financial_analysis"
    name = "Financial Analysis Agent"
    model = "Statistical analysis · pandas + NumPy"
    description = "Revenue, expenses, liabilities and declared-vs-bank consistency."

    def run(self, ctx: AgentContext, **kw) -> AgentResult:
        doc = ctx.data("document_intelligence")
        cons = doc.get("consolidated", {})
        bank, gst, itr = cons.get("bank", {}), cons.get("gst", {}), cons.get("itr", {})
        app, pol = ctx.app, ctx.policy
        declared = float(app["declared_monthly_revenue"])

        if not bank.get("available"):
            ctx.trace("No readable bank statement – cannot reconcile revenue")
            return AgentResult(
                data={"available": False, "declared_monthly": declared, "findings": [
                    {"severity": "high", "text": "No bank statement transactions were available; revenue could not be verified."}]},
                summary="Insufficient data: bank statement missing or unreadable", status="insufficient_data")

        df = pd.DataFrame(bank["transactions"])
        df["date"] = pd.to_datetime(df["date"])
        df["month"] = df["date"].dt.strftime("%Y-%m")
        credits, debits = df[df.direction == "credit"].copy(), df[df.direction == "debit"].copy()
        months = sorted(df["month"].unique())
        n_months = max(1, len(months))
        ctx.trace(f"{len(df)} transactions over {n_months} month(s): {months[0]} → {months[-1]}")

        # ---- credits ------------------------------------------------------------------
        credits["non_business"] = credits["description"].apply(lambda s: bool(NON_BUSINESS_CREDIT.search(s)))
        biz = credits[~credits.non_business]
        thr_c = outlier_threshold(biz["amount"], pol["large_txn_floor"]) if len(biz) else pol["large_txn_floor"]
        biz = biz.assign(large=biz["amount"] > thr_c)
        large_credits = biz[biz.large]
        recurring = biz[~biz.large]
        gross_biz_m = biz["amount"].sum() / n_months
        recurring_m = recurring["amount"].sum() / n_months
        ctx.trace(f"Business credits: gross {inr(gross_biz_m)}/month, recurring {inr(recurring_m)}/month "
                  f"({len(large_credits)} unusually large credit(s) set aside)")

        # ---- debits -------------------------------------------------------------------
        debits["category"] = debits["description"].apply(categorize_debit)
        thr_d = outlier_threshold(debits[~debits.category.isin(["emi_loan", "owner_drawings"])]["amount"], pol["large_txn_floor"]) \
            if len(debits) else pol["large_txn_floor"]
        debits["large"] = (debits["amount"] > thr_d) & (~debits.category.isin(["emi_loan", "tax_statutory", "payroll"]))
        operating = debits[(~debits.category.isin(["emi_loan", "owner_drawings"])) & (~debits.large)]
        operating_m = operating["amount"].sum() / n_months
        emi_detected_m = debits[debits.category == "emi_loan"]["amount"].sum() / n_months
        expenses = {c: round(debits[debits.category == c]["amount"].sum() / n_months, 2)
                    for c in sorted(debits.category.unique())}
        large_debits = debits[debits.large]

        # ---- monthly series -----------------------------------------------------------
        series = []
        for m in months:
            g = biz[biz.month == m]["amount"].sum()
            r = recurring[recurring.month == m]["amount"].sum()
            o = operating[operating.month == m]["amount"].sum()
            series.append({"month": m, "gross_credits": round(g, 2), "recurring_credits": round(r, 2),
                           "operating_outflow": round(o, 2), "net": round(r - o, 2)})
        rec_series = np.array([s["recurring_credits"] for s in series], dtype=float)
        cv = float(rec_series.std() / rec_series.mean()) if rec_series.mean() else 0.0
        slope = float(np.polyfit(range(len(rec_series)), rec_series, 1)[0]) if len(rec_series) >= 3 else 0.0

        # ---- balances / bounces -------------------------------------------------------
        avg_bal, min_bal = float(df["balance"].mean()), float(df["balance"].min())
        bounces = int(df["description"].apply(lambda s: bool(BOUNCE.search(s))).sum())

        # ---- reconciliation -----------------------------------------------------------
        gst_m = None
        if gst.get("available") and gst.get("monthly_turnover") and len(gst["monthly_turnover"]) >= 3:
            gst_m = sum(gst["monthly_turnover"].values()) / len(gst["monthly_turnover"])
        elif gst.get("available") and gst.get("annual_turnover"):
            gst_m = gst["annual_turnover"] / 12
        itr_m = (itr.get("turnover") / 12) if itr.get("available") and itr.get("turnover") else None

        def gap(a, b):
            return None if (a is None or b is None or not a) else round((a - b) / a, 4)

        var_bank = gap(declared, recurring_m)
        var_gst = gap(declared, gst_m)
        var_gst_bank = gap(gst_m, recurring_m)
        mismatch = var_bank is not None and var_bank > pol["revenue_variance_flag"]

        findings: list[dict] = []
        if mismatch:
            findings.append({"severity": "high",
                             "text": f"Declared revenue {inr(declared)}/month vs bank-evidenced recurring credits {inr(recurring_m)}/month "
                                     f"– a {var_bank:.0%} shortfall (policy trigger {pol['revenue_variance_flag']:.0%})."})
        elif var_bank is not None:
            findings.append({"severity": "ok", "text": f"Declared revenue is within {abs(var_bank):.0%} of bank-evidenced credits."})
        if gst_m is not None and var_gst is not None and abs(var_gst) > pol["revenue_variance_flag"]:
            findings.append({"severity": "medium", "text": f"GST turnover averages {inr(gst_m)}/month vs declared {inr(declared)} ({var_gst:+.0%} gap)."})
        if gst_m is not None and var_gst_bank is not None and var_gst_bank > pol["revenue_variance_flag"]:
            findings.append({"severity": "medium", "text": f"GST-reported turnover exceeds bank credits by {var_gst_bank:.0%} – sales may be settled in cash or via another account."})
        if itr_m is not None and abs(gap(declared, itr_m) or 0) > 0.30:
            findings.append({"severity": "low", "text": f"ITR turnover implies {inr(itr_m)}/month (prior year) vs declared {inr(declared)}."})
        if len(large_credits):
            findings.append({"severity": "high", "text": f"{len(large_credits)} unusually large business credit(s) totalling {inr(large_credits['amount'].sum())} "
                                                         f"were excluded from recurring revenue pending investigation."})
        if cv > 0.35:
            findings.append({"severity": "medium", "text": f"Recurring credits are volatile (coefficient of variation {cv:.2f})."})
        if bounces:
            findings.append({"severity": "medium", "text": f"{bounces} returned/bounced instrument(s) found in the statement."})
        if min_bal < 0:
            findings.append({"severity": "medium", "text": f"Account went overdrawn (minimum balance {inr(min_bal)})."})
        if not bank["integrity"]["ok"]:
            findings.append({"severity": "high", "text": f"Statement integrity: running balance breaks at {len(bank['integrity']['mismatches'])} row(s) – possible alteration or OCR error."})
        if app.get("existing_emi") and abs(emi_detected_m - float(app["existing_emi"])) > 0.25 * float(app["existing_emi"]):
            findings.append({"severity": "low", "text": f"Declared existing EMI {inr(app['existing_emi'])} differs from EMI-like debits seen in the statement ({inr(emi_detected_m)}/month)."})

        large_ids = list(large_credits.index.map(lambda i: bank["transactions"][i]["id"]))
        data = {
            "available": True, "months": n_months, "period": [months[0], months[-1]],
            "declared_monthly": declared,
            "bank": {"gross_business_credits_monthly": round(gross_biz_m, 2),
                     "recurring_credits_monthly": round(recurring_m, 2),
                     "non_business_credits_monthly": round(credits[credits.non_business]["amount"].sum() / n_months, 2),
                     "large_credits_total": round(float(large_credits["amount"].sum()), 2),
                     "large_credit_ids": large_ids,
                     "large_debits_total": round(float(large_debits["amount"].sum()), 2),
                     "large_debit_ids": [bank["transactions"][i]["id"] for i in large_debits.index]},
            "gst": {"monthly_turnover": round(gst_m, 2) if gst_m else None, "months": gst.get("months_covered"), "gstin": gst.get("gstin")},
            "itr": {"turnover": itr.get("turnover"), "monthly_equiv": round(itr_m, 2) if itr_m else None, "assessment_year": itr.get("assessment_year")},
            "variance": {"declared_vs_bank": var_bank, "declared_vs_gst": var_gst, "gst_vs_bank": var_gst_bank},
            "mismatch": bool(mismatch),
            "monthly": series, "expenses": expenses,
            "operating_outflow_monthly": round(operating_m, 2), "emi_detected_monthly": round(emi_detected_m, 2),
            "avg_balance": round(avg_bal, 2), "min_balance": round(min_bal, 2), "bounces": bounces,
            "revenue_cv": round(cv, 3), "revenue_trend_per_month": round(slope, 2),
            "statement_integrity_ok": bank["integrity"]["ok"], "findings": findings,
        }
        evidence = [{"ref": f"{t['id']}", "doc": t["source"], "note": f"{t['date']} {t['direction']} {inr(t['amount'])} – {t['description']}"}
                    for t in (bank["transactions"][i] for i in large_credits.index)]
        requests = []
        if mismatch:
            requests.append({
                "to": "fraud_detection",
                "subject": "Investigate revenue mismatch",
                "payload": {
                    "reason": "declared_vs_bank_revenue_mismatch", "declared_monthly": declared,
                    "bank_recurring_monthly": round(recurring_m, 2), "bank_gross_monthly": round(gross_biz_m, 2),
                    "gap_pct": var_bank, "months": n_months,
                    "focus_transaction_ids": large_ids,
                },
            })
            ctx.trace(f"Revenue mismatch detected ({var_bank:.0%}) → requesting fraud investigation via Orchestrator")
        summary = (f"Declared {inr(declared)} vs bank {inr(recurring_m)}/month"
                   + (f" · MISMATCH {var_bank:.0%}" if mismatch else " · consistent")
                   + f" · avg balance {inr(avg_bal)}")
        return AgentResult(data=data, summary=summary, requests=requests, evidence=evidence,
                           status="ok")
