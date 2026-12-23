"""Exports the cleaned orders as a compact binary file for the live web dashboard.

The web dashboard computes every KPI in the browser from order-level data, so its
numbers are produced by the same definitions as src/metrics.py (and are tested against them).

Run:  python -m dashboard.export_web_data  ->  data/processed/web/orders.bin + meta.json
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.metrics import load_all  # noqa: E402

OUT = ROOT / "data" / "processed" / "web"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    d = load_all()
    o = d["orders"].sort_values("created_at_ist").reset_index(drop=True)
    stores = d["stores"].reset_index(drop=True)
    exp = d["exp"].sort_values("customer_id").reset_index(drop=True)
    cust_idx = pd.Series(np.arange(len(exp)), index=exp["customer_id"])
    store_idx = pd.Series(np.arange(len(stores)), index=stores["store_id"])

    paise = lambda s: np.rint(s.to_numpy() * 100)
    fee_code = o["delivery_fee"].map({0.0: 0, 15.0: 1, 25.0: 2}).to_numpy()
    cols = [
        paise(o["gmv"]).astype("<u4"),
        paise(o["refund_amount"]).astype("<u4"),
        o["customer_id"].map(cust_idx).to_numpy().astype("<u2"),
        paise(o["discount"]).astype("<u2"),
        (o["order_date"] - pd.Timestamp("2026-08-03")).dt.days.to_numpy().astype("u1"),
        o["hour"].to_numpy().astype("u1"),
        o["store_id"].map(store_idx).to_numpy().astype("u1"),
        (o["on_time"].to_numpy().astype("u1") | (fee_code.astype("u1") << 1)),
        (exp["experiment_group"] == "free_delivery").to_numpy().astype("u1"),
    ]
    (OUT / "orders.bin").write_bytes(b"".join(c.tobytes() for c in cols))

    costs = d["costs"]
    meta = dict(
        orders=len(o), customers=len(exp), first_day="2026-08-03", launch_day_index=56,
        days=int((o["order_date"].max() - pd.Timestamp("2026-08-03")).days) + 1,
        stores=[dict(id=r.store_id, city=r.city, night=bool(r.night_enabled)) for r in stores.itertuples()],
        rider_cost=[float(costs["rider"][h]) for h in range(24)],
        goods_margin=costs["margin"], packaging=costs["packaging"], store_night_cost=costs["store_night"],
        fee_values=[0, 15, 25],
    )
    (OUT / "meta.json").write_text(json.dumps(meta))

    # answer table with the SQL that produced each answer
    sql = (ROOT / "sql" / "business_questions.sql").read_text()
    parts = re.split(r"\n(?=-- Q\d+\.)", sql)
    queries = {}
    for p in parts:
        m = re.match(r"-- Q(\d+)\.", p)
        if m:
            queries[f"q{m.group(1)}"] = p.strip()
    (OUT / "queries.json").write_text(json.dumps(queries, indent=1))
    print("wrote", OUT, (OUT / "orders.bin").stat().st_size, "bytes;", len(queries), "queries")


if __name__ == "__main__":
    main()
