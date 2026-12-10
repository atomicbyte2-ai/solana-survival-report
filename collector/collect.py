#!/usr/bin/env python3
"""Solana Survival Report - snapshot collector.

Each run:
  1. records the newest Solana pools (CoinGecko onchain / GeckoTerminal API),
  2. reads each new token's mint account on Solana (mint/freeze authority, supply)
     and CoinGecko token info (dev holding %, socials, launchpad),
  3. re-checks previously seen pools at fixed ages (1h, 6h, 24h, 72h, 168h)
     and records liquidity / volume / trades so survival can be measured.

Stdlib only. Set COINGECKO_API_KEY to use the CoinGecko Pro onchain endpoints
(pro-api.coingecko.com/api/v3/onchain) instead of the public GeckoTerminal API.
"""
import json, os, sys, time, urllib.request, urllib.error, datetime as dt
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
KEY = os.environ.get("COINGECKO_API_KEY", "").strip()
if KEY:
    CG_BASE = "https://pro-api.coingecko.com/api/v3/onchain"
    CG_HEADERS = {"x-cg-pro-api-key": KEY}
    CG_SPACING = float(os.environ.get("CG_SPACING", "0.25"))
else:
    CG_BASE = "https://api.geckoterminal.com/api/v2"
    CG_HEADERS = {}
    CG_SPACING = 2.2  # public API: ~30 calls/min
RPC = os.environ.get("SOLANA_RPC_URL", "").strip()  # optional: your own RPC for direct mint-account reads
NEW_POOL_PAGES = int(os.environ.get("NEW_POOL_PAGES") or (10 if KEY else 3))  # 20 pools per page
CHECKPOINTS_H = [1, 6, 24, 72, 168]
TRACK_DAYS = 8
UA = {"User-Agent": "solana-survival-report/1.0 (+github)", "Accept": "application/json"}

_last_cg = 0.0


def now():
    return dt.datetime.now(dt.timezone.utc)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(s):
    return dt.datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc)


STOPPED = set()  # hosts that answered HTTP 429: no more calls to them this run


def http(url, data=None, headers=None, tries=4):
    host = url.split("/")[2]
    if host in STOPPED:
        return None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={**UA, **(headers or {})})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code == 429:  # rate limited: stop using this provider for the rest of the run
                print(f"  http 429 from {host}: no more calls to it this run", file=sys.stderr)
                STOPPED.add(host)
                return None
            wait = 3 * (i + 1)
            print(f"  http {e.code} {url[:90]} retry in {wait}s", file=sys.stderr)
            time.sleep(wait)
        except Exception as e:  # network hiccup
            print(f"  err {e} {url[:90]}", file=sys.stderr)
            time.sleep(3 * (i + 1))
    return None


def cg(path):
    global _last_cg
    gap = time.time() - _last_cg
    if gap < CG_SPACING:
        time.sleep(CG_SPACING - gap)
    _last_cg = time.time()
    return http(CG_BASE + path, headers=CG_HEADERS)


def rpc(method, params):
    if not RPC:
        return None
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    time.sleep(0.4)
    r = http(RPC, data=body, headers={"Content-Type": "application/json"})
    return (r or {}).get("result")


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def pool_metrics(p):
    a = p["attributes"]
    tx = a.get("transactions") or {}
    vol = a.get("volume_usd") or {}
    def txn(k):
        t = tx.get(k) or {}
        return (t.get("buys") or 0) + (t.get("sells") or 0)
    return {
        "reserve_usd": f(a.get("reserve_in_usd")),
        "fdv_usd": f(a.get("fdv_usd")),
        "price_usd": f(a.get("base_token_price_usd")),
        "vol_h1": f(vol.get("h1")), "vol_h6": f(vol.get("h6")), "vol_h24": f(vol.get("h24")),
        "tx_h1": txn("h1"), "tx_h6": txn("h6"), "tx_h24": txn("h24"),
        "locked_liq_pct": f(a.get("locked_liquidity_percentage")),
    }


def rel_id(p, name):
    try:
        return p["relationships"][name]["data"]["id"]
    except (KeyError, TypeError):
        return None


def launchpad_from_mint(mint):
    for suf, lp in (("pump", "pump.fun"), ("bonk", "letsbonk"), ("moon", "moonshot"), ("bags", "bags"), ("BAGS", "bags")):
        if mint.endswith(suf):
            return lp
    return "other"


def read_jsonl(folder, days):
    out = []
    cutoff = (now() - dt.timedelta(days=days)).date()
    if not folder.exists():
        return out
    for fp in sorted(folder.glob("*.jsonl")):
        try:
            if dt.date.fromisoformat(fp.stem) < cutoff:
                continue
        except ValueError:
            continue
        for line in fp.read_text().splitlines():
            if line.strip():
                out.append(json.loads(line))
    return out


def append(folder, rows):
    if not rows:
        return
    folder.mkdir(parents=True, exist_ok=True)
    fp = folder / f"{now().date().isoformat()}.jsonl"
    with fp.open("a") as fh:
        for r in rows:
            fh.write(json.dumps(r, separators=(",", ":")) + "\n")


def mint_accounts(mints):
    """Read SPL mint accounts on Solana: authorities, supply, token program."""
    out = {}
    for i in range(0, len(mints), 100):
        chunk = mints[i:i + 100]
        res = rpc("getMultipleAccounts", [chunk, {"encoding": "jsonParsed"}])
        vals = (res or {}).get("value") or [None] * len(chunk)
        for m, acc in zip(chunk, vals):
            if not acc:
                out[m] = None
                continue
            try:
                info = acc["data"]["parsed"]["info"]
                exts = [e.get("extension") for e in info.get("extensions", [])]
                out[m] = {
                    "mint_authority_live": info.get("mintAuthority") is not None,
                    "freeze_authority_live": info.get("freezeAuthority") is not None,
                    "supply": info.get("supply"), "decimals": info.get("decimals"),
                    "program": "token-2022" if acc.get("owner", "").startswith("TokenzQd") else "spl-token",
                    "extensions": exts,
                }
            except (KeyError, TypeError):
                out[m] = None
    return out


def holder_concentration(mint, pool_addr, supply, decimals):
    """Top-10 holder share on Solana, excluding token accounts owned by the pool itself."""
    res = rpc("getTokenLargestAccounts", [mint, {"commitment": "confirmed"}])
    accs = (res or {}).get("value") or []
    if not accs or not supply:
        return None
    addrs = [a["address"] for a in accs]
    owners = rpc("getMultipleAccounts", [addrs, {"encoding": "jsonParsed"}])
    owner_of = {}
    for a, v in zip(addrs, (owners or {}).get("value") or []):
        try:
            owner_of[a] = v["data"]["parsed"]["info"]["owner"]
        except (KeyError, TypeError):
            owner_of[a] = None
    total = int(supply)
    kept = [int(a["amount"]) for a in accs if owner_of.get(a["address"]) != pool_addr]
    pool_held = sum(int(a["amount"]) for a in accs if owner_of.get(a["address"]) == pool_addr)
    return {
        "top1_pct": round(100 * (kept[0] if kept else 0) / total, 2),
        "top10_pct": round(100 * sum(kept[:10]) / total, 2),
        "pool_held_pct": round(100 * pool_held / total, 2),
    }


def token_info(mint):
    r = cg(f"/networks/solana/tokens/{mint}/info")
    if not r:
        return None
    a = r["data"]["attributes"]
    lp = a.get("launchpad_details") or {}
    return {
        "gt_score": f(a.get("gt_score")),
        "dev_holding_pct": f(a.get("developer_holding_percentage")),
        "has_website": bool(a.get("websites")),
        "has_twitter": bool(a.get("twitter_handle")),
        "has_telegram": bool(a.get("telegram_handle")),
        "categories": a.get("categories") or [],
        "is_honeypot": a.get("is_honeypot"),
        "launchpad_completed": lp.get("completed"),
        # Solana mint-account fields as reported by CoinGecko onchain ("yes"/"no")
        "mint_authority": a.get("mint_authority"),
        "freeze_authority": a.get("freeze_authority"),
        "holders_count": (a.get("holders") or {}).get("count"),
        "holders_distribution": (a.get("holders") or {}).get("distribution_percentage"),
    }


def yn(v):
    return {"yes": True, "no": False}.get(str(v).lower()) if v is not None else None


def account_from_info(ti):
    """Mint/freeze authority from CoinGecko token info when no Solana RPC is configured."""
    if not ti or (ti.get("mint_authority") is None and ti.get("freeze_authority") is None):
        return None
    return {"mint_authority_live": yn(ti.get("mint_authority")),
            "freeze_authority_live": yn(ti.get("freeze_authority")), "source": "coingecko"}


def main():
    t0 = now()
    known = {r["pool"]: r for r in read_jsonl(DATA / "pools", TRACK_DAYS + 1)}
    done = {(c["pool"], c["checkpoint_h"]) for c in read_jsonl(DATA / "checks", TRACK_DAYS + 1)}

    # 1) newest pools
    fresh = []
    for page in range(1, NEW_POOL_PAGES + 1):
        r = cg(f"/networks/solana/new_pools?page={page}&include=base_token,quote_token,dex")
        if not r:
            break
        toks = {i["id"]: i["attributes"] for i in r.get("included", []) if i["type"] == "token"}
        for p in r.get("data", []):
            a = p["attributes"]
            addr = a["address"]
            if addr in known or any(x["pool"] == addr for x in fresh):
                continue
            base = rel_id(p, "base_token") or ""
            quote = rel_id(p, "quote_token") or ""
            mint = base.split("_", 1)[-1]
            bt = toks.get(base, {})
            fresh.append({
                "pool": addr, "mint": mint,
                "symbol": bt.get("symbol"), "name": bt.get("name"),
                "quote": (toks.get(quote, {}) or {}).get("symbol") or quote.split("_", 1)[-1],
                "dex": (rel_id(p, "dex") or ""),
                "launchpad": launchpad_from_mint(mint),
                "pool_created_at": a.get("pool_created_at"),
                "first_seen_at": iso(t0),
                "launch": pool_metrics(p),
            })
    print(f"new pools: {len(fresh)}")

    # 2) Solana mint accounts + CoinGecko token info for the new tokens
    mints = sorted({p["mint"] for p in fresh if p["mint"]})
    accounts = mint_accounts(mints) if mints else {}
    info_cache = {}
    for p in fresh:
        if p["mint"] not in info_cache:
            info_cache[p["mint"]] = token_info(p["mint"])
        p["token_info"] = info_cache[p["mint"]]
        p["mint_account"] = accounts.get(p["mint"]) or account_from_info(p["token_info"])
    append(DATA / "pools", fresh)
    for p in fresh:
        known[p["pool"]] = p

    # 3) checkpoint re-checks
    due = []
    for addr, p in known.items():
        created = parse(p.get("pool_created_at") or p["first_seen_at"])
        age_h = (t0 - created).total_seconds() / 3600
        for cp in CHECKPOINTS_H:
            if age_h >= cp and (addr, cp) not in done:
                due.append((addr, cp, age_h))
                break  # one checkpoint per pool per run (the earliest outstanding)
    print(f"checkpoints due: {len(due)}")
    checks = []
    addrs = list(dict.fromkeys(a for a, _, _ in due))
    snap = {}
    for i in range(0, len(addrs), 30):
        chunk = addrs[i:i + 30]
        r = cg(f"/networks/solana/pools/multi/{','.join(chunk)}")
        for p in (r or {}).get("data", []):
            snap[p["attributes"]["address"]] = pool_metrics(p)
    need_auth = [known[a]["mint"] for a, cp, _ in due if cp in (24, 168)]
    auth = mint_accounts(sorted(set(need_auth))) if need_auth else {}
    for addr, cp, age_h in due:
        p = known[addr]
        m = snap.get(addr)
        row = {"pool": addr, "checkpoint_h": cp, "checked_at": iso(t0),
               "age_h": round(age_h, 2), "found": m is not None, "metrics": m}
        if cp in (24, 168):
            acc = p.get("mint_account") or {}
            if auth.get(p["mint"]):
                row["mint_account"] = auth[p["mint"]]
                if m and (m.get("reserve_usd") or 0) >= 1000 and acc.get("supply"):
                    row["holders"] = holder_concentration(p["mint"], addr, acc["supply"], acc.get("decimals"))
            elif m and (m.get("reserve_usd") or 0) >= 1000:
                ti = token_info(p["mint"])  # refresh authorities + holder distribution from CoinGecko
                row["mint_account"] = account_from_info(ti)
                dist = (ti or {}).get("holders_distribution") or {}
                row["holders"] = {"top10_pct": f(dist.get("top_10")), "count": (ti or {}).get("holders_count"),
                                  "distribution": dist, "source": "coingecko"}
        checks.append(row)
    append(DATA / "checks", checks)

    meta = {"last_run_at": iso(now()), "source": "coingecko-pro" if KEY else "geckoterminal-public",
            "new_pools": len(fresh), "checks": len(checks), "seconds": round((now() - t0).total_seconds(), 1)}
    (DATA / "last_run.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
