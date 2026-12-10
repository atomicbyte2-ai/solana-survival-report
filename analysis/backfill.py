#!/usr/bin/env python3
"""Retro cohort backfill: measure 7-day survival without waiting 7 days.

Needs COINGECKO_API_KEY (Analyst plan or above) for the onchain megafilter, which can list
Solana pools by creation age. For a sample of pools created `--min-age`..`--max-age` hours ago:
  1. megafilter (networks=solana, pool_created_hour_min/max)  -> pool list with launch time
  2. pools/{addr}/ohlcv/hour (up to 200 hourly candles)          -> USD volume history
  3. tokens/{mint}/info (CoinGecko onchain; or Solana RPC if SOLANA_RPC_URL is set) -> authorities, holders
Activity at age X = USD volume traded in the 6 hours before age X (from the candles).
Writes data/retro/<run-date>.jsonl. analysis/build.py turns it into a separate, clearly
labelled "retro cohort" curve (volume-based), next to the live liquidity-based curve.

Usage: COINGECKO_API_KEY=... python analysis/backfill.py --min-age 170 --max-age 200 --pages 10
"""
import argparse, json, os, sys, time, datetime as dt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "collector"))
import collect as C  # reuse http/cg/rpc helpers and mint_accounts

CHECKPOINTS_H = [1, 6, 24, 72, 168]


def candles(addr):
    r = C.cg(f"/networks/solana/pools/{addr}/ohlcv/hour?aggregate=1&limit=200&currency=usd")
    try:
        return r["data"]["attributes"]["ohlcv_list"] or []
    except (TypeError, KeyError):
        return []


def vol_window(cs, created_ts, age_h, span_h=6):
    hi = created_ts + age_h * 3600
    lo = hi - span_h * 3600
    return round(sum(c[5] or 0 for c in cs if lo <= c[0] < hi), 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-age", type=float, default=170)
    ap.add_argument("--max-age", type=float, default=200)
    ap.add_argument("--pages", type=int, default=2)
    ap.add_argument("--min-reserve", type=float, default=0)
    a = ap.parse_args()
    if not C.KEY:
        sys.exit("COINGECKO_API_KEY is required for the megafilter endpoint (Analyst plan+).")
    t0 = C.now()
    out_dir = C.DATA / "retro"
    seen = {r["pool"] for r in C.read_jsonl(out_dir, 60)}
    # Sample evenly across the age window: one narrow slice per hour, `--pages` pages each
    # (megafilter sorts newest-first, so a single wide query would only cover a few minutes).
    pools = []
    h = a.min_age
    while h < a.max_age:
        for page in range(1, a.pages + 1):
            q = (f"/pools/megafilter?networks=solana&page={page}&sort=pool_created_at_desc"
                 f"&pool_created_hour_min={h:.2f}&pool_created_hour_max={h + 1:.2f}"
                 f"&include=base_token,quote_token,dex")
            if a.min_reserve:
                q += f"&reserve_in_usd_min={a.min_reserve}"
            r = C.cg(q)
            data = (r or {}).get("data") or []
            if not data:
                break
            toks = {i["id"]: i["attributes"] for i in r.get("included", []) if i["type"] == "token"}
            for p in data:
                at = p["attributes"]
                if at["address"] in seen or any(x["pool"] == at["address"] for x in pools):
                    continue
                base = C.rel_id(p, "base_token") or ""
                pools.append({"pool": at["address"], "mint": base.split("_", 1)[-1],
                              "symbol": toks.get(base, {}).get("symbol"), "dex": C.rel_id(p, "dex") or "",
                              "pool_created_at": at.get("pool_created_at"), "now": C.pool_metrics(p)})
        h += 1
    print(f"retro pools: {len(pools)}")
    accts = C.mint_accounts(sorted({p["mint"] for p in pools if p["mint"]})) if pools else {}
    rows = []
    for p in pools:
        created = C.parse(p["pool_created_at"]).timestamp()
        cs = candles(p["pool"])
        v1 = vol_window(cs, created, 1)
        acc = accts.get(p["mint"])
        ti = None
        if v1 >= 1000:  # only traded pools need launch features (saves API calls)
            ti = C.token_info(p["mint"])
            acc = acc or C.account_from_info(ti)
        rows.append({"token_info": ti,**p, "backfilled_at": C.iso(t0),
                     "age_h": round((t0.timestamp() - created) / 3600, 2),
                     "launchpad": C.launchpad_from_mint(p["mint"]),
                     "mint_account": acc,
                     "candles": len(cs),
                     "first_candle_vol": round(sum(c[5] or 0 for c in cs if c[0] < created + 3600), 2),
                     "vol6h_at": {str(h): vol_window(cs, created, h) for h in CHECKPOINTS_H}})
    C.append(out_dir, rows)
    print(json.dumps({"retro_rows": len(rows), "seconds": round((C.now() - t0).total_seconds(), 1)}))


if __name__ == "__main__":
    main()
