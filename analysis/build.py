#!/usr/bin/env python3
"""Build docs/data/summary.json from collected snapshots (data/pools, data/checks).

Survival definition (per checkpoint):
  alive  = pool still returned by the API AND liquidity >= $1,000 AND >= 10 trades in the last 6h
  rugged = launch liquidity was >= $1,000 and liquidity fell by >= 90%
Every number here is computed from the JSONL files in data/; nothing is estimated.
"""
import json, statistics, datetime as dt
from collections import defaultdict, Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "docs" / "data"
CHECKPOINTS = [1, 6, 24, 72, 168]
MIN_LIQ, MIN_TX6 = 1000.0, 10
MIN_GROUP = 15  # smallest group shown in breakdowns


def load(folder):
    rows = []
    for fp in sorted((DATA / folder).glob("*.jsonl")):
        rows += [json.loads(l) for l in fp.read_text().splitlines() if l.strip()]
    return rows


def alive(m):
    return bool(m) and (m.get("reserve_usd") or 0) >= MIN_LIQ and (m.get("tx_h6") or 0) >= MIN_TX6


def pct(a, b):
    return round(100.0 * a / b, 1) if b else None


def med(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 2) if xs else None


def main():
    pools = {p["pool"]: p for p in load("pools")}
    checks = defaultdict(dict)
    for c in load("checks"):
        if c["pool"] in pools:
            checks[c["pool"]][c["checkpoint_h"]] = c

    # only pools that had a real market at launch-ish: liquidity >= $1k at first sight or at 1h
    def launched(p):
        l = (p.get("launch") or {}).get("reserve_usd") or 0
        c1 = (checks[p["pool"]].get(1) or {}).get("metrics") or {}
        return max(l, c1.get("reserve_usd") or 0) >= MIN_LIQ

    universe = [p for p in pools.values()]
    traded = [p for p in universe if launched(p)]

    # survival curve
    curve = []
    for cp in CHECKPOINTS:
        n = a = rug = 0
        for p in traded:
            c = checks[p["pool"]].get(cp)
            if not c:
                continue
            n += 1
            m = c.get("metrics")
            if alive(m):
                a += 1
            peak = max((p.get("launch") or {}).get("reserve_usd") or 0,
                       *[((checks[p["pool"]].get(k) or {}).get("metrics") or {}).get("reserve_usd") or 0 for k in CHECKPOINTS if k < cp] or [0])
            now_liq = (m or {}).get("reserve_usd") or 0
            if peak >= MIN_LIQ and now_liq <= 0.1 * peak:
                rug += 1
        curve.append({"h": cp, "checked": n, "alive": a, "alive_pct": pct(a, n), "rugged_pct": pct(rug, n)})

    best_cp = max([c["h"] for c in curve if c["checked"] >= MIN_GROUP] or [1])

    def group_survival(keyfn, cp):
        g = defaultdict(lambda: [0, 0])
        for p in traded:
            c = checks[p["pool"]].get(cp)
            if not c:
                continue
            k = keyfn(p)
            g[k][0] += 1
            g[k][1] += alive(c.get("metrics"))
        rows = [{"group": k, "checked": n, "alive": a, "alive_pct": pct(a, n)} for k, (n, a) in g.items() if n >= MIN_GROUP]
        return sorted(rows, key=lambda r: -r["alive_pct"])

    acc = lambda p: p.get("mint_account") or {}
    ti = lambda p: p.get("token_info") or {}
    flag_defs = {
        "Mint authority still live": lambda p: acc(p).get("mint_authority_live") is True,
        "Freeze authority still live": lambda p: acc(p).get("freeze_authority_live") is True,
        "Token-2022 mint": lambda p: acc(p).get("program") == "token-2022",
        "Dev holds > 10% at launch": lambda p: (ti(p).get("dev_holding_pct") or 0) > 10,
        "No website / X / Telegram": lambda p: bool(ti(p)) and not (ti(p).get("has_website") or ti(p).get("has_twitter") or ti(p).get("has_telegram")),
        "Launch liquidity < $5k": lambda p: ((p.get("launch") or {}).get("reserve_usd") or 0) < 5000,
    }
    flags = []
    for name, fn in flag_defs.items():
        share = pct(sum(1 for p in universe if fn(p)), len(universe))
        w = [0, 0]; wo = [0, 0]
        for p in traded:
            c = checks[p["pool"]].get(best_cp)
            if not c:
                continue
            tgt = w if fn(p) else wo
            tgt[0] += 1; tgt[1] += alive(c.get("metrics"))
        flags.append({"flag": name, "share_of_new_tokens_pct": share,
                      "with": {"checked": w[0], "alive_pct": pct(w[1], w[0])},
                      "without": {"checked": wo[0], "alive_pct": pct(wo[1], wo[0])}})

    # survivors watchlist: alive at their latest checkpoint >= 24h
    watch = []
    for p in traded:
        cs = checks[p["pool"]]
        later = [k for k in cs if k >= 24]
        if not later:
            continue
        k = max(later)
        c = cs[k]
        m = c.get("metrics")
        if not alive(m):
            continue
        h = c.get("holders") or {}
        ma = c.get("mint_account") or acc(p)
        watch.append({
            "symbol": p.get("symbol"), "name": p.get("name"), "pool": p["pool"], "mint": p["mint"],
            "dex": p.get("dex"), "age_checkpoint_h": k, "liquidity_usd": round(m["reserve_usd"]),
            "fdv_usd": round(m.get("fdv_usd") or 0), "vol_h24": round(m.get("vol_h24") or 0), "tx_h24": m.get("tx_h24"),
            "launch_liquidity_usd": round((p.get("launch") or {}).get("reserve_usd") or 0),
            "mint_authority_live": ma.get("mint_authority_live"), "freeze_authority_live": ma.get("freeze_authority_live"),
            "top10_pct": h.get("top10_pct"), "dev_holding_pct": ti(p).get("dev_holding_pct"),
        })
    watch.sort(key=lambda r: (-r["age_checkpoint_h"], -r["liquidity_usd"]))

    # concentration among 24h survivors
    conc = [((checks[p["pool"]].get(24) or {}).get("holders") or {}).get("top10_pct") for p in traded]
    per_day = Counter((p.get("pool_created_at") or p["first_seen_at"])[:10] for p in universe)
    dex_mix = Counter(p.get("dex") for p in universe)
    first = min((p["first_seen_at"] for p in universe), default=None)
    last_run = json.loads((DATA / "last_run.json").read_text()) if (DATA / "last_run.json").exists() else {}

    # retro cohort (analysis/backfill.py): volume-based activity reconstructed from hourly candles
    retro_rows = {r["pool"]: r for r in load("retro")} if (DATA / "retro").exists() else {}
    RETRO_MIN_VOL = 1000.0
    rtraded = [r for r in retro_rows.values()
               if ((r.get("vol6h_at") or {}).get("1") or 0) >= RETRO_MIN_VOL]
    retro_curve = []
    for cp in CHECKPOINTS:
        elig = [r for r in rtraded if (r.get("age_h") or 0) >= cp]
        act = sum(1 for r in elig if ((r.get("vol6h_at") or {}).get(str(cp)) or 0) >= RETRO_MIN_VOL)
        retro_curve.append({"h": cp, "checked": len(elig), "alive": act, "alive_pct": pct(act, len(elig))})
    def retro_groups(rows, keyfn, cp=168):
        g = defaultdict(lambda: [0, 0])
        for r in rows:
            if (r.get("age_h") or 0) < cp:
                continue
            k = keyfn(r)
            g[k][0] += 1
            g[k][1] += ((r.get("vol6h_at") or {}).get(str(cp)) or 0) >= RETRO_MIN_VOL
        out = [{"group": k, "checked": n, "alive": a2, "alive_pct": pct(a2, n)} for k, (n, a2) in g.items() if n >= MIN_GROUP]
        return sorted(out, key=lambda x: -(x["alive_pct"] or 0))

    retro = {
        "definition": f"active = >= ${int(RETRO_MIN_VOL):,} USD volume in the 6h before that age (hourly candles); "
                      f"universe = pools that traded >= ${int(RETRO_MIN_VOL):,} in their first hour (so 1h = 100% by construction)",
        "pools_sampled": len(retro_rows), "pools_traded": len(rtraded),
        "created_between": [min((r["pool_created_at"] for r in retro_rows.values()), default=None),
                            max((r["pool_created_at"] for r in retro_rows.values()), default=None)],
        "curve": retro_curve,
        "mint_authority_live_pct": pct(sum(1 for r in rtraded if (r.get("mint_account") or {}).get("mint_authority_live")), len(rtraded)),
        # same liquidity-based definition as the live curve, measured at backfill time (~7-8 days old)
        "alive_now_pct": pct(sum(1 for r in rtraded if alive(r.get("now"))), len(rtraded)),
        "median_age_h": med([r.get("age_h") for r in rtraded]),
        "by_dex_7d": retro_groups(rtraded, lambda r: r.get("dex") or "?"),
        "by_launchpad_7d": retro_groups(rtraded, lambda r: r.get("launchpad") or "?"),
    }

    summary = {
        "retro": retro,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "collecting_since": first, "last_run": last_run,
        "definitions": {"alive": f"liquidity >= ${int(MIN_LIQ):,} and >= {MIN_TX6} trades in the last 6h",
                        "rugged": "liquidity fell >= 90% from its launch/peak level (launch >= $1k)",
                        "traded": f"pool reached >= ${int(MIN_LIQ):,} liquidity at launch or by the 1h check"},
        "totals": {"pools_seen": len(universe), "tokens_seen": len({p['mint'] for p in universe}),
                   "pools_with_real_liquidity": len(traded), "checks": sum(len(v) for v in checks.values())},
        "survival_curve": curve, "breakdown_checkpoint_h": best_cp,
        "by_dex": group_survival(lambda p: p.get("dex") or "unknown", best_cp),
        "by_quote": group_survival(lambda p: p.get("quote") or "?", best_cp),
        "by_launch_liquidity": group_survival(lambda p: (lambda l: "< $5k" if l < 5000 else "$5k-$25k" if l < 25000 else "$25k-$100k" if l < 100000 else ">= $100k")((p.get("launch") or {}).get("reserve_usd") or 0), best_cp),
        "risk_flags": flags,
        "survivor_top10_holder_median_pct": med(conc),
        "new_pools_per_day": dict(sorted(per_day.items())),
        "dex_mix": dict(dex_mix.most_common(10)),
        "survivors": watch[:50],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary["totals"]), "curve:", [(c["h"], c["checked"], c["alive_pct"]) for c in curve])


if __name__ == "__main__":
    main()
