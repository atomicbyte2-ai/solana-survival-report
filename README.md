# Solana Survival Report

**How long do new Solana tokens actually live?** An hourly, open-data report that captures newly created Solana pools, reads each token's mint account on Solana, and re-checks every pool at **1h, 6h, 24h, 72h and 7 days** to measure which ones survive, which get rugged, and which red flags actually predict death.

Live dashboard: **https://atomicbyte2-ai.github.io/solana-survival-report/**

> Built for the Long Tail hackathon (Analytics, Data & Media track). Built from 10 Dec 2026.

<!-- SCREENSHOTS -->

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
       2. Solana RPC: read each token's mint account     (mint / freeze authority, supply, Token-2022)
       3. CoinGecko onchain: token info                  (dev holding %, socials, launchpad)
       4. Re-check pools that hit a 1h/6h/24h/72h/7d age → data/checks/YYYY-MM-DD.jsonl
          (+ at 24h/7d: mint authorities again and top-10 holder share via Solana RPC)
  └─ analysis/build.py → docs/data/summary.json
GitHub Pages serves docs/index.html (static, no backend)
```

## How CoinGecko API is used

CoinGecko onchain data is the backbone of the report:

| Endpoint | Used for |
|---|---|
| `GET /networks/solana/new_pools` | Discover newly created Solana pools every hour (pool, DEX, base/quote token, launch liquidity, volume, trades). |
| `GET /networks/solana/pools/multi/{addresses}` | Batch re-check up to 30 pools at each survival checkpoint (liquidity, FDV, volume, buys/sells). |
| `GET /networks/solana/tokens/{address}/info` | Launch features per token: developer holding %, website/X/Telegram presence, GT score, honeypot flag, launchpad graduation. |

Without a key the collector uses the public GeckoTerminal API (CoinGecko's onchain data, ~30 calls/min). Setting `COINGECKO_API_KEY` switches the same paths to `https://pro-api.coingecko.com/api/v3/onchain` with the `x-cg-pro-api-key` header for higher limits.

## How Solana is used

The report reads Solana mainnet directly over JSON-RPC, so the risk flags are verified on-chain rather than taken from a third party:

- `getMultipleAccounts` (jsonParsed) on each token **mint**: is the **mint authority** still live (more supply can be printed)? Is the **freeze authority** still live (holders can be frozen)? Is it a **Token-2022** mint, and which extensions does it use? Authorities are read at launch and again at 24h and 7 days, so the report can see which teams revoke later.
- `getTokenLargestAccounts` plus `getMultipleAccounts` on the largest token accounts: **top-1 / top-10 holder share**, excluding token accounts owned by the pool itself.

## Run it yourself

Requirements: Python 3.10+ (standard library only, no `pip install`).

```bash
git clone https://github.com/atomicbyte2-ai/solana-survival-report
cd solana-survival-report
cp .env.example .env          # optional: add COINGECKO_API_KEY / SOLANA_RPC_URL
set -a; . ./.env; set +a      # load the optional settings
python collector/collect.py   # one snapshot (≈1–3 min on the public API)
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

On-chain market data provided by [GeckoTerminal](https://www.geckoterminal.com/?utm_source=solana-survival-report&utm_medium=referral) / [CoinGecko API](https://www.coingecko.com/en/api?utm_source=solana-survival-report&utm_medium=referral). Mint account and holder data from Solana mainnet RPC.

## License

MIT
