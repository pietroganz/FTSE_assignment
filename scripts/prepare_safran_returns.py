"""Download (optionally) and prepare Safran daily and weekly returns.

Run from any directory with Python 3.10+; no third-party packages required.
The saved Yahoo Finance JSON is the source of truth for exact replication.
"""

import argparse
import csv
import hashlib
import json
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "safran_yahoo_daily.json"
OUTPUT = ROOT / "data" / "processed"
URL = (
    "https://query1.finance.yahoo.com/v8/finance/chart/SAF.PA"
    "?period1=946684800&period2=1797638400&interval=1d"
    "&events=div%2Csplits&includeAdjustedClose=true"
)
FORMATION = date(2005, 5, 11)
LAST_COMPLETE_WEEK = date(2026, 12, 18)
PRICE_COLS = ("open", "high", "low", "close", "adj_close", "volume")
DAILY_FIELDS = ("date", "open", "high", "low", "close", "volume", "P_t", "p_t", "r_t", "R_t")
WEEKLY_FIELDS = (
    "week_ending", "date_t", "date_t_plus_k", "k", "P_t_plus_k", "p_t_plus_k",
    "r_t_t_plus_k", "R_t_t_plus_k",
)


def load_prices(blob):
    """Use adjusted close; reject malformed data and remove stale placeholders."""
    chart = json.loads(blob)["chart"]
    if chart.get("error"):
        raise ValueError(f"Yahoo Finance error: {chart['error']}")
    result = chart["result"][0]
    meta = result["meta"]
    if (meta["symbol"], meta["currency"], meta["dataGranularity"]) != (
        "SAF.PA", "EUR", "1d"
    ):
        raise ValueError("Wrong instrument, currency or frequency")

    timestamps = result["timestamp"]
    quotes = result["indicators"]["quote"][0]
    adjusted = result["indicators"]["adjclose"][0]["adjclose"]
    for column in (*quotes.values(), adjusted):
        if len(column) != len(timestamps):
            raise ValueError("Unequal timestamp and price array lengths")

    prices, excluded = [], []
    previous_date, previous_adjusted = None, None
    for i, timestamp in enumerate(timestamps):
        # Yahoo records sessions at 07:00 or 08:00 UTC, so the UTC date is
        # also the Europe/Paris local trading date (including DST changes).
        dt = datetime.fromtimestamp(timestamp, timezone.utc)
        day = dt.date()
        if day.weekday() > 4 or (previous_date and day <= previous_date):
            raise ValueError(f"Weekend, duplicate or out-of-order date: {day}")
        if day > LAST_COMPLETE_WEEK or dt.hour not in (7, 8):
            raise ValueError(f"Unexpected timestamp: {dt}")
        row = {"date": day, **{k: quotes[k][i] for k in ("open", "high", "low", "close", "volume")},
               "adj_close": adjusted[i]}
        if any(row[k] is None or not math.isfinite(row[k]) or row[k] <= 0
               for k in PRICE_COLS if k != "volume"):
            raise ValueError(f"Missing or non-positive price on {day}")
        volume = row["volume"]
        if volume is None or not math.isfinite(volume) or volume < 0:
            raise ValueError(f"Invalid volume on {day}")
        if volume == 0:
            if not (row["open"] == row["high"] == row["low"] == row["close"]
                    and row["adj_close"] == previous_adjusted):
                raise ValueError(f"Zero-volume row with non-stale price on {day}; inspect it")
            excluded.append(day.isoformat())
        else:
            prices.append(row)
        previous_date, previous_adjusted = day, row["adj_close"]

    if not prices or prices[-1]["date"] != LAST_COMPLETE_WEEK:
        raise ValueError("Expected the last completed trading week through 2026-12-18")
    return prices, excluded, len(timestamps)


def friday(day):
    """Label each Monday-Friday trading week by its calendar Friday."""
    return day + timedelta(days=4 - day.weekday())


def build_returns(prices):
    """Calculate decimal returns using the notation in the course slides."""
    daily = []
    previous_P, previous_p = None, None
    for price in prices:
        P_t = price["adj_close"]
        p_t = math.log(P_t)
        daily.append({**{key: price[key] for key in DAILY_FIELDS[:6]},
                      "P_t": P_t, "p_t": p_t,
                      "r_t": None if previous_p is None else p_t - previous_p,
                      "R_t": None if previous_P is None else P_t / previous_P - 1})
        previous_P, previous_p = P_t, p_t

    groups = {}
    for row in daily:
        groups.setdefault(friday(row["date"]), []).append(row)

    weekly = []
    previous_week_end = None
    max_log_error = max_simple_error = 0.0
    for week, rows in groups.items():
        last = rows[-1]
        if previous_week_end is not None:
            # Course slide: r(t,t+k) = sum_{j=1}^k r_{t+j}.
            # t is the previous week's final trading session; k is the
            # number of trading sessions in the current week.
            log_ret = math.fsum(r["r_t"] for r in rows)
            simple_ret = math.prod(1 + r["R_t"] for r in rows) - 1
            ratio = last["P_t"] / previous_week_end["P_t"]
            log_error = abs(log_ret - (last["p_t"] - previous_week_end["p_t"]))
            simple_error = abs(simple_ret - (ratio - 1))
            max_log_error = max(max_log_error, log_error)
            max_simple_error = max(max_simple_error, simple_error)
            if log_error > 1e-9 or simple_error > 1e-9:
                raise ValueError(f"Return aggregation mismatch for week ending {week}")
            weekly.append({"week_ending": week, "date_t": previous_week_end["date"],
                           "date_t_plus_k": last["date"], "k": len(rows),
                           "P_t_plus_k": last["P_t"], "p_t_plus_k": last["p_t"],
                           "r_t_t_plus_k": log_ret, "R_t_t_plus_k": simple_ret})
        # First week supplies a baseline closing price, not a complete return.
        previous_week_end = last
    if not weekly or any((b["week_ending"] - a["week_ending"]).days != 7
                         for a, b in zip(weekly, weekly[1:])):
        raise ValueError("Empty or non-consecutive weekly series")
    if any(not 1 <= r["k"] <= 5 for r in weekly):
        raise ValueError("Unexpected trading-day count in a week")
    return daily, weekly, {
        "first_price_date": daily[0]["date"].isoformat(),
        "last_price_date": daily[-1]["date"].isoformat(),
        "daily_price_observations": len(daily),
        "daily_return_observations": len(daily) - 1,
        "first_daily_return_date": daily[1]["date"].isoformat(),
        "weekly_return_observations": len(weekly),
        "first_week_ending": weekly[0]["week_ending"].isoformat(),
        "last_week_ending": weekly[-1]["week_ending"].isoformat(),
        "max_log_aggregation_error": max_log_error,
        "max_simple_aggregation_error": max_simple_error,
    }


def output_csv(path, rows, fields):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Download the fixed-range source JSON; overwrite raw snapshot")
    args = parser.parse_args()
    if args.download:
        request = Request(URL, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(request, timeout=60) as response:
            blob = response.read()
        load_prices(blob)  # Only overwrite the raw snapshot after validation.
        RAW.parent.mkdir(parents=True, exist_ok=True)
        RAW.write_bytes(blob)
    else:
        if not RAW.exists():
            parser.error(f"Missing {RAW}; run with --download or save the JSON from URL in the script.")
        blob = RAW.read_bytes()

    prices, excluded, n_raw = load_prices(blob)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    sample = [row for row in prices if row["date"] >= FORMATION]
    daily, weekly, summary = build_returns(sample)
    output_csv(OUTPUT / "safran_daily.csv", daily, DAILY_FIELDS)
    output_csv(OUTPUT / "safran_weekly.csv", weekly, WEEKLY_FIELDS)

    metadata = {
        "provider": "Yahoo Finance",
        "symbol": "SAF.PA",
        "currency": "EUR",
        "source_url": URL,
        "source_file": str(RAW.relative_to(ROOT).as_posix()),
        "source_sha256": hashlib.sha256(blob).hexdigest(),
        "raw_price_observations": n_raw,
        "excluded_zero_volume_stale_price_dates": excluded,
        "formation_date": FORMATION.isoformat(),
        "return_units": "decimal (not multiplied by 100)",
        "sample": summary,
    }
    (OUTPUT / "safran_metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"raw_price_observations": n_raw,
                      "excluded_zero_volume_rows": len(excluded),
                      "sample": summary}, indent=2))


if __name__ == "__main__":
    main()
