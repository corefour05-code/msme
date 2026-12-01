"""Agent 3 – Fraud Detection Agent.

Model / tooling : scikit-learn IsolationForest (unsupervised anomaly detection) + explainable
                  rule engine (pass-through, round-tripping, structuring, round-sum, bounces).
Principle       : it FLAGS transactions for human investigation. It never declares fraud and never
                  rejects an application; a large transaction on its own is not proof of anything.
Entry points    : run(ctx, request=None)
                    request given  -> targeted investigation (A2A task from the Financial agent)
                    request absent -> routine screening of the whole statement
"""
from __future__ import annotations

import re
from datetime import timedelta

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from agents.base import AgentContext, AgentResult, BaseAgent
from agents.financial_analysis_agent import BOUNCE, NON_BUSINESS_CREDIT, outlier_threshold
from core.utils import inr

_PREFIX = {"UPI", "NEFT", "IMPS", "RTGS", "CR", "DR", "CHQ", "BY", "TO", "TRF", "TRANSFER", "CLG", "DEP", "DEPOSIT",
           "REF", "NO", "PAYMENT", "PYMT", "FROM", "INWARD", "OUTWARD", "CASH", "ATM", "POS"}
_SEV = {"low": 1, "medium": 2, "high": 3}
_NAME = {1: "low", 2: "medium", 3: "high"}


def counterparty(desc: str) -> str:
    toks = [t for t in re.split(r"[^A-Za-z0-9&]+", desc.upper()) if t]
    toks = [t for t in toks if t not in _PREFIX and not re.search(r"\d{4,}", t)]
    return " ".join(toks[:3]) or "UNKNOWN"


class FraudDetectionAgent(BaseAgent):
    key = "fraud_detection"
    name = "Fraud Detection Agent"
    model = "Anomaly detection · Isolation Forest (scikit-learn)"
    description = "Transaction monitoring: highlights abnormal transactions for human investigation."

    N_ESTIMATORS = 300

    def run(self, ctx: AgentContext, request: dict | None = None, **kw) -> AgentResult:
        pol = ctx.policy
        bank = ctx.data("document_intelligence").get("consolidated", {}).get("bank", {})
        if not bank.get("available") or not bank.get("transactions"):
            return AgentResult(data={"available": False, "flagged": [], "monitor": [],
                                     "counts": {"total": 0, "flagged": 0, "high": 0, "medium": 0}},
                               summary="Insufficient data: no transactions to screen", status="insufficient_data")
        mode = "targeted_investigation" if request else "routine_screening"
        ctx.trace("Targeted investigation requested by Financial Analysis Agent" if request else "Routine transaction screening")

        df = pd.DataFrame(bank["transactions"])
        df["date"] = pd.to_datetime(df["date"])
        df["cp"] = df["description"].apply(counterparty)
        n = len(df)
        is_credit = (df.direction == "credit")

        # ---------------- feature engineering for Isolation Forest ----------------
        med_c = df.loc[is_credit, "amount"].median() if is_credit.any() else 1.0
        med_d = df.loc[~is_credit, "amount"].median() if (~is_credit).any() else 1.0
        df["rel_amount"] = np.where(is_credit, df["amount"] / (med_c or 1), df["amount"] / (med_d or 1))
        df["round_flag"] = ((df["amount"] % 50_000 == 0) & (df["amount"] >= 50_000)).astype(int)
        df["gap_days"] = df["date"].diff().dt.days.fillna(0)
        cp_counts = df["cp"].map(df["cp"].value_counts())
        df["cp_freq"] = cp_counts / n
        med_bal = float(df["balance"].median()) or 1.0
        X = np.column_stack([
            np.log1p(df["amount"]), is_credit.astype(int), np.log1p(df["rel_amount"]),
            df["date"].dt.day / 31.0, df["round_flag"], np.log1p(df["gap_days"]),
            df["cp_freq"], df["balance"] / med_bal,
        ])
        trained = n >= 20
        if trained:
            iso = IsolationForest(n_estimators=self.N_ESTIMATORS, contamination="auto", random_state=42)
            iso.fit(X)
            raw = -iso.score_samples(X)                       # higher = more anomalous
            df["if_score"] = (raw - raw.min()) / ((raw.max() - raw.min()) or 1)
            df["if_flag"] = iso.predict(X) == -1
            ctx.trace(f"Isolation Forest fitted on {n} transactions × {X.shape[1]} features; "
                      f"{int(df['if_flag'].sum())} statistical outlier(s)")
        else:
            df["if_score"], df["if_flag"] = 0.0, False
            ctx.trace(f"Only {n} transactions – too few to train Isolation Forest; rule engine only")

        la = np.log1p(df["amount"])
        mad = float(np.median(np.abs(la - la.median()))) or 1e-6
        df["robust_z"] = 0.6745 * (la - la.median()) / mad

        # ---------------- explainable rules ----------------
        reasons: dict[int, list[tuple[int, str]]] = {i: [] for i in df.index}
        floor = pol["large_txn_floor"]

        def add(i, sev, text):
            reasons[i].append((_SEV[sev], text))

        biz_credit = df[is_credit & ~df["description"].apply(lambda s: bool(NON_BUSINESS_CREDIT.search(s)))]
        thr = outlier_threshold(biz_credit["amount"], floor) if len(biz_credit) else floor
        for i in df.index:
            r = df.loc[i]
            if r.direction == "credit" and r.amount > thr and i in biz_credit.index:
                add(i, "medium", f"Credit of {inr(r.amount)} is far above this account's normal credit size (typical ≤ {inr(thr)})")
            if r.round_flag and r.amount >= floor:
                add(i, "low", f"Round-sum amount {inr(r.amount)}")
            if BOUNCE.search(r.description):
                add(i, "medium" if r.direction == "debit" else "low", "Returned / bounced instrument")

        # pass-through: big credit mostly withdrawn within 3 days (mark only the debits that carry the money out)
        for i in df.index[is_credit]:
            r = df.loc[i]
            if r.amount < floor or i not in biz_credit.index:
                continue
            window = df[(~is_credit) & (df["date"] >= r.date) & (df["date"] <= r.date + timedelta(days=3)) & (df.index > i)]
            window = window.sort_values("amount", ascending=False)
            need, acc, used = 0.9 * r.amount, 0.0, []
            for j, row in window.iterrows():
                acc += row.amount
                used.append(j)
                if acc >= need:
                    break
            if acc >= need:
                add(i, "high", f"Pass-through: {inr(acc)} ({acc / r.amount:.0%} of this credit) left the account within 3 days in {len(used)} debit(s)")
                for j in used:
                    add(j, "medium", f"Debit carries out the {inr(r.amount)} credited on {r.date:%d-%b-%Y} (pass-through)")

        # round-tripping with the same counterparty
        for cp, g in df.groupby("cp"):
            if cp == "UNKNOWN" or len(g) < 2:
                continue
            cr_, dr_ = g[g.direction == "credit"], g[g.direction == "debit"]
            for i, c in cr_.iterrows():
                if c.amount < floor:
                    continue
                m = dr_[(abs(dr_["amount"] - c.amount) <= 0.1 * c.amount) & ((dr_["date"] - c.date).abs() <= timedelta(days=7))]
                if len(m):
                    add(i, "high", f"Possible round-trip: similar amount sent back to the same counterparty ({cp.title()}) within 7 days")
                    for j in m.index:
                        add(j, "medium", f"Possible round-trip with {cp.title()}")

        # structuring: repeated cash credits just under the reporting band
        lo, hi = pol["cash_structuring_band"]
        cash = df[is_credit & df["description"].str.contains(r"\bcash\b", case=False) & df["amount"].between(lo, hi)]
        if len(cash) >= 3:
            for i in cash.index:
                add(i, "medium", f"Repeated cash deposits between {inr(lo)}–{inr(hi)} (possible structuring)")

        # statistical corroboration
        for i in df.index:
            if df.at[i, "if_flag"] and df.at[i, "robust_z"] > 2.5:
                add(i, "medium", f"Isolation Forest anomaly (score {df.at[i, 'if_score']:.2f}) with amount {df.at[i, 'robust_z']:.1f}σ above typical")

        flagged, monitor = [], []
        for i, r in df.iterrows():
            rs = reasons[i]
            sev = max((s for s, _ in rs), default=0)
            is_flag = sev >= 2
            monitor.append({"txn_id": r["id"], "date": r["date"].strftime("%Y-%m-%d"), "description": r["description"],
                            "amount": float(r["amount"]), "direction": r["direction"],
                            "flag": _NAME.get(sev, "normal") if is_flag else "normal",
                            "score": round(float(r["if_score"]), 3)})
            if is_flag:
                flagged.append({"txn_id": r["id"], "date": r["date"].strftime("%Y-%m-%d"), "description": r["description"],
                                "amount": float(r["amount"]), "direction": r["direction"], "severity": _NAME[sev],
                                "anomaly_score": round(float(r["if_score"]), 3),
                                "reasons": [t for _, t in sorted(rs, key=lambda x: -x[0])]})
        flagged.sort(key=lambda f: (-_SEV[f["severity"]], -f["amount"]))
        high = sum(1 for f in flagged if f["severity"] == "high")
        medium = sum(1 for f in flagged if f["severity"] == "medium")
        flagged_credits = [f for f in flagged if f["direction"] == "credit"]
        excluded_credit_ids = [f["txn_id"] for f in flagged_credits]
        excluded_debit_ids = [f["txn_id"] for f in flagged if f["direction"] == "debit"]
        amount_under_review = float(sum(f["amount"] for f in flagged_credits))

        # ---------------- gap analysis for the targeted investigation ----------------
        gap_analysis = None
        if request:
            p = request["payload"]
            months = max(1, int(p.get("months") or 1))
            declared = p["declared_monthly"]
            rec_m = p["bank_recurring_monthly"]
            incl_m = rec_m + amount_under_review / months
            gap_analysis = {
                "declared_monthly": declared, "bank_recurring_monthly": rec_m,
                "flagged_credit_total": amount_under_review,
                "monthly_if_flagged_credits_included": round(incl_m, 2),
                "gap_closed_if_included": incl_m >= declared * 0.9,
                "residual_gap_pct_if_included": round((declared - incl_m) / declared, 4) if declared else None,
                "statement": (
                    f"Flagged credits total {inr(amount_under_review)}. Even if all of them were genuine sales, average monthly credits "
                    f"would be {inr(incl_m)} vs declared {inr(declared)}"
                    + (" – the gap would be explained, so the flagged items determine whether declared revenue is credible."
                       if incl_m >= declared * 0.9 else " – the declared figure would still not be fully supported by the bank statement.")),
            }
            ctx.trace(gap_analysis["statement"])

        integ = bank.get("integrity", {})
        notes = []
        if not integ.get("ok", True):
            notes.append(f"Running-balance continuity breaks at {len(integ['mismatches'])} row(s) – verify the statement with the bank.")
        evidence = [{"ref": f["txn_id"], "doc": next((t["source"] for t in bank["transactions"] if t["id"] == f["txn_id"]), ""),
                     "note": f"{f['date']} {f['direction']} {inr(f['amount'])} – {f['reasons'][0]}"} for f in flagged[:10]]
        summary = (f"{len(flagged)} of {n} transactions flagged for investigation ({high} high, {medium} medium)"
                   + (f" · {inr(amount_under_review)} of credits under review" if amount_under_review else "")
                   + " · not a fraud determination")
        ctx.trace(summary)
        data = {
            "available": True, "mode": mode,
            "model": {"name": "IsolationForest", "n_estimators": self.N_ESTIMATORS, "contamination": "auto",
                      "n_transactions": n, "n_features": int(X.shape[1]), "trained": trained},
            "counts": {"total": n, "flagged": len(flagged), "high": high, "medium": medium},
            "flagged": flagged, "monitor": monitor[:300],
            "excluded_credit_ids": excluded_credit_ids, "excluded_debit_ids": excluded_debit_ids,
            "amount_under_review": amount_under_review, "gap_analysis": gap_analysis, "notes": notes,
            "disclaimer": "Flags are statistical/rule indicators that need human review. They are not a finding of fraud.",
        }
        return AgentResult(data=data, summary=summary, evidence=evidence)
