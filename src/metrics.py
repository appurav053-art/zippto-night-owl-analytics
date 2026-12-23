"""Zippto Night Owl - metric definitions.

One place for every number in the report, the dashboard and the answer table,
so they cannot drift apart.

Margin build-up (cost_sheet.json):
    net revenue  = 22% x (GMV - discount) + delivery fee
    variable CM  = net revenue - rider cost (by IST hour) - packaging (Rs 7)
    contribution = variable CM - night store cost
    night store cost = Rs 2,300 x every night-enabled store x every night
                       since launch (store-nights with no orders included)

Run:  python -m src.metrics
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from .preprocessing import LAUNCH_IST, PROCESSED, RAW, load_clean

BAND_ORDER = ["Night 00-04", "Morning 06-12", "Afternoon 12-17", "Evening 17-22", "Late 22-24"]


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------
def load_costs() -> dict:
    sheet = json.loads((RAW / "cost_sheet.json").read_text())
    rider = pd.read_csv(RAW / "cost_rider_by_hour.csv").set_index("hour")["rider_cost_per_order"]
    return dict(margin=sheet["gross_margin_on_goods"],
                packaging=sheet["packaging_cost_per_order"],
                store_night=sheet["night_store_cost_per_store_per_night_inr"],
                rider=rider)


def load_all() -> dict:
    orders, refunds = load_clean()
    stores = pd.read_csv(RAW / "stores.csv")
    customers = pd.read_csv(RAW / "customers.csv", parse_dates=["signup_date"])
    exp = pd.read_csv(RAW / "experiment_assignment.csv")
    costs = load_costs()
    orders = add_unit_economics(orders, costs)
    orders = orders.merge(exp[["customer_id", "experiment_group"]], on="customer_id", how="left")
    return dict(orders=orders, refunds=refunds, stores=stores, customers=customers, exp=exp, costs=costs)


def add_unit_economics(orders: pd.DataFrame, costs: dict) -> pd.DataFrame:
    o = orders.copy()
    o["net_revenue"] = costs["margin"] * (o["gmv"] - o["discount"]) + o["delivery_fee"]
    o["rider_cost"] = o["hour"].map(costs["rider"])
    o["packaging_cost"] = costs["packaging"]
    o["variable_cm"] = o["net_revenue"] - o["rider_cost"] - o["packaging_cost"]
    return o


# --------------------------------------------------------------------------
# Night store cost
# --------------------------------------------------------------------------
def night_dates(orders: pd.DataFrame) -> pd.DatetimeIndex:
    """Every calendar night from launch to the last day in the data."""
    return pd.date_range(LAUNCH_IST.normalize(), orders["order_date"].max(), freq="D")


def store_night_grid(orders: pd.DataFrame, stores: pd.DataFrame, costs: dict) -> pd.DataFrame:
    """One row per night-enabled store per night since launch, with its orders (0 allowed)."""
    nights = night_dates(orders)
    enabled = stores[stores["night_enabled"]]
    grid = enabled[["store_id", "city"]].merge(pd.DataFrame({"order_date": nights}), how="cross")
    n = (orders[orders["is_night"] & orders["since_launch"]]
         .groupby(["store_id", "order_date"]).size().rename("night_orders").reset_index())
    grid = grid.merge(n, on=["store_id", "order_date"], how="left").fillna({"night_orders": 0})
    grid["night_orders"] = grid["night_orders"].astype(int)
    grid["store_cost"] = costs["store_night"]
    return grid


# --------------------------------------------------------------------------
# Unit economics
# --------------------------------------------------------------------------
def pnl(o: pd.DataFrame, store_cost: float = 0.0) -> pd.Series:
    """Per-order margin waterfall for any slice of orders."""
    n = len(o)
    if n == 0:
        return pd.Series(dtype=float)
    goods = o["net_revenue"] - o["delivery_fee"]
    return pd.Series({
        "orders": n,
        "gmv_per_order": o["gmv"].mean(),
        "discount_per_order": o["discount"].mean(),
        "goods_margin_per_order": goods.mean(),
        "delivery_fee_per_order": o["delivery_fee"].mean(),
        "net_revenue_per_order": o["net_revenue"].mean(),
        "rider_cost_per_order": o["rider_cost"].mean(),
        "packaging_per_order": o["packaging_cost"].mean(),
        "variable_cm_per_order": o["variable_cm"].mean(),
        "store_cost_per_order": store_cost / n,
        "contribution_per_order": (o["variable_cm"].sum() - store_cost) / n,
        "contribution_total": o["variable_cm"].sum() - store_cost,
    })


def unit_economics(d: dict, by: list[str]) -> pd.DataFrame:
    """Margin waterfall since launch grouped by any of: is_night, hour_band, city, week."""
    o = d["orders"][d["orders"]["since_launch"]]
    grid = store_night_grid(d["orders"], d["stores"], d["costs"])
    grid["week"] = ((grid["order_date"] - pd.Timestamp("2026-08-03")).dt.days // 7 + 1)
    rows = []
    for key, g in o.groupby(by, observed=True):
        key = key if isinstance(key, tuple) else (key,)
        kd = dict(zip(by, key))
        is_night_slice = bool(g["is_night"].all())
        cost = 0.0
        if is_night_slice:
            sub = grid
            for col in ("city", "week"):
                if col in kd:
                    sub = sub[sub[col] == kd[col]]
            cost = float(sub["store_cost"].sum())
        rows.append({**kd, **pnl(g, cost).to_dict()})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------
# The 12 questions
# --------------------------------------------------------------------------
def twelve_answers(d: dict) -> dict:
    o, costs = d["orders"], d["costs"]
    log = pd.read_csv(PROCESSED / "data_quality_log.csv")
    L = o[o["since_launch"]]
    night, day = L[L["is_night"]], L[~L["is_night"]]
    grid = store_night_grid(o, d["stores"], costs)
    a: dict = {}

    a["q1_delivered_orders"] = int(len(o))

    q2 = (L.groupby("city").agg(gmv=("gmv", "sum"), refunds=("refund_amount", "sum")))
    q2["net_gmv"] = q2["gmv"] - q2["refunds"]
    q2 = q2.sort_values("net_gmv", ascending=False).round(2)
    q2["rank"] = range(1, len(q2) + 1)
    a["q2_net_gmv_by_city"] = q2.reset_index().to_dict("records")

    a["q3_night_share_pct"] = round(100 * len(night) / len(L), 2)
    a["q4_aov"] = {"night": round(night["gmv"].mean(), 2), "day": round(day["gmv"].mean(), 2)}
    a["q5_on_time_pct"] = {"night": round(100 * night["on_time"].mean(), 2),
                           "day": round(100 * day["on_time"].mean(), 2)}

    store_cost = float(grid["store_cost"].sum())
    pn, pd_ = pnl(night, store_cost), pnl(day, 0.0)
    a["q6_contribution_per_order"] = {
        "night": round(pn["contribution_per_order"], 2), "day": round(pd_["contribution_per_order"], 2),
        "night_before_store_cost": round(pn["variable_cm_per_order"], 2),
        "night_store_cost_per_order": round(pn["store_cost_per_order"], 2),
        "night_store_cost_total": store_cost, "store_nights": int(len(grid)),
        "store_nights_with_no_orders": int((grid["night_orders"] == 0).sum()),
        "night_refund_adjusted": round((night["variable_cm"].sum() - store_cost
                                        - costs["margin"] * night["refund_amount"].sum()) / len(night), 2),
        "day_refund_adjusted": round((day["variable_cm"].sum()
                                      - costs["margin"] * day["refund_amount"].sum()) / len(day), 2),
    }

    q7 = unit_economics(d, ["is_night", "city"])
    q7 = q7[q7["is_night"]].sort_values("contribution_per_order")
    a["q7_night_cm_by_city"] = q7[["city", "orders", "variable_cm_per_order", "store_cost_per_order",
                                   "contribution_per_order"]].round(2).to_dict("records")
    a["q7_most_negative_city"] = q7.iloc[0]["city"]

    per_cust = night.groupby("customer_id").size()
    a["q8_night_repeat"] = {"night_customers": int(len(per_cust)), "with_2_plus": int((per_cust >= 2).sum()),
                            "repeat_rate_pct": round(100 * (per_cust >= 2).mean(), 2)}

    a["q9_refund_rate_pct"] = {"night": round(100 * night["refund_amount"].sum() / night["gmv"].sum(), 2),
                               "day": round(100 * day["refund_amount"].sum() / day["gmv"].sum(), 2)}

    a["q10_duplicate_rows_removed"] = int(log.loc[log["issue"].str.startswith("Duplicate"), "rows_affected"].iloc[0])
    a["q11_utc_rows"] = int(log.loc[log["issue"].str.startswith("Timestamps"), "rows_affected"].iloc[0])

    users = d["exp"].groupby("experiment_group").size()
    n_orders = night.groupby("experiment_group").size()
    rate = (n_orders / users)
    a["q12_experiment"] = {
        "free_delivery": {"users": int(users["free_delivery"]), "night_orders": int(n_orders["free_delivery"]),
                          "night_orders_per_user": round(rate["free_delivery"], 4)},
        "control": {"users": int(users["control"]), "night_orders": int(n_orders["control"]),
                    "night_orders_per_user": round(rate["control"], 4)},
        "lift_pct": round(100 * (rate["free_delivery"] / rate["control"] - 1), 2),
    }
    return a


# --------------------------------------------------------------------------
# Experiment readout
# --------------------------------------------------------------------------
def user_table(d: dict) -> pd.DataFrame:
    """One row per assigned user: pre-period covariates and since-launch outcomes."""
    o = d["orders"]
    u = d["exp"][["customer_id", "experiment_group"]].merge(d["customers"], on="customer_id")
    u["treat"] = (u["experiment_group"] == "free_delivery").astype(int)
    u["tenure_days"] = (LAUNCH_IST - u["signup_date"]).dt.days
    pre, post = o[~o["since_launch"]], o[o["since_launch"]]
    n, dy = post[post["is_night"]], post[~post["is_night"]]

    def agg(df, prefix):
        g = df.groupby("customer_id").agg(**{f"{prefix}_orders": ("order_id", "size"),
                                             f"{prefix}_gmv": ("gmv", "sum"),
                                             f"{prefix}_net_revenue": ("net_revenue", "sum"),
                                             f"{prefix}_delivery_fee": ("delivery_fee", "sum"),
                                             f"{prefix}_variable_cm": ("variable_cm", "sum")})
        return g

    for df, p in ((pre, "pre"), (n, "night"), (dy, "day"), (post, "total")):
        u = u.merge(agg(df, p), on="customer_id", how="left")
    u = u.fillna(0)
    u["night_converted"] = (u["night_orders"] > 0).astype(int)
    u["night_repeat"] = (u["night_orders"] >= 2).astype(int)
    return u


def _diff_ci(t: np.ndarray, c: np.ndarray) -> dict:
    """Welch difference in means with 95% CI, p-value, and delta-method CI on the % lift."""
    mt, mc = t.mean(), c.mean()
    vt, vc = t.var(ddof=1) / len(t), c.var(ddof=1) / len(c)
    se = np.sqrt(vt + vc)
    df = (vt + vc) ** 2 / (vt ** 2 / (len(t) - 1) + vc ** 2 / (len(c) - 1))
    q = stats.t.ppf(0.975, df)
    p = 2 * stats.t.sf(abs(mt - mc) / se, df) if se > 0 else np.nan
    lift = mt / mc - 1 if mc else np.nan
    se_lift = np.sqrt(vt / mc ** 2 + mt ** 2 * vc / mc ** 4) if mc else np.nan
    return dict(free_delivery=mt, control=mc, diff=mt - mc, ci_low=mt - mc - q * se, ci_high=mt - mc + q * se,
                p_value=p, lift_pct=100 * lift, lift_ci_low=100 * (lift - 1.96 * se_lift),
                lift_ci_high=100 * (lift + 1.96 * se_lift))


def _ratio_ci(u: pd.DataFrame, num: str, den: str, n_boot: int = 2000, seed: int = 7) -> dict:
    """Ratio metric (e.g. AOV = GMV / orders) with a user-level bootstrap, because
    orders from the same customer are not independent."""
    rng = np.random.default_rng(seed)
    out = {}
    arrs = {}
    for g, name in ((1, "free_delivery"), (0, "control")):
        s = u[u["treat"] == g]
        arrs[name] = (s[num].to_numpy(), s[den].to_numpy())
        out[name] = arrs[name][0].sum() / arrs[name][1].sum()
    diffs = np.empty(n_boot)
    for i in range(n_boot):
        r = {}
        for name, (a, b) in arrs.items():
            idx = rng.integers(0, len(a), len(a))
            r[name] = a[idx].sum() / b[idx].sum()
        diffs[i] = r["free_delivery"] - r["control"]
    diff = out["free_delivery"] - out["control"]
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    p = 2 * min((diffs <= 0).mean(), (diffs >= 0).mean())
    return dict(**out, diff=diff, ci_low=lo, ci_high=hi, p_value=max(p, 1 / n_boot),
                lift_pct=100 * diff / out["control"], lift_ci_low=100 * lo / out["control"],
                lift_ci_high=100 * hi / out["control"])


def experiment_readout(d: dict) -> dict:
    u = user_table(d)
    t, c = u[u["treat"] == 1], u[u["treat"] == 0]
    out: dict = {}

    # ---- randomisation checks -------------------------------------------
    n_t, n_c = len(t), len(c)
    srm = stats.chisquare([n_t, n_c])
    city_tab = pd.crosstab(u["city"], u["experiment_group"])
    chi2, p_city, _, _ = stats.chi2_contingency(city_tab)
    bal = []
    for col, label in (("pre_orders", "Orders per user, 8 weeks before launch"),
                       ("pre_gmv", "GMV per user before launch (Rs)"),
                       ("tenure_days", "Days since signup at launch")):
        r = _diff_ci(t[col].to_numpy(float), c[col].to_numpy(float))
        pooled = np.sqrt((t[col].var() + c[col].var()) / 2)
        bal.append(dict(metric=label, free_delivery=r["free_delivery"], control=r["control"],
                        p_value=r["p_value"], std_diff=r["diff"] / pooled))
    # robustness: same effect after adjusting for pre-launch covariates (OLS, robust SE)
    X = np.column_stack([np.ones(len(u)), u["treat"], u["tenure_days"], u["pre_orders"],
                         pd.get_dummies(u["city"], drop_first=True).to_numpy(float)]).astype(float)
    yv = u["night_orders"].to_numpy(float)
    XtX_inv = np.linalg.inv(X.T @ X)
    beta = XtX_inv @ X.T @ yv
    resid = yv - X @ beta
    cov = XtX_inv @ (X.T * resid ** 2) @ X @ XtX_inv
    adj = dict(diff=float(beta[1]), ci_low=float(beta[1] - 1.96 * np.sqrt(cov[1, 1])),
               ci_high=float(beta[1] + 1.96 * np.sqrt(cov[1, 1])))
    out["adjusted_night_orders_per_user"] = adj

    out["randomisation"] = dict(
        users=dict(free_delivery=n_t, control=n_c), srm_p_value=float(srm.pvalue),
        city_mix_p_value=float(p_city), city_mix=city_tab.reset_index().to_dict("records"), balance=bal)

    # ---- effects (intention to treat: every assigned user counts) --------
    eff = {}
    eff["Night conversion (% of users with a night order)"] = {
        **_diff_ci(t["night_converted"].to_numpy(float) * 100, c["night_converted"].to_numpy(float) * 100), "unit": "pp"}
    eff["Night orders per assigned user"] = {**_diff_ci(t["night_orders"].to_numpy(float), c["night_orders"].to_numpy(float)), "unit": "orders"}
    nb = u[u["night_orders"] > 0]
    eff["Night orders per night buyer (frequency)"] = {
        **_diff_ci(nb[nb.treat == 1]["night_orders"].to_numpy(float), nb[nb.treat == 0]["night_orders"].to_numpy(float)), "unit": "orders"}
    eff["Night AOV (Rs)"] = {**_ratio_ci(u, "night_gmv", "night_orders"), "unit": "Rs"}
    eff["Variable margin per night order (Rs, before store cost)"] = {**_ratio_ci(u, "night_variable_cm", "night_orders"), "unit": "Rs"}
    eff["Night variable margin per assigned user (Rs)"] = {**_diff_ci(t["night_variable_cm"].to_numpy(float), c["night_variable_cm"].to_numpy(float)), "unit": "Rs"}
    eff["Day orders per assigned user"] = {**_diff_ci(t["day_orders"].to_numpy(float), c["day_orders"].to_numpy(float)), "unit": "orders"}
    eff["Total variable margin per assigned user (Rs, day + night)"] = {**_diff_ci(t["total_variable_cm"].to_numpy(float), c["total_variable_cm"].to_numpy(float)), "unit": "Rs"}
    out["effects"] = [dict(metric=k, **v) for k, v in eff.items()]

    # ---- novelty: effect week by week ------------------------------------
    o = d["orders"]
    nt = o[o["since_launch"] & o["is_night"]]
    wk = []
    for w in sorted(nt["week"].unique()):
        cnt = nt[nt["week"] == w].groupby("customer_id").size()
        x = u[["customer_id", "treat"]].merge(cnt.rename("n"), on="customer_id", how="left").fillna({"n": 0})
        r = _diff_ci(x[x.treat == 1]["n"].to_numpy(float), x[x.treat == 0]["n"].to_numpy(float))
        wk.append(dict(week=int(w), weeks_since_launch=int(w) - 8, **r))
    wk = pd.DataFrame(wk)
    slope = stats.linregress(wk["weeks_since_launch"], wk["lift_pct"])
    first, last = wk.head(4), wk.tail(4)
    out["novelty"] = dict(
        weekly=wk.to_dict("records"),
        lift_slope_pp_per_week=float(slope.slope), slope_p_value=float(slope.pvalue),
        slope_ci=[float(slope.slope - 2.447 * slope.stderr), float(slope.slope + 2.447 * slope.stderr)],
        first4_lift_pct=float(100 * (first["free_delivery"].sum() / first["control"].sum() - 1)),
        last4_lift_pct=float(100 * (last["free_delivery"].sum() / last["control"].sum() - 1)))
    return out


# --------------------------------------------------------------------------
# Bonus 1: do night users order more during the day too?
# --------------------------------------------------------------------------
def night_user_day_orders(d: dict) -> dict:
    u = user_table(d)
    pre_weeks = 8
    post_weeks = d["orders"].loc[d["orders"]["since_launch"], "week"].nunique()
    u["pre_day_per_week"] = u["pre_orders"] / pre_weeks          # no nights before launch
    u["post_day_per_week"] = u["day_orders"] / post_weeks
    u["segment"] = np.where(u["night_orders"] > 0, "Night users", "Never ordered at night")
    seg = u.groupby("segment").agg(users=("customer_id", "size"), pre=("pre_day_per_week", "mean"),
                                   post=("post_day_per_week", "mean"))
    seg["change"] = seg["post"] - seg["pre"]
    a = u[u.segment == "Night users"]; b = u[u.segment != "Night users"]
    did = _diff_ci((a["post_day_per_week"] - a["pre_day_per_week"]).to_numpy(),
                   (b["post_day_per_week"] - b["pre_day_per_week"]).to_numpy())
    t, c = u[u.treat == 1], u[u.treat == 0]
    itt = _diff_ci(t["day_orders"].to_numpy(float), c["day_orders"].to_numpy(float))
    return dict(segments=seg.reset_index().to_dict("records"),
                diff_in_diff=dict(diff=did["diff"], ci_low=did["ci_low"], ci_high=did["ci_high"], p_value=did["p_value"]),
                experiment_day_orders=dict(free_delivery=itt["free_delivery"], control=itt["control"], diff=itt["diff"],
                                           ci_low=itt["ci_low"], ci_high=itt["ci_high"], p_value=itt["p_value"]))


# --------------------------------------------------------------------------
# Bonus 2: 4-week night demand forecast
# --------------------------------------------------------------------------
def _fit_predict(y: np.ndarray, dow: np.ndarray, t: np.ndarray, t_new: np.ndarray, dow_new: np.ndarray):
    """Log-linear model: log(orders) = day-of-week level + trend in log(1 + t) (a trend that flattens)."""
    def design(tt, dd):
        X = np.zeros((len(tt), 8))
        X[np.arange(len(tt)), dd] = 1
        X[:, 7] = np.log1p(tt)
        return X
    X = design(t, dow)
    beta, *_ = np.linalg.lstsq(X, np.log(y), rcond=None)
    resid = np.log(y) - X @ beta
    sigma = resid.std(ddof=8)
    return np.exp(design(t_new, dow_new) @ beta), sigma


def night_forecast(d: dict, horizon: int = 28, holdout: int = 14) -> dict:
    o = d["orders"]
    daily = (o[o["is_night"] & o["since_launch"]].groupby("order_date").size()
             .reindex(night_dates(o), fill_value=0))
    y = daily.to_numpy(float); t = np.arange(len(y)); dow = daily.index.day_of_week.to_numpy()
    # backtest on the last 2 weeks
    pred, _ = _fit_predict(y[:-holdout], dow[:-holdout], t[:-holdout], t[-holdout:], dow[-holdout:])
    mape = float(np.mean(np.abs(pred - y[-holdout:]) / y[-holdout:]) * 100)
    naive = float(np.mean(np.abs(y[-holdout - 7:-7][-holdout:] - y[-holdout:]) / y[-holdout:]) * 100)
    future = pd.date_range(daily.index[-1] + pd.Timedelta(days=1), periods=horizon, freq="D")
    t_new = np.arange(len(y), len(y) + horizon)
    fc, sigma = _fit_predict(y, dow, t, t_new, future.day_of_week.to_numpy())
    lo, hi = fc * np.exp(-1.96 * sigma), fc * np.exp(1.96 * sigma)
    weekly = (pd.DataFrame({"date": future, "forecast": fc, "low": lo, "high": hi})
              .assign(week=lambda x: (np.arange(horizon) // 7) + 17)
              .groupby("week").agg(start=("date", "min"), forecast=("forecast", "sum"),
                                   low=("low", "sum"), high=("high", "sum")).reset_index())
    weekly["start"] = weekly["start"].dt.strftime("%Y-%m-%d")
    return dict(
        history=[dict(date=k.strftime("%Y-%m-%d"), orders=int(v)) for k, v in daily.items()],
        forecast=[dict(date=dte.strftime("%Y-%m-%d"), forecast=float(f), low=float(l), high=float(h))
                  for dte, f, l, h in zip(future, fc, lo, hi)],
        weekly=weekly.to_dict("records"), backtest_mape_pct=mape, naive_last_week_mape_pct=naive,
        last4_weeks_actual=float(y[-28:].sum()), next4_weeks_forecast=float(fc.sum()))



# --------------------------------------------------------------------------
# Decision support: what if nobody got free delivery? Which stores carry nights?
# --------------------------------------------------------------------------
def scenario_paid_delivery(d: dict) -> dict:
    """Night P&L if every user behaved like the control group (pays the Rs 25 night fee).

    Control-group night orders are scaled up to the whole user base of each city;
    store cost is unchanged. This is what ending the free-delivery offer would look like,
    using only observed control behaviour.
    """
    o, costs = d["orders"], d["costs"]
    grid = store_night_grid(o, d["stores"], costs)
    u = d["exp"].merge(d["customers"][["customer_id", "city"]], on="customer_id")
    n = o[o["since_launch"] & o["is_night"]]
    rows = []
    for city in ["All"] + sorted(o["city"].unique()):
        nn = n if city == "All" else n[n["city"] == city]
        uu = u if city == "All" else u[u["city"] == city]
        cost = float((grid if city == "All" else grid[grid["city"] == city])["store_cost"].sum())
        nights = int((grid if city == "All" else grid[grid["city"] == city]).shape[0])
        ctrl = nn[nn["experiment_group"] == "control"]
        scale = len(uu) / (uu["experiment_group"] == "control").sum()
        orders = len(ctrl) * scale
        vcm = ctrl["variable_cm"].mean()
        rows.append(dict(city=city, actual_orders=len(nn), actual_cm_per_order=(nn["variable_cm"].sum() - cost) / len(nn),
                         actual_total=nn["variable_cm"].sum() - cost,
                         scenario_orders=orders, scenario_variable_cm_per_order=vcm,
                         scenario_cm_per_order=(vcm * orders - cost) / orders,
                         scenario_total=vcm * orders - cost,
                         orders_per_store_night=len(nn) / nights,
                         breakeven_orders_per_store_night=costs["store_night"] / vcm))
    return dict(rows=rows)


def store_night_table(d: dict) -> list[dict]:
    """Per night-enabled store: orders per night and contribution after its own store cost."""
    o, costs = d["orders"], d["costs"]
    grid = store_night_grid(o, d["stores"], costs)
    n = o[o["since_launch"] & o["is_night"]]
    g = n.groupby("store_id").agg(orders=("order_id", "size"), variable_cm=("variable_cm", "sum"))
    g = g.join(grid.groupby("store_id").agg(city=("city", "first"), nights=("order_date", "size"),
                                            store_cost=("store_cost", "sum")))
    g["orders_per_night"] = g["orders"] / g["nights"]
    g["contribution_per_order"] = (g["variable_cm"] - g["store_cost"]) / g["orders"]
    g["contribution_total"] = g["variable_cm"] - g["store_cost"]
    return g.reset_index().sort_values("contribution_per_order").to_dict("records")


# --------------------------------------------------------------------------
def _clean(x):
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating, float)):
        return None if not np.isfinite(x) else round(float(x), 6)
    if isinstance(x, (np.bool_,)):
        return bool(x)
    if isinstance(x, pd.Timestamp):
        return x.strftime("%Y-%m-%d")
    return x


def run() -> dict:
    d = load_all()
    res = dict(
        answers=twelve_answers(d),
        data_quality=pd.read_csv(PROCESSED / "data_quality_log.csv").to_dict("records"),
        unit_economics=dict(
            night_vs_day=unit_economics(d, ["is_night"]).to_dict("records"),
            by_hour_band=unit_economics(d, ["hour_band"]).to_dict("records"),
            by_city_night=unit_economics(d, ["is_night", "city"]).to_dict("records"),
            by_band_city=unit_economics(d, ["hour_band", "city"]).to_dict("records"),
            night_by_week=unit_economics(d, ["is_night", "week"]).to_dict("records")),
        experiment=experiment_readout(d),
        bonus_day_orders=night_user_day_orders(d),
        bonus_forecast=night_forecast(d),
        scenario=scenario_paid_delivery(d),
        store_nights=store_night_table(d),
    )
    res = _clean(res)
    (PROCESSED / "results.json").write_text(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    r = run()
    print(json.dumps(r["answers"], indent=1))
