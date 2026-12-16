"""Compare the nowcast with market-implied CPI (fixings / ZC swaps) if data/manual/ has been filled in.

Nothing runs on made-up numbers: if the CSVs are empty this says so and stops.
"""
import json

import pandas as pd

from src.config import DATA_MANUAL, OUTPUTS


def load_fixings():
    p = DATA_MANUAL / "cpi_fixings.csv"
    df = pd.read_csv(p) if p.exists() else pd.DataFrame()
    return df.dropna(subset=["nsa_index_fixing"]) if len(df) else df


def compare():
    fx = load_fixings()
    if fx.empty:
        print("data/manual/cpi_fixings.csv is empty: no market comparison (fill it from Bloomberg to enable).")
        return None
    live = json.loads((OUTPUTS / "nowcast_live.json").read_text())
    rows = []
    for _, r in fx.iterrows():
        month = str(r["fixing_month"])[:7]
        if month == live["target_month"]:
            ours, sigma, prev = live["nsa_level"], live["sigma_nsa_level"], live["nsa_prev"]
        elif month == live["next_month"]:
            ours, sigma, prev = live["nsa_level2"], live["sigma_nsa_level2"], live["nsa_level"]
        else:
            continue
        rows.append({"quote_date": r["quote_date"], "fixing_month": month, "market": r["nsa_index_fixing"],
                     "nowcast": ours, "diff_index_pts": ours - r["nsa_index_fixing"],
                     "diff_in_sigmas": (ours - r["nsa_index_fixing"]) / sigma,
                     "market_implied_nsa_mm_pct": (r["nsa_index_fixing"] / prev - 1) * 100,
                     "nowcast_nsa_mm_pct": (ours / prev - 1) * 100})
    out = pd.DataFrame(rows)
    out.to_csv(OUTPUTS / "nowcast_vs_fixings.csv", index=False)
    print(out.round(3).to_string())
    return out


if __name__ == "__main__":
    compare()
