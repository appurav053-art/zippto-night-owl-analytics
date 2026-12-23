"""Builds the two PDFs in reports/ from data/processed/results.json and memo.json.

    reports/CFO_memo.pdf         one page: decision, 3 pieces of evidence, risks
    reports/analysis_report.pdf  full report: data quality, the 12 answers with queries,
                                 unit economics, experiment readout, bonus, CFO memo, AI judgment

Run:  python -m src.reports
"""
from __future__ import annotations

import io
import json
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, Preformatted,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

from .preprocessing import PROCESSED

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"

INK = colors.HexColor("#171a33")
MUTED = colors.HexColor("#5b6078")
NIGHT = colors.HexColor("#6b4fe0")
GOLD = colors.HexColor("#b7791f")
RED = colors.HexColor("#c0392b")
GREEN = colors.HexColor("#1e8e5a")
LINE = colors.HexColor("#d9dbe7")
SOFT = colors.HexColor("#f4f4fa")

S = dict(
    title=ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=INK, spaceAfter=4),
    h1=ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=INK, spaceBefore=4, spaceAfter=6),
    h2=ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=NIGHT, spaceBefore=8, spaceAfter=3),
    eyebrow=ParagraphStyle("eyebrow", fontName="Helvetica-Bold", fontSize=8, leading=10, textColor=GOLD, spaceAfter=2),
    body=ParagraphStyle("body", fontName="Helvetica", fontSize=9.5, leading=13.5, textColor=INK, alignment=TA_LEFT, spaceAfter=5),
    small=ParagraphStyle("small", fontName="Helvetica", fontSize=8, leading=11, textColor=MUTED, spaceAfter=4),
    cell=ParagraphStyle("cell", fontName="Helvetica", fontSize=8.5, leading=11, textColor=INK),
    cellb=ParagraphStyle("cellb", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=INK),
    code=ParagraphStyle("code", fontName="Courier", fontSize=6.1, leading=7.8, textColor=colors.HexColor("#2b2f4a"), backColor=SOFT,
                        borderPadding=(4, 4, 4, 4), leftIndent=4, spaceBefore=3, spaceAfter=8),
    big=ParagraphStyle("big", fontName="Helvetica-Bold", fontSize=12, leading=15, textColor=NIGHT, spaceAfter=3),
)
MEMO = dict(
    title=ParagraphStyle("mt", fontName="Helvetica-Bold", fontSize=15, leading=18, textColor=INK, spaceAfter=3),
    meta=ParagraphStyle("mm", fontName="Helvetica", fontSize=8.5, leading=11, textColor=MUTED, spaceAfter=6),
    h=ParagraphStyle("mh", fontName="Helvetica-Bold", fontSize=9, leading=11, textColor=NIGHT, spaceBefore=7, spaceAfter=3),
    body=ParagraphStyle("mb", fontName="Helvetica", fontSize=9, leading=12.2, textColor=INK, spaceAfter=4),
    lead=ParagraphStyle("ml", fontName="Helvetica-Bold", fontSize=10, leading=13.5, textColor=INK, spaceAfter=4),
)


def rs(x: float, d: int = 2) -> str:
    return f"{'-' if x < 0 else ''}Rs {abs(x):,.{d}f}"


def P(text, style="body"):
    return Paragraph(text, S[style])


def table(rows, widths=None, header=True, align_right_from=1, zebra=True, bold_last=False):
    data = [[c if not isinstance(c, str) else Paragraph(c, S["cellb"] if (header and i == 0) or (bold_last and i == len(rows) - 1) else S["cell"])
             for c in r] for i, r in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    st = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
          ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
          ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
    if header:
        st += [("BACKGROUND", (0, 0), (-1, 0), SOFT), ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK)]
    if bold_last:
        st += [("BACKGROUND", (0, -1), (-1, -1), SOFT)]
    t.setStyle(TableStyle(st))
    return t


def fig_image(fig, width_mm=170):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    w, h = fig.get_size_inches()
    return Image(buf, width=width_mm * mm, height=width_mm * mm * h / w)


def _style_ax(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(axis="y", alpha=.25)
    ax.tick_params(labelsize=8)


def chart_waterfall(r):
    ue = {("night" if x["is_night"] else "day"): x for x in r["unit_economics"]["night_vs_day"]}
    fig, axes = plt.subplots(1, 2, figsize=(9, 2.9), sharey=True)
    for ax, p, c in zip(axes, ["night", "day"], ["#6b4fe0", "#e0a526"]):
        x = ue[p]
        vals = [x["goods_margin_per_order"], x["delivery_fee_per_order"], -x["rider_cost_per_order"], -x["packaging_per_order"], -x["store_cost_per_order"]]
        labels = ["Goods\nmargin 22%", "Delivery\nfee", "Rider", "Packaging", "Night\nstore cost"]
        cum = [0]
        for v in vals:
            cum.append(cum[-1] + v)
        ax.bar(labels, vals, bottom=cum[:-1], color=[c if v > 0 else "#c0392b" for v in vals])
        ax.bar(["Contribution"], [cum[-1]], color="#1e8e5a" if cum[-1] > 0 else "#c0392b")
        ax.axhline(0, color="k", lw=.8)
        ax.set_title(f"{p.title()} order: Rs {cum[-1]:.2f}", fontsize=10, fontweight="bold")
        _style_ax(ax)
        ax.tick_params(axis="x", labelsize=7)
    axes[0].set_ylabel("Rs per order", fontsize=8)
    fig.tight_layout()
    return fig


def chart_city(r):
    rows = r["answers"]["q7_night_cm_by_city"]
    fig, ax = plt.subplots(figsize=(9, 2.2))
    ax.barh([x["city"] for x in rows][::-1], [x["contribution_per_order"] for x in rows][::-1],
            color=["#e0a526" if x["contribution_per_order"] > -20 else "#c0392b" for x in rows][::-1])
    for i, x in enumerate(rows[::-1]):
        ax.text(x["contribution_per_order"] - 1, i, f"Rs {x['contribution_per_order']:.2f}", va="center", ha="right", fontsize=8)
    ax.axvline(0, color="k", lw=.8)
    ax.set_xlim(-68, 5)
    ax.set_xlabel("Contribution margin per night order (Rs)", fontsize=8)
    _style_ax(ax)
    fig.tight_layout()
    return fig


def chart_novelty(r):
    wk = r["experiment"]["novelty"]["weekly"]
    x = [w["weeks_since_launch"] for w in wk]
    y = [w["lift_pct"] for w in wk]
    fig, ax = plt.subplots(figsize=(9, 2.0))
    ax.errorbar(x, y, yerr=[[w["lift_pct"] - w["lift_ci_low"] for w in wk], [w["lift_ci_high"] - w["lift_pct"] for w in wk]],
                fmt="o-", color="#6b4fe0", capsize=4, lw=2)
    ax.axhline(0, color="k", lw=.8, ls="--")
    ax.set_xlabel("Weeks since launch", fontsize=8)
    ax.set_ylabel("Lift in night orders per user (%)", fontsize=8)
    _style_ax(ax)
    fig.tight_layout()
    return fig


def chart_forecast(r):
    import pandas as pd
    f = r["bonus_forecast"]
    h = pd.DataFrame(f["history"]); fc = pd.DataFrame(f["forecast"])
    fig, ax = plt.subplots(figsize=(9, 2.6))
    ax.plot(pd.to_datetime(h["date"]), h["orders"], color="#e0a526", label="Actual")
    ax.plot(pd.to_datetime(fc["date"]), fc["forecast"], color="#6b4fe0", ls="--", label="Forecast")
    ax.fill_between(pd.to_datetime(fc["date"]), fc["low"], fc["high"], color="#6b4fe0", alpha=.18, label="95% range")
    ax.set_ylabel("Night orders per night", fontsize=8)
    ax.legend(fontsize=7, frameon=False, ncol=3)
    _style_ax(ax)
    fig.tight_layout()
    return fig


def load_queries() -> dict:
    sql = (ROOT / "sql" / "business_questions.sql").read_text()
    out = {}
    for part in re.split(r"\n(?=-- Q\d+\.)", sql):
        m = re.match(r"-- Q(\d+)\.", part)
        if m:
            out[int(m.group(1))] = part.strip()
    return out


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(MUTED)
    canvas.drawString(18 * mm, 10 * mm, "Zippto Night Owl - night = 00:00-04:00 IST - since launch = 28 Sep 2026 onward - cleaned, delivered orders")
    canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
    canvas.restoreState()


def memo_flowables(m: dict) -> list:
    out = [Paragraph("MEMO", S["eyebrow"]), Paragraph(m["title"], MEMO["title"]),
           Paragraph(f"To: {m['to']} &nbsp;|&nbsp; Cc: {m['cc']} &nbsp;|&nbsp; {m['date']} &nbsp;|&nbsp; Re: {m['subject']}", MEMO["meta"]),
           Paragraph("THE DECISION", MEMO["h"]), Paragraph(m["decision"], MEMO["lead"]), Paragraph(m["impact"], MEMO["body"]),
           Paragraph("THREE PIECES OF EVIDENCE", MEMO["h"])]
    for i, e in enumerate(m["evidence"], 1):
        out.append(Paragraph(f"<b>{i}. {e['headline']}</b> {e['body']}", MEMO["body"]))
    out += [Paragraph("WHAT GROWTH GETS RIGHT", MEMO["h"]), Paragraph(m["growth_view"], MEMO["body"]), Paragraph("RISKS", MEMO["h"])]
    for k in m["risks"]:
        out.append(Paragraph(f"&bull;&nbsp; {k}", MEMO["body"]))
    out.append(Paragraph("Margin = 22% x (GMV - discount) + delivery fee - rider cost - Rs 7 packaging - night store cost "
                         "(Rs 2,300 per night-enabled store per night). Full workings: analysis_report.pdf.", S["small"]))
    return out


def build_memo(m: dict) -> Path:
    path = REPORTS / "CFO_memo.pdf"
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title="Zippto Night Owl - CFO memo", author="Zippto Night Owl analysis")
    doc.build(memo_flowables(m), onFirstPage=footer, onLaterPages=footer)
    return path


def build_report(r: dict, mj: dict) -> Path:
    a = r["answers"]; q6 = a["q6_contribution_per_order"]; q12 = a["q12_experiment"]; ex = r["experiment"]
    queries = load_queries()
    W = A4[0] - 36 * mm
    ue0 = {("Night" if x["is_night"] else "Day"): x for x in r["unit_economics"]["night_vs_day"]}
    story: list = []

    # ---- cover / summary --------------------------------------------------
    story += [P("ANALYSIS REPORT", "eyebrow"), P("Zippto Night Owl: do night orders burn cash or build a habit?", "title"),
              P("Midnight-to-4 AM delivery in 4 cities, 8 weeks after launch. 340,249 raw order rows over 16 weeks, cleaned to 316,981 delivered orders.", "small"),
              Spacer(1, 4), P("Summary", "h1")]
    summary_extra = [Spacer(1, 8), P("Headline numbers since launch", "h2"), table([
        ["", "Night (00:00-04:00)", "Day"],
        ["Orders", f"{int(ue0['Night']['orders']):,}", f"{int(ue0['Day']['orders']):,}"],
        ["Average order value", rs(a["q4_aov"]["night"]), rs(a["q4_aov"]["day"])],
        ["Contribution margin per order", rs(q6["night"]), rs(q6["day"])],
        ["Total contribution, 8 weeks", rs(ue0["Night"]["contribution_total"], 0), rs(ue0["Day"]["contribution_total"], 0)],
        ["On-time %", f"{a['q5_on_time_pct']['night']}%", f"{a['q5_on_time_pct']['day']}%"],
        ["Refund rate", f"{a['q9_refund_rate_pct']['night']}%", f"{a['q9_refund_rate_pct']['day']}%"],
    ], widths=[70 * mm, 50 * mm, 50 * mm]), Spacer(1, 8), P("Night margin per order by city", "h2"), fig_image(chart_city(r)),
        P("Where to find things: the live dashboard recomputes every figure from order-level data; SQL is in <font face='Courier'>sql/</font>, Python in <font face='Courier'>src/</font>, and step-by-step workings in <font face='Courier'>notebooks/</font>.", "small")]
    story.append(table([
        ["Question", "Answer"],
        ["Are night orders margin-positive?", f"<b>No.</b> {rs(q6['night'])} per night order vs {rs(q6['day'])} per day order. A night order earns {rs(q6['night_before_store_cost'])} before the night store cost of {rs(q6['night_store_cost_per_order'])}."],
        ["Where is the loss?", f"Hyderabad ({rs(a['q7_night_cm_by_city'][0]['contribution_per_order'])}) and Gurugram ({rs(a['q7_night_cm_by_city'][1]['contribution_per_order'])}). Bengaluru and Mumbai are near break-even."],
        ["Did free delivery work?", f"It lifted night orders per user by {q12['lift_pct']}%, but brought no new night users, faded to zero by week 8 and lowered margin."],
        ["Do nights build a habit?", f"{a['q8_night_repeat']['repeat_rate_pct']}% of night customers reordered at night and the orders are extra, not moved from the day. But night users do not order more in the day."],
        ["Recommendation", "End free delivery. Keep nights in Bengaluru and Mumbai. Test fewer night stores in Hyderabad and Gurugram for 4 weeks, with a stop rule."],
    ], widths=[45 * mm, W - 45 * mm]))
    story += [Spacer(1, 6), P("Contents: 1. Data quality &nbsp; 2. The 12 answers with queries &nbsp; 3. Unit economics &nbsp; 4. Experiment readout &nbsp; 5. Bonus analysis &nbsp; 6. CFO memo &nbsp; 7. AI judgment", "small")]
    story += summary_extra

    # ---- 1 data quality ---------------------------------------------------
    story += [PageBreak(), P("1. Data quality", "h1"), P("Every issue, the rows affected and the fix, with row counts before and after. Produced by <font face='Courier'>src/preprocessing.py</font>; the SQL version gives the same counts.")]
    rows = [["#", "Issue", "Before", "Affected", "After", "Fix"]]
    for d in r["data_quality"]:
        rows.append([str(d["step"]), d["issue"], f"{d['rows_before']:,}", f"{d['rows_affected']:,}", f"{d['rows_after']:,}", d["fix"]])
    story.append(table(rows, widths=[6 * mm, 42 * mm, 16 * mm, 16 * mm, 16 * mm, W - 96 * mm]))
    story += [Spacer(1, 4), P("<b>Order of steps.</b> Timestamps and cities are fixed first because the same order was often exported by both systems (one IST row, one UTC row, sometimes a different city spelling); they only become identical afterwards. Duplicates are counted on the raw file. Refunds are linked to the original order so they take its city, hour and night/day bucket, not the time the refund was written (about 6 hours later)."),
              P("<b>Checks passed.</b> order_id unique; every order's city equals its store's and customer's city; no night orders before 28 September; night orders only from night-enabled stores; every refund links to a delivered order; 340,249 - 3,702 - 900 - 10,005 - 8,661 = 316,981.")]

    # ---- 2 the 12 answers --------------------------------------------------
    story += [PageBreak(), P("2. The 12 business questions", "h1"),
              P("Night = 00:00-04:00 IST. Since launch = on or after 28 September 2026, 00:00 IST. Each answer was computed in SQL (DuckDB, shown below) and again in Python; all 12 agree.")]
    n, c = q12["free_delivery"], q12["control"]
    city_rows = "; ".join(f"{x['rank']}. {x['city']} {rs(x['net_gmv'])}" for x in a["q2_net_gmv_by_city"])
    cm_rows = "; ".join(f"{x['city']} {rs(x['contribution_per_order'])}" for x in a["q7_night_cm_by_city"])
    qa = [
        (1, "Delivered orders after cleaning (all 16 weeks)", f"{a['q1_delivered_orders']:,}"),
        (2, "Net GMV (GMV minus refunds) by city since launch, ranked", city_rows),
        (3, "Share of orders since launch that are night orders", f"{a['q3_night_share_pct']}%"),
        (4, "Average order value (GMV), night and day, since launch", f"Night {rs(a['q4_aov']['night'])} | Day {rs(a['q4_aov']['day'])}"),
        (5, "On-time %, night and day, since launch", f"Night {a['q5_on_time_pct']['night']}% | Day {a['q5_on_time_pct']['day']}%  (night promise is 15 min, day is 10 min)"),
        (6, "Contribution margin per order, night and day, since launch", f"Night {rs(q6['night'])} | Day {rs(q6['day'])}  (night: {rs(q6['night_before_store_cost'])} before store cost, minus {rs(q6['night_store_cost_per_order'])} store cost; {q6['store_nights']} store-nights, {q6['store_nights_with_no_orders']} with no orders)"),
        (7, "City with the most negative contribution margin per night order", f"{a['q7_most_negative_city']}  ({cm_rows})"),
        (8, "Night repeat rate", f"{a['q8_night_repeat']['repeat_rate_pct']}%  ({a['q8_night_repeat']['with_2_plus']:,} of {a['q8_night_repeat']['night_customers']:,} night customers placed 2 or more)"),
        (9, "Refund rate (refunded GMV as % of GMV), night and day, since launch", f"Night {a['q9_refund_rate_pct']['night']}% | Day {a['q9_refund_rate_pct']['day']}%"),
        (10, "Duplicate order rows removed", f"{a['q10_duplicate_rows_removed']:,}"),
        (11, "Raw rows with timestamps stamped in UTC", f"{a['q11_utc_rows']:,}"),
        (12, "Experiment: night orders per assigned user since launch, and % lift", f"Free delivery {n['night_orders_per_user']:.4f} ({n['night_orders']:,} / {n['users']:,}) | Control {c['night_orders_per_user']:.4f} ({c['night_orders']:,} / {c['users']:,}) | Lift +{q12['lift_pct']}%"),
    ]
    story.append(P("Answer table", "h2"))
    story.append(table([["Q", "Question", "Answer"]] + [[str(i), q, f"<b>{ans}</b>"] for i, q, ans in qa], widths=[8 * mm, 62 * mm, W - 70 * mm]))
    story += [PageBreak(), P("Queries behind each answer", "h2"),
              P("Run on the tables built by <font face='Courier'>sql/data_cleaning.sql</font> (orders_clean, raw_orders, stores, experiment).", "small")]
    for i, q, ans in qa:
        story.append(KeepTogether([P(f"Q{i}. {q}", "cellb"), P(f"Answer: {ans}", "big" if len(ans) < 60 else "body"),
                                   Preformatted("\n".join(l for l in queries[i].splitlines() if not l.startswith(f"-- Q{i}.")), S["code"])]))

    # ---- 3 unit economics --------------------------------------------------
    story += [PageBreak(), P("3. Unit economics", "h1"),
              P("Net revenue = 22% x (GMV - discount) + delivery fee. Contribution = net revenue - rider cost (by IST hour) - Rs 7 packaging - night store cost (Rs 2,300 per night-enabled store per night since launch, every store-night counted)."),
              fig_image(chart_waterfall(r))]
    ue = {("Night" if x["is_night"] else "Day"): x for x in r["unit_economics"]["night_vs_day"]}
    lines = [("GMV", "gmv_per_order", 1), ("- Discount", "discount_per_order", -1), ("Goods margin (22%)", "goods_margin_per_order", 1), ("+ Delivery fee", "delivery_fee_per_order", 1),
             ("Net revenue", "net_revenue_per_order", 1), ("- Rider cost", "rider_cost_per_order", -1), ("- Packaging", "packaging_per_order", -1),
             ("Margin before store cost", "variable_cm_per_order", 1), ("- Night store cost", "store_cost_per_order", -1), ("Contribution margin", "contribution_per_order", 1)]
    story.append(table([["Per order, since launch", "Night", "Day"]] + [[l, rs(s * ue["Night"][k]), rs(s * ue["Day"][k])] for l, k, s in lines], widths=[70 * mm, 40 * mm, 40 * mm], bold_last=True))
    story += [P("By hour band and city", "h2")]
    bands = ["Night 00-04", "Morning 06-12", "Afternoon 12-17", "Evening 17-22", "Late 22-24"]
    cities = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
    bc = {(x["hour_band"], x["city"]): x["contribution_per_order"] for x in r["unit_economics"]["by_band_city"]}
    bt = {x["hour_band"]: x["contribution_per_order"] for x in r["unit_economics"]["by_hour_band"]}
    story.append(table([["Contribution per order", *cities, "All cities"]] + [[b, *[rs(bc[(b, ct)]) for ct in cities], rs(bt[b])] for b in bands],
                       widths=[40 * mm] + [26 * mm] * 5))
    story += [P("Every day band earns Rs 89 to Rs 100 per order in every city. Only the night band is negative, and how negative depends on how many orders each store gets per night."),
              fig_image(chart_city(r)), PageBreak(), P("What would fix it", "h2"),
              P("If every user paid the Rs 25 night fee (control-group behaviour scaled to all users, store cost unchanged). A projection, not an observed result.", "small")]
    sc = r["scenario"]["rows"]
    story.append(table([["City", "Orders per store-night", "Break-even", "Today / order", "Paid delivery / order", "Today, 8 wks", "Paid delivery, 8 wks"]] +
                       [[("All four cities" if x["city"] == "All" else x["city"]), f"{x['orders_per_store_night']:.1f}", f"{x['breakeven_orders_per_store_night']:.1f}",
                         rs(x["actual_cm_per_order"]), rs(x["scenario_cm_per_order"]), rs(x["actual_total"], 0), rs(x["scenario_total"], 0)] for x in sc[1:] + sc[:1]],
                       widths=[28 * mm, 24 * mm, 20 * mm, 24 * mm, 26 * mm, 26 * mm, 26 * mm], bold_last=True))
    story.append(P(f"<b>Conclusion.</b> Night orders are not margin-positive today ({rs(q6['night'])} per order; {rs(ue['Night']['contribution_total'], 0)} over 8 weeks). The order itself is profitable; volume per store is the problem. Sensitivity: deducting the lost goods margin on refunds gives {rs(q6['night_refund_adjusted'])} (night) and {rs(q6['day_refund_adjusted'])} (day)."))

    # ---- 4 experiment ------------------------------------------------------
    rnd = ex["randomisation"]
    story += [PageBreak(), P("4. Experiment readout: free night delivery vs control", "h1"),
              P("Unit of analysis: the assigned user (intention to treat), all 42,000 users. Per-user metrics use Welch's t-test with 95% confidence intervals. Ratio metrics (AOV, margin per order) use a bootstrap that resamples users, because orders from one customer are not independent."),
              P("Randomisation checks", "h2")]
    rows = [["Check", "Free delivery", "Control", "p-value"], ["Users assigned (expected 50/50)", f"{rnd['users']['free_delivery']:,}", f"{rnd['users']['control']:,}", f"{rnd['srm_p_value']:.3f}"]]
    rows += [[b["metric"], f"{b['free_delivery']:,.2f}", f"{b['control']:,.2f}", f"{b['p_value']:.3f}"] for b in rnd["balance"]]
    rows.append(["City mix (chi-square)", "-", "-", f"{rnd['city_mix_p_value']:.3f}"])
    story.append(table(rows, widths=[78 * mm, 30 * mm, 30 * mm, 24 * mm]))
    adj = ex["adjusted_night_orders_per_user"]
    story += [P(f"Balanced on size, city and pre-launch behaviour. Signup tenure differs by about 3 days (p = {rnd['balance'][2]['p_value']:.3f}, 0.03 standard deviations). Controlling for tenure, pre-launch orders and city leaves the main effect unchanged: +{adj['diff']:.3f} night orders per user (95% CI {adj['ci_low']:.3f} to {adj['ci_high']:.3f})."),
              P("Effects since launch", "h2")]
    rows = [["Metric", "Free delivery", "Control", "Difference", "95% CI", "Lift", "p"]]
    for e in ex["effects"]:
        d = 3 if e["unit"] == "orders" else 2
        rows.append([e["metric"], f"{e['free_delivery']:.{d}f}", f"{e['control']:.{d}f}", f"{e['diff']:+.{d}f}", f"{e['ci_low']:.{d}f} to {e['ci_high']:.{d}f}",
                     f"{e['lift_pct']:+.1f}%", "< 0.001" if e["p_value"] < 0.001 else f"{e['p_value']:.3f}"])
    story.append(table(rows, widths=[62 * mm, 22 * mm, 18 * mm, 20 * mm, 30 * mm, 14 * mm, 14 * mm]))
    nov = ex["novelty"]
    story += [P("<b>Reading it.</b> Free delivery did not bring more users to nights (conversion unchanged). It made existing night users order more often (+13% per buyer). Basket size did not change. Each night order earned about Rs 25 less, so night margin per user fell 31% and total margin per user was lower. Day orders were unchanged."),
              P("Novelty effect", "h2"), fig_image(chart_novelty(r)),
              P(f"The lift fell from +{nov['weekly'][0]['lift_pct']:.0f}% in week 1 to {abs(nov['weekly'][-1]['lift_pct']):.0f}% in week 8: {nov['lift_slope_pp_per_week']:.1f} points per week (95% CI {nov['slope_ci'][0]:.1f} to {nov['slope_ci'][1]:.1f}, p = {nov['slope_p_value']:.3f}). First four weeks +{nov['first4_lift_pct']:.1f}%, last four +{nov['last4_lift_pct']:.1f}%. The 8-week average overstates the effect going forward."),
              P("<b>Could the result be wrong?</b> (1) Eight weekly points is a short series: the slope's size is uncertain, its direction is not. (2) Eight metrics were tested; the main ones have p &lt; 0.001, but the total-margin result (p = 0.02) would not survive a strict multiple-testing correction, so read it as 'no gain' rather than 'proven loss'. (3) Control users still had night delivery at Rs 25, so this measures the fee waiver, not night delivery itself. (4) Both groups share riders and stores; on-time % is the same in both, so there is no sign of interference. (5) Margin excludes refunds and takes the cost sheet as given.")]

    # ---- 5 bonus -----------------------------------------------------------
    b = r["bonus_day_orders"]; f = r["bonus_forecast"]
    seg = {x["segment"]: x for x in b["segments"]}
    story += [Spacer(1, 10), P("5. Bonus analysis", "h1"), P("Do night users order more during the day too?", "h2"),
              table([["Users", "Count", "Day orders / week before launch", "After launch", "Change"]] +
                    [[k, f"{v['users']:,}", f"{v['pre']:.3f}", f"{v['post']:.3f}", f"{v['change']:+.3f}"] for k, v in seg.items()], widths=[46 * mm, 22 * mm, 50 * mm, 26 * mm, 22 * mm]),
              P(f"No. Relative to users who never ordered at night, night users' day orders changed by {b['diff_in_diff']['diff']:+.3f} per week (95% CI {b['diff_in_diff']['ci_low']:.3f} to {b['diff_in_diff']['ci_high']:.3f}, p = {b['diff_in_diff']['p_value']:.2f}). "
                f"The experiment agrees without the self-selection problem: {b['experiment_day_orders']['free_delivery']:.2f} day orders per user with free delivery vs {b['experiment_day_orders']['control']:.2f} in control (p = {b['experiment_day_orders']['p_value']:.2f}). "
                "Night orders are extra orders, but they do not pull day orders up."),
              P("4-week night demand forecast", "h2"), fig_image(chart_forecast(r)),
              table([["Week starting", "Forecast", "Low", "High"]] + [[f"Week {w['week']} ({w['start']})", f"{w['forecast']:,.0f}", f"{w['low']:,.0f}", f"{w['high']:,.0f}"] for w in f["weekly"]],
                    widths=[60 * mm, 30 * mm, 30 * mm, 30 * mm]),
              P(f"Model: day-of-week level plus a flattening trend on log orders, fitted on 56 nights. Back-test on the last 14 nights: {f['backtest_mape_pct']:.1f}% average error (same-day-last-week benchmark: {f['naive_last_week_mape_pct']:.1f}%). "
                f"Next 4 weeks: {f['next4_weeks_forecast']:,.0f} night orders vs {f['last4_weeks_actual']:,.0f} in the last 4. It assumes nothing changes; ending free delivery or closing stores would move it.")]

    # ---- 6 CFO memo (one page) ----------------------------------------------
    story += [PageBreak(), P("6. CFO MEMO (ONE PAGE)", "eyebrow")] + memo_flowables(mj["memo"])[1:]

    # ---- 7 AI judgment -------------------------------------------------------
    ai = mj["ai"]
    story += [PageBreak(), P("7. AI judgment", "h1"), P(ai["intro"]), P("Where AI helped", "h2")]
    story += [P(f"&bull;&nbsp; {x}") for x in ai["helped"]]
    story.append(P("How it was checked", "h2"))
    story += [P(f"&bull;&nbsp; {x}") for x in ai["checks"]]
    story.append(P("Where it was wrong", "h2"))
    story += [P(f"<b>{w['what']}.</b> {w['detail']}") for w in ai["wrong"]]
    story += [P("What it could not settle", "h2"), P(ai["limits"].replace("What AI could not settle: w", "W"))]

    path = REPORTS / "analysis_report.pdf"
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=17 * mm,
                            title="Zippto Night Owl - analysis report", author="Zippto Night Owl analysis")
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return path


def run() -> None:
    REPORTS.mkdir(exist_ok=True)
    r = json.loads((PROCESSED / "results.json").read_text())
    mj = json.loads((PROCESSED / "memo.json").read_text())
    print(build_memo(mj["memo"]), build_report(r, mj))


if __name__ == "__main__":
    run()
