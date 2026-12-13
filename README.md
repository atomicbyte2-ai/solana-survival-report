# Solana Survival Report

**How long do new Solana tokens actually live?** An hourly, open-data report that captures newly created Solana pools, reads each token's mint account on Solana, and re-checks every pool at **1h, 6h, 24h, 72h and 7 days** to measure which ones survive, which get rugged, and which red flags actually predict death.

Live dashboard: **https://atomicbyte2-ai.github.io/solana-survival-report/**

> Built for the Long Tail hackathon (Analytics, Data & Media track). Built from 10 Dec 2026.

## Screenshots

![Dashboard overview and survival curve](docs/screenshots/01-overview-survival-curve.png)
*Overview: 8,056 new pools captured, survival curve and 7-day headline. On-chain data powered by GeckoTerminal (CoinGecko API).*

![7-day retro cohort](docs/screenshots/02-seven-day-retro-cohort.png)
*7-day retro cohort (581 pools): 18.6% active at 6h, 5.3% at 24h, 1.5% at 72h, 0.9% at 7 days. On-chain data powered by GeckoTerminal (CoinGecko API).*

![Red flags and survival by DEX](docs/screenshots/03-red-flags-and-dex.png)
*Red flags and survival by DEX / launch liquidity at 24h. On-chain data powered by GeckoTerminal (CoinGecko API).*

![Survivors watchlist](docs/screenshots/04-survivors-watchlist.png)
*Survivors watchlist: pools still alive at 24h+, with mint/freeze authority and top-10 holder share. On-chain data powered by GeckoTerminal (CoinGecko API).*

## Latest findings (snapshot 2026-12-13 10:40 UTC, updates hourly)

- **8,056** new Solana pools captured since 2026-12-10 14:55 UTC; **5,120** reached $1k+ liquidity; **20,406** survival checks run.
- Live cohort survival (alive = $1k+ liquidity and 10+ trades in last 6h): **54.1% at 1h** (n=4,987), **15.9% at 6h** (n=4,610), **1.0% at 24h** (n=3,316). Rug rate (liquidity down 90%+ from launch/peak): 12.0% / 10.0% / 10.3% at 1h / 6h / 24h. The live 72h checkpoint fills in as the first cohorts age past 3 days.
- Retro cohort (581 pools created 2026-12-02 to 2026-12-03 that traded $1k+ in their first hour, rebuilt via CoinGecko megafilter + hourly OHLCV): **18.6% active at 6h, 5.3% at 24h, 1.5% at 72h, 0.9% at 7 days** — i.e. 99% inactive by day 7.
- At 24h, pools with no website/X/Telegram survived at **0.3%** (n=1,473) vs **1.6%** with socials (n=1,843); launch liquidity under $5k survived at **0.8%** (n=2,891) vs **2.6%** at $5k+ (n=425) and **17.4%** at $100k+ (n=23). PumpSwap pools survived best among large venues at 24h (**2.8%**, n=246) vs pump.fun **0.8%** (n=2,834).
- No captured token still had a live mint or freeze authority in the 24h cohort (0.0% share), so those flags do not separate survivors in this sample; Token-2022 mints were 1.3% of new tokens and none of the 65 checked was alive at 24h.


## What it answers

- **Survival curve.** Of new pools that reached real liquidity ($1k+), what share is still alive after 1h, 6h, 24h, 72h and 7d? (alive = liquidity ≥ $1,000 and ≥ 10 trades in the last 6h)
- **Rug rate.** What share lost 90%+ of their launch/peak liquidity?
- **Do red flags matter?** Survival with vs without each flag: live mint authority, live freeze authority, Token-2022 mint, dev holding > 10% at launch, no website/X/Telegram, thin launch liquidity.
- **Which venues survive?** Survival by DEX/launchpad (PumpSwap, Meteora DBC, Raydium…), by quote token, and by launch liquidity.
- **Survivors watchlist.** Pools still alive at 24h+ with their on-chain authority flags and top-10 holder share.

Every number is computed from snapshots committed in [`data/`](data/). Nothing is estimated or hand-entered.

## How it works

```
GitHub Actions (hourly)
  └─ collector/collect.py
       1. CoinGecko onchain: newest Solana pools        → data/pools/YYYY-MM-DD.jsonl
       2. CoinGecko onchain: token info                  (Solana mint / freeze authority, holders, dev %, socials)
       3. optional Solana RPC (SOLANA_RPC_URL)           (mint account + largest holders read directly)
       4. Re-check pools that hit a 1h/6h/24h/72h/7d age → data/checks/YYYY-MM-DD.jsonl
          (+ at 24h/7d: mint / freeze authority again and top-10 holder share)
  └─ analysis/backfill.py (on demand, Analyst plan)
       megafilter: Solana pools created ~7-8 days ago (sampled per hour slice)
       + hourly OHLCV candles → activity at 1h/6h/24h/72h/7d    → data/retro/YYYY-MM-DD.jsonl
  └─ analysis/build.py → docs/data/summary.json
GitHub Pages serves docs/index.html (static, no backend)
```

## How CoinGecko API is used

CoinGecko onchain data is the backbone of the report:

| Endpoint | Used for |
|---|---|
| `GET /networks/solana/new_pools` | Discover newly created Solana pools every hour (pool, DEX, base/quote token, launch liquidity, volume, trades). |
| `GET /networks/solana/pools/multi/{addresses}` | Batch re-check up to 30 pools at each survival checkpoint (liquidity, FDV, volume, buys/sells). |
| `GET /networks/solana/tokens/{address}/info` | Launch features per token: mint / freeze authority, holder count and top-10 distribution, developer holding %, website/X/Telegram presence, GT score, honeypot flag, launchpad graduation. |
| `GET /pools/megafilter` (Analyst+) | Retro cohort: list Solana pools by creation age (`pool_created_hour_min/max`) to measure 7-day survival without waiting a week. |
| `GET /networks/solana/pools/{address}/ohlcv/hour` | Hourly USD volume history for each retro pool → was it still trading at 6h, 24h, 72h, 7d? |

Without a key the collector uses the public GeckoTerminal API (CoinGecko's onchain data, ~30 calls/min). Setting `COINGECKO_API_KEY` switches the same paths to `https://pro-api.coingecko.com/api/v3/onchain` with the `x-cg-pro-api-key` header for higher limits.

## How Solana is used

The whole report is about Solana: every row is a Solana DEX pool and every token is a Solana SPL / Token-2022 mint.

- **Solana onchain pools.** New pools on PumpSwap, pump.fun bonding curves, Raydium, Meteora (DBC / DLMM / DAMM), Orca and others, read from CoinGecko's onchain Solana network (`networks/solana`), re-checked as they age.
- **Mint-account risk flags.** For every token the report records whether the **mint authority** (more supply can be printed) and **freeze authority** (holders can be frozen) are still live, and whether it is a **Token-2022** mint. These are Solana mint-account fields, read at launch and again at 24h and 7 days so the report sees which teams revoke later.
- **Holder concentration.** Top-10 holder share of the token supply at 24h and 7 days.
- **Optional direct RPC mode.** Set `SOLANA_RPC_URL` to your own RPC endpoint and the collector reads the mint accounts itself (`getMultipleAccounts`, jsonParsed) and computes top-10 holders with `getTokenLargestAccounts`, excluding token accounts owned by the pool. Without it, the same Solana fields come from CoinGecko's onchain token info.

## Run it yourself

Requirements: Python 3.10+ (standard library only, no `pip install`). A CoinGecko API key is recommended (the retro backfill needs Analyst plan or above).

```bash
git clone https://github.com/atomicbyte2-ai/solana-survival-report
cd solana-survival-report
cp .env.example .env          # optional: add COINGECKO_API_KEY / SOLANA_RPC_URL
set -a; . ./.env; set +a      # load the optional settings
python collector/collect.py   # one snapshot (≈1–3 min on the public API)
python analysis/backfill.py --min-age 170 --max-age 194   # optional: 7-day retro cohort (needs key)
python analysis/build.py      # rebuild docs/data/summary.json
python -m http.server -d docs 8000   # open http://localhost:8000
```

To run your own hourly copy, fork the repo, enable Actions and Pages (branch `main`, folder `/docs`), and optionally add a `COINGECKO_API_KEY` repository secret. Never commit real keys.

## Methodology and limits

- **Sample, not census.** Each run records the newest pools the API lists at that moment (`NEW_POOL_PAGES` × 20). Busy hours produce more launches than are captured.
- **Checkpoints are approximate.** Re-checks run on the first hourly run after a pool reaches each age; the exact age is stored (`age_h`).
- **"Traded" universe.** Survival is measured only for pools that reached ≥ $1,000 liquidity at launch or by the 1h check; zero-liquidity bonding-curve stubs are counted but excluded from the survival rates.
- Breakdown tables only show groups with 15+ checked pools.
- Not financial advice. Survival is not safety.

## Data attribution

On-chain data powered by [GeckoTerminal](https://www.geckoterminal.com/?utm_source=solana-survival-report&utm_medium=referral) via the [CoinGecko API](https://www.coingecko.com/en/api?utm_source=solana-survival-report&utm_medium=referral). The dashboard shows the GeckoTerminal logo next to every data section, per the CoinGecko attribution guide. Not affiliated with or endorsed by CoinGecko.

## License

MIT
