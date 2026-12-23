"""Zippto Night Owl - data cleaning pipeline.

Turns the raw order export into two analysis-ready tables:

* ``orders_clean``  - one row per real, delivered order, timestamps in IST
* ``refunds_clean`` - one row per refund, linked to its order by ``order_id``

Every step is logged (rows before / affected / after) so the data-quality
table in the report is produced by the code, never typed by hand.

Run:  python -m src.preprocessing
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"

LAUNCH_IST = pd.Timestamp("2026-09-28 00:00:00")   # night delivery goes live (week 9)
WEEK1_IST = pd.Timestamp("2026-08-03 00:00:00")    # Monday of week 1
NIGHT_HOURS = (0, 1, 2, 3)                         # 00:00 <= t < 04:00 IST
IST_OFFSET = pd.Timedelta(hours=5, minutes=30)

CITY_MAP = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "gurugram": "Gurugram", "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}


def hour_band(hour: int) -> str:
    """Hour bands follow the rider-cost bands in cost_rider_by_hour.csv."""
    if hour < 4:
        return "Night 00-04"
    if hour < 6:
        return "Early 04-06"
    if hour < 12:
        return "Morning 06-12"
    if hour < 17:
        return "Afternoon 12-17"
    if hour < 22:
        return "Evening 17-22"
    return "Late 22-24"


HOUR_BANDS = ["Night 00-04", "Early 04-06", "Morning 06-12",
              "Afternoon 12-17", "Evening 17-22", "Late 22-24"]


def load_raw_orders(path: Path | None = None) -> pd.DataFrame:
    path = path or RAW / "orders.csv.gz"
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    for col in ("gmv", "discount", "delivery_fee", "delivered_minutes"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["promised_minutes"] = df["promised_minutes"].astype(int)
    df["is_test"] = df["is_test"].str.lower().eq("true")
    return df


def to_ist(created_at: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Return (timestamp in IST, was_utc flag).

    Rows from ``legacy_pos`` carry an ISO string ending in ``Z`` (UTC);
    ``app`` rows are naive local IST. UTC rows are shifted by +05:30.
    """
    was_utc = created_at.str.endswith("Z")
    naive = pd.to_datetime(created_at.str.replace("T", " ").str.rstrip("Z"),
                           format="%Y-%m-%d %H:%M:%S")
    return naive + IST_OFFSET.to_timedelta64() * was_utc.to_numpy(), was_utc


def clean_orders(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Return (orders_clean, refunds_clean, data_quality_log)."""
    log: list[dict] = []

    def record(step, issue, before, affected, after, fix):
        log.append(dict(step=step, issue=issue, rows_before=before,
                        rows_affected=affected, rows_after=after, fix=fix))

    df = raw.copy()
    n = len(df)

    # 1. Timestamps: UTC + IST mixed -> everything in IST -----------------
    df["created_at_ist"], df["ts_was_utc"] = to_ist(df["created_at"])
    naive = pd.to_datetime(df["created_at"].str.replace("T", " ").str.rstrip("Z"))
    is_order = ~df["status"].eq("REFUNDED")
    flipped = (naive.dt.hour.lt(4) != df["created_at_ist"].dt.hour.lt(4)) & df["ts_was_utc"] & is_order
    record(1, "Timestamps stamped in UTC (legacy_pos, ISO string ending in Z) mixed with IST (app)",
           n, int(df["ts_was_utc"].sum()), n,
           "Parsed all timestamps; added +05:30 to the UTC rows so every row is IST. "
           f"{int(flipped.sum()):,} order rows would have been put in the wrong night/day bucket otherwise.")

    # 2. City spellings ---------------------------------------------------
    canon = df["city"].str.strip().str.lower().map(CITY_MAP)
    if canon.isna().any():
        raise ValueError(f"Unmapped city values: {df.loc[canon.isna(), 'city'].unique()}")
    changed = int((canon != df["city"]).sum())
    variants = df["city"].nunique()
    df["city_raw"], df["city"] = df["city"], canon
    record(2, f"City spellings: {variants} variants of 4 cities (aliases, lower case, trailing spaces)",
           n, changed, n, "Trimmed, lower-cased and mapped aliases (Bombay, Bangalore, BLR, Gurgaon, Hyd) to 4 canonical names.")

    # 3. Duplicates -------------------------------------------------------
    # Same order_id appears twice: either an exact copy, or the same order
    # exported by both systems (one IST row, one UTC row, sometimes with a
    # different city spelling). After steps 1-2 both kinds are identical.
    df = df.sort_values(["order_id", "source_system"], kind="stable")
    dup = df.duplicated("order_id", keep="first")
    same = df.duplicated(["order_id", "customer_id", "store_id", "city", "created_at_ist",
                          "status", "gmv", "discount", "delivery_fee"], keep="first")
    assert int(dup.sum()) == int(same.sum()), "duplicate order_ids disagree on content"
    cross = int((df[dup | df.duplicated("order_id", keep="last")]
                 .groupby("order_id")["source_system"].nunique() > 1).sum())
    record(3, "Duplicate order rows (same order_id repeated)",
           n, int(dup.sum()), n - int(dup.sum()),
           f"Kept one row per order_id. {cross:,} were the same order exported by both systems "
           f"(UTC + IST copies), {int(dup.sum()) - cross:,} were exact copies. "
           f"By status: {df[dup]['status'].value_counts().to_dict()}.")
    df = df[~dup]
    n = len(df)

    # 4. Test orders ------------------------------------------------------
    test = df["is_test"] | df["customer_id"].eq("C_TEST_QA") | df["order_id"].str.startswith("T")
    record(4, "Test / QA orders (is_test = True, customer C_TEST_QA, order ids starting with T, GMV of Rs 1)",
           n, int(test.sum()), n - int(test.sum()), "Removed.")
    df = df[~test]
    n = len(df)

    # 5. Refunds are negative rows ---------------------------------------
    is_ref = df["status"].eq("REFUNDED")
    refunds = df[is_ref].copy()
    refunds["refund_id"] = refunds["order_id"]
    refunds["order_id"] = refunds["order_id"].str.replace(r"-R$", "", regex=True)
    refunds["refund_amount"] = -refunds["gmv"]
    refunds = refunds.rename(columns={"created_at_ist": "refunded_at_ist"})[
        ["refund_id", "order_id", "refunded_at_ist", "refund_amount"]]
    record(5, "Refunds stored as separate negative-GMV rows (status REFUNDED, order_id ending in -R)",
           n, int(is_ref.sum()), n - int(is_ref.sum()),
           "Moved to a refunds table keyed by the original order_id, so they never count as orders "
           "and are attributed to the original order's city, time and night/day bucket.")
    df = df[~is_ref]
    n = len(df)

    # 6. Cancelled orders -------------------------------------------------
    canc = df["status"].eq("CANCELLED")
    record(6, "Cancelled orders (never delivered, no delivered_minutes)",
           n, int(canc.sum()), n - int(canc.sum()), "Removed: the analysis is on delivered orders only.")
    df = df[~canc]

    # Derived columns -----------------------------------------------------
    ts = df["created_at_ist"]
    df["order_date"] = ts.dt.normalize()
    df["hour"] = ts.dt.hour
    df["is_night"] = df["hour"].isin(NIGHT_HOURS)
    df["hour_band"] = df["hour"].map(hour_band)
    df["week"] = ((ts - WEEK1_IST).dt.days // 7 + 1).astype(int)
    df["since_launch"] = ts >= LAUNCH_IST
    df["on_time"] = df["delivered_minutes"] <= df["promised_minutes"]
    df["promo_code"] = df["promo_code"].replace("", "NONE")

    refunds = refunds[refunds["order_id"].isin(df["order_id"])]
    df = df.merge(refunds.groupby("order_id", as_index=False)["refund_amount"].sum(),
                  on="order_id", how="left")
    df["refund_amount"] = df["refund_amount"].fillna(0.0)

    cols = ["order_id", "customer_id", "store_id", "rider_id", "city", "created_at_ist",
            "order_date", "week", "hour", "hour_band", "is_night", "since_launch",
            "source_system", "gmv", "discount", "delivery_fee", "promo_code",
            "promised_minutes", "delivered_minutes", "on_time", "refund_amount"]
    return df[cols].reset_index(drop=True), refunds.reset_index(drop=True), pd.DataFrame(log)


def run() -> None:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    raw = load_raw_orders()
    orders, refunds, log = clean_orders(raw)
    orders.to_csv(PROCESSED / "orders_clean.csv.gz", index=False)
    refunds.to_csv(PROCESSED / "refunds_clean.csv", index=False)
    log.to_csv(PROCESSED / "data_quality_log.csv", index=False)
    summary = dict(raw_rows=len(raw), clean_delivered_orders=len(orders), refunds=len(refunds))
    (PROCESSED / "cleaning_summary.json").write_text(json.dumps(summary, indent=1))
    pd.set_option("display.width", 250, "display.max_colwidth", 90)
    print(log[["step", "issue", "rows_before", "rows_affected", "rows_after"]].to_string(index=False))
    print(summary)


def load_clean() -> tuple[pd.DataFrame, pd.DataFrame]:
    orders = pd.read_csv(PROCESSED / "orders_clean.csv.gz", parse_dates=["created_at_ist", "order_date"])
    refunds = pd.read_csv(PROCESSED / "refunds_clean.csv", parse_dates=["refunded_at_ist"])
    return orders, refunds


if __name__ == "__main__":
    run()
