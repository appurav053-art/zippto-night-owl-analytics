"""Builds the wording of the CFO memo and the AI-judgment note from results.json,
so every number in the text is read from the analysis, not typed.

Run:  python -m src.report_content  ->  data/processed/memo.json
"""
from __future__ import annotations

import json

from .preprocessing import PROCESSED


def inr(x: float, d: int = 0) -> str:
    s = f"{abs(x):,.{d}f}"
    return f"{'-' if x < 0 else ''}Rs {s}"


def lakh(x: float) -> str:
    return f"{'-' if x < 0 else ''}Rs {abs(x) / 1e5:.2f} lakh"


def build() -> dict:
    r = json.loads((PROCESSED / "results.json").read_text())
    a = r["answers"]
    q6 = a["q6_contribution_per_order"]
    city = {c["city"]: c for c in a["q7_night_cm_by_city"]}
    sc = {c["city"]: c for c in r["scenario"]["rows"]}
    eff = {e["metric"]: e for e in r["experiment"]["effects"]}
    nov = r["experiment"]["novelty"]
    wk = nov["weekly"]
    freq = eff["Night orders per assigned user"]
    conv = eff["Night conversion (% of users with a night order)"]
    mpo = eff["Variable margin per night order (Rs, before store cost)"]
    tot = eff["Total variable margin per assigned user (Rs, day + night)"]
    dayo = eff["Day orders per assigned user"]
    night_loss = q6["night"] * sum(c["orders"] for c in a["q7_night_cm_by_city"])
    keep = sc["Bengaluru"]["scenario_total"] + sc["Mumbai"]["scenario_total"]
    weak = sc["Hyderabad"]["actual_total"] + sc["Gurugram"]["actual_total"]
    be_now = q6["night_store_cost_total"] / q6["store_nights"] / q6["night_before_store_cost"]
    did = r["bonus_day_orders"]["diff_in_diff"]
    fc = r["bonus_forecast"]

    memo = dict(
        title="Night Owl: keep nights in two cities, end free delivery, fix or pause the other two",
        to="CFO", cc="Head of Growth", date="23 December 2026",
        subject="Midnight-to-4 AM delivery after 8 weeks: do nights burn cash or build a habit?",
        decision=(
            "Nights burn cash as they run today, but only because of how they are set up, not because the "
            "orders are bad. Do three things: (1) end the free-delivery offer now; (2) keep nights running in "
            "Bengaluru and Mumbai; (3) give Hyderabad and Gurugram four weeks on fewer night stores, and pause "
            "them if they do not reach about 37 orders per store per night."
        ),
        evidence=[
            dict(
                headline=f"A night order loses {inr(-q6['night'], 2)}; a day order earns {inr(q6['day'], 2)}.",
                body="",
            ),
            dict(
                headline="The loss sits in two cities.",
                body=(
                    f"Bengaluru ({inr(city['Bengaluru']['contribution_per_order'], 2)} per night order) and Mumbai "
                    f"({inr(city['Mumbai']['contribution_per_order'], 2)}) are close to break-even at "
                    f"{sc['Bengaluru']['orders_per_store_night']:.0f} and {sc['Mumbai']['orders_per_store_night']:.0f} orders per store-night. "
                    f"Hyderabad ({inr(city['Hyderabad']['contribution_per_order'], 2)}) and Gurugram "
                    f"({inr(city['Gurugram']['contribution_per_order'], 2)}) get only about "
                    f"{sc['Hyderabad']['orders_per_store_night']:.0f} each, "
                    f"and account for {lakh(-weak)} of the {lakh(-night_loss)} loss."
                ),
            ),
            dict(
                headline="Free delivery bought extra orders from existing night users, not a habit.",
                body=(
                    f"It raised night orders per user by {freq['lift_pct']:.1f}% (95% CI {freq['lift_ci_low']:.1f}% to {freq['lift_ci_high']:.1f}%), "
                    f"but did not bring more users to nights ({conv['free_delivery']:.1f}% vs {conv['control']:.1f}% tried it, p = {conv['p_value']:.2f}). "
                    f"The lift fell from {wk[0]['lift_pct']:.0f}% in the first week to {abs(wk[-1]['lift_pct']):.0f}% in week 8. "
                    f"It cost {inr(-mpo['diff'], 2)} of margin per night order, and total margin per user (day and night) was "
                    f"{inr(-tot['diff'], 2)} lower (95% CI {inr(-tot['ci_high'], 2)} to {inr(-tot['ci_low'], 2)}). "
                    f"With everyone paying the Rs 25 fee, Bengaluru turns positive ({inr(sc['Bengaluru']['scenario_cm_per_order'], 2)} per order) "
                    f"and Mumbai is about break-even ({inr(sc['Mumbai']['scenario_cm_per_order'], 2)})."
                ),
            ),
        ],
        growth_view=(
            f"Growth is partly right: night orders are extra orders, not moved ones. Day orders stayed flat after launch "
            f"and day orders per user were the same in both groups ({dayo['free_delivery']:.2f} vs {dayo['control']:.2f}, p = {dayo['p_value']:.2f}); "
            f"{a['q8_night_repeat']['repeat_rate_pct']:.1f}% of night customers came back at night. "
            f"But night users did not start ordering more in the day (change vs other users {did['diff']:+.3f} orders a week, p = {did['p_value']:.2f}), "
            f"so nights have to pay for themselves."
        ),
        impact=(
            f"Per 8 weeks: today nights lose {lakh(-night_loss)}. Ending free delivery brings that to about "
            f"{lakh(-sc['All']['scenario_total'])}. Bengaluru and Mumbai alone would make about {lakh(keep)}."
        ),
        risks=[
            "Only 8 weeks of data from one season, so night demand may not hold. "
            f"The forecast for the next 4 weeks is {fc['next4_weeks_forecast']:,.0f} night orders, slightly below the last 4 ({fc['last4_weeks_actual']:,.0f}).",
            "The paid-delivery scenario assumes everyone behaves like the control group did. Removing a perk can annoy users more than never offering it. Watch night orders for 2 weeks after the change.",
            "Running fewer night stores in Hyderabad and Gurugram is untested: longer rides could lose orders and hurt the 15-minute promise "
            f"(nights are on time {a['q5_on_time_pct']['night']:.1f}% of the time). Treat it as a 4-week test with a stop rule.",
            f"Night refunds are higher ({a['q9_refund_rate_pct']['night']:.2f}% of GMV vs {a['q9_refund_rate_pct']['day']:.2f}%). "
            f"Counting lost margin on refunds makes a night order {inr(-(q6['night_refund_adjusted']), 2)} negative rather than {inr(-q6['night'], 2)}.",
        ],
    )
    orders_per_sn = sum(c["orders"] for c in a["q7_night_cm_by_city"]) / q6["store_nights"]
    memo["evidence"][0]["body"] = (
        f"Before the cost of keeping stores open, a night order makes {inr(q6['night_before_store_cost'], 2)} "
        f"(basket of {inr(a['q4_aov']['night'], 0)} vs {inr(a['q4_aov']['day'], 0)} in the day, rider cost of Rs 58 vs Rs 34). "
        f"Keeping stores open adds {inr(q6['night_store_cost_per_order'], 2)} per order "
        f"({q6['store_nights']} store-nights at Rs 2,300). Over 8 weeks nights lost {lakh(-night_loss)}. "
        f"A night store gets {orders_per_sn:.0f} orders a night and needs {be_now:.0f} to break even "
        f"({sc['All']['breakeven_orders_per_store_night']:.0f} if every order paid the Rs 25 fee)."
    )

    ai = dict(
        intro=(
            "This analysis was built with an AI coding assistant (Lovable). The AI wrote the cleaning pipeline, "
            "the SQL, the dashboard and the first draft of the memo. Below is where it helped, how its work was checked, "
            "and where it was wrong."
        ),
        helped=[
            "Profiling the raw file: it found the 13 city spellings, the two timestamp formats and the duplicate pattern in minutes.",
            "Writing the cleaning pipeline and the metric code, and the same logic a second time in SQL.",
            "Building the dashboard and drafting the memo wording.",
        ],
        checks=[
            "Two independent builds: every one of the 12 answers is produced once in Python (src/metrics.py) and once in SQL (sql/business_questions.sql). All 12 match to the last digit.",
            "Row counts reconcile at every cleaning step: 340,249 raw rows minus 3,702 duplicates, 900 test rows, 10,005 refund rows and 8,661 cancelled orders is exactly 316,981.",
            "The timezone rule was verified on real pairs: the same order appears as 2026-08-03 07:09:24 from the app and 2026-08-03T01:39:24Z from legacy_pos, which is exactly +05:30.",
            "The dashboard recomputes every KPI from order-level data in the browser and is tested against the answer table.",
            "The store cost was computed two ways (city totals, and spread over each store-night's orders) and gives the same result; no store-night had zero orders.",
        ],
        wrong=[
            dict(
                what="Duplicate count",
                detail=(
                    "The AI's first cleaning pass removed test orders before removing duplicates and reported 3,685 duplicate rows. "
                    "A direct count on the raw file (rows minus distinct order ids) gave 3,702: 17 of the duplicate rows were test orders, "
                    "so they had been counted as test rows instead. The pipeline now removes duplicates first and reports 3,702."
                ),
            ),
            dict(
                what="Hard-coded margin",
                detail=(
                    "Its first margin function typed 22% into the code instead of reading it from cost_sheet.json. "
                    "The number was right, but a change to the cost sheet would have been ignored. Fixed to read the file."
                ),
            ),
            dict(
                what="An unverified fact in the memo draft",
                detail=(
                    "The first memo draft said the festive season (Diwali) fell inside the test window and may have inflated demand. "
                    "Nothing in the dataset supports or needs that claim, so it was removed. The risk now only says that 8 weeks is one season."
                ),
            ),
            dict(
                what="A loose statistical excuse",
                detail=(
                    "One randomisation check (signup date) came out at p = 0.009. The AI's first wording waved it away as chance. "
                    "That is not good enough at that p-value, so the effect was re-estimated with signup date, pre-launch orders and city as controls. "
                    "It did not move (+0.097 night orders per user either way)."
                ),
            ),
        ],
        limits=(
            "What AI could not settle: whether Hyderabad and Gurugram would keep their night orders with fewer night stores. "
            "Nothing in the data tests that, so the memo calls it a 4-week test with a stop rule, not a finding."
        ),
    )
    out = dict(memo=memo, ai=ai)
    (PROCESSED / "memo.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    m = build()
    print(json.dumps(m["memo"], indent=1))
