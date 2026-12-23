"""Zippto Night Owl - Streamlit dashboard.

Run:  streamlit run dashboard/app.py

KPIs: orders, GMV, AOV, margin per order, repeat rate, on-time %.
Filters: city, hour band, week, experiment group. Drill-down: city -> store -> hour.
All numbers come from data/processed/orders_clean.csv.gz and the definitions in src/metrics.py.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.metrics import BAND_ORDER, load_all  # noqa: E402

st.set_page_config(page_title="Zippto Night Owl", page_icon="🦉", layout="wide")
NIGHT, DAY, RED, GREEN = "#7c5cff", "#f2b134", "#e5484d", "#2f9e69"


@st.cache_data(show_spinner="Loading 316,981 orders...")
def load() -> pd.DataFrame:
    d = load_all()
    o = d["orders"].copy()
    # Night store cost: Rs 2,300 per night-enabled store per night since launch,
    # spread over that store-night's orders (cost_sheet.json).
    night = o["is_night"] & o["since_launch"]
    per_store_night = o[night].groupby(["store_id", "order_date"])["order_id"].transform("size")
    o["store_cost"] = 0.0
    o.loc[night, "store_cost"] = d["costs"]["store_night"] / per_store_night
    o["contribution"] = o["variable_cm"] - o["store_cost"]
    o["group"] = o["experiment_group"].map({"free_delivery": "Free delivery", "control": "Control"})
    return o


def kpis(df: pd.DataFrame) -> dict:
    n = len(df)
    if n == 0:
        return dict(orders=0, gmv=0.0, aov=0.0, margin=0.0, total_margin=0.0, repeat=0.0, on_time=0.0, refund=0.0, customers=0)
    per_cust = df.groupby("customer_id").size()
    return dict(orders=n, gmv=df["gmv"].sum(), aov=df["gmv"].mean(), margin=df["contribution"].mean(),
                total_margin=df["contribution"].sum(), repeat=100 * (per_cust >= 2).mean(),
                on_time=100 * df["on_time"].mean(), refund=100 * df["refund_amount"].sum() / df["gmv"].sum(),
                customers=len(per_cust))


def table(df: pd.DataFrame, by: str) -> pd.DataFrame:
    rows = []
    for key, g in df.groupby(by, observed=True):
        k = kpis(g)
        rows.append({by: key, "Orders": k["orders"], "GMV (Rs)": k["gmv"], "AOV (Rs)": k["aov"],
                     "Margin / order (Rs)": k["margin"], "Total margin (Rs)": k["total_margin"],
                     "Repeat rate %": k["repeat"], "On-time %": k["on_time"], "Refund rate %": k["refund"]})
    return pd.DataFrame(rows)


orders = load()

st.title("🦉 Zippto Night Owl")
st.caption("Night = 00:00-04:00 IST · since launch = 28 Sep 2026 onward (week 9) · cleaned, delivered orders only")

with st.sidebar:
    st.header("Filters")
    cities = st.multiselect("City", sorted(orders["city"].unique()), placeholder="All cities")
    bands = st.multiselect("Hour band (IST)", BAND_ORDER, placeholder="All hour bands")
    weeks = st.slider("Week", 1, 16, (9, 16), help="Night delivery launched in week 9")
    group = st.radio("Experiment group", ["Both", "Free delivery", "Control"], horizontal=True)

base = orders          # every filter except the week range (used by the weekly trend)
if cities:
    base = base[base["city"].isin(cities)]
if bands:
    base = base[base["hour_band"].isin(bands)]
if group != "Both":
    base = base[base["group"] == group]
f = base[base["week"].between(*weeks)]

if f.empty:
    st.warning("No orders match these filters. Night delivery only started in week 9.")
    st.stop()

k = kpis(f)
c = st.columns(6)
c[0].metric("Orders", f"{k['orders']:,}")
c[1].metric("GMV", f"Rs {k['gmv'] / 1e5:,.1f} L")
c[2].metric("AOV", f"Rs {k['aov']:,.2f}")
c[3].metric("Margin per order", f"Rs {k['margin']:,.2f}")
c[4].metric("Repeat rate", f"{k['repeat']:.1f}%", help="Customers with 2+ orders inside the selection")
c[5].metric("On-time", f"{k['on_time']:.1f}%")

left, right = st.columns([3, 2])
with left:
    wk = table(base, "week")
    fig = go.Figure()
    fig.add_bar(x=wk["week"], y=wk["Orders"], name="Orders", marker_color=[DAY if weeks[0] <= w <= weeks[1] else "#d9d9d9" for w in wk["week"]])
    fig.add_scatter(x=wk["week"], y=wk["Margin / order (Rs)"], name="Margin / order", yaxis="y2", line=dict(color=NIGHT, width=3))
    fig.update_layout(title="Week by week", height=360, yaxis2=dict(overlaying="y", side="right", title="Rs"), legend=dict(orientation="h"), margin=dict(t=50, b=10))
    st.plotly_chart(fig, width="stretch")
with right:
    n = len(f)
    goods = (f["net_revenue"] - f["delivery_fee"]).sum() / n
    steps = [("Goods margin 22%", goods), ("Delivery fee", f["delivery_fee"].mean()), ("Rider", -f["rider_cost"].mean()),
             ("Packaging", -f["packaging_cost"].mean()), ("Night store cost", -f["store_cost"].mean())]
    fig = go.Figure(go.Waterfall(x=[s[0] for s in steps] + ["Contribution"], y=[s[1] for s in steps] + [0],
                                 measure=["relative"] * len(steps) + ["total"],
                                 increasing=dict(marker_color=GREEN), decreasing=dict(marker_color=RED), totals=dict(marker_color=NIGHT)))
    fig.update_layout(title="Margin build-up per order (Rs)", height=360, margin=dict(t=50, b=10))
    st.plotly_chart(fig, width="stretch")

hr = table(f, "hour")
fig = px.bar(hr, x="hour", y="Orders", color=hr["hour"].lt(4).map({True: "Night", False: "Day"}), color_discrete_map={"Night": NIGHT, "Day": DAY},
             title="Orders by hour of day (IST)", hover_data=["Margin / order (Rs)", "AOV (Rs)"])
fig.update_layout(height=320, legend_title_text="", margin=dict(t=50, b=10))
st.plotly_chart(fig, width="stretch")

st.subheader("Drill-down")
dims = {"City": "city", "Store": "store_id", "Hour band": "hour_band", "Hour": "hour", "Week": "week", "Experiment group": "group"}
level = st.radio("Break down by", list(dims), horizontal=True)
t = table(f, dims[level]).rename(columns={dims[level]: level})
fmt = {"Orders": "{:,.0f}", "GMV (Rs)": "{:,.0f}", "AOV (Rs)": "{:,.2f}", "Margin / order (Rs)": "{:,.2f}", "Total margin (Rs)": "{:,.0f}",
       "Repeat rate %": "{:.1f}", "On-time %": "{:.1f}", "Refund rate %": "{:.2f}"}
st.dataframe(t.style.format(fmt).map(lambda v: f"color: {RED if v < 0 else GREEN}", subset=["Margin / order (Rs)"]),
             width="stretch", hide_index=True)

if level == "City":
    pick = st.selectbox("Open a city to see its stores", ["-"] + sorted(f["city"].unique()))
    if pick != "-":
        s = table(f[f["city"] == pick], "store_id").rename(columns={"store_id": "Store"})
        st.dataframe(s.style.format(fmt), width="stretch", hide_index=True)
        store = st.selectbox("Open a store to see its hours", ["-"] + list(s["Store"]))
        if store != "-":
            h = table(f[f["store_id"] == store], "hour").rename(columns={"hour": "Hour"})
            st.dataframe(h.style.format(fmt), width="stretch", hide_index=True)

st.caption("Margin = 22% x (GMV - discount) + delivery fee - rider cost - Rs 7 packaging - night store cost "
           "(Rs 2,300 per night-enabled store per night since launch, spread over that store-night's orders).")
