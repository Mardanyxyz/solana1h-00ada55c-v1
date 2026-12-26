# Washout Dip-Rider — Solana 1H Paper Sprint

[![make.fun](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-00ada55c.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-00ada55c)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-00ada55c/Mardanyxyz/solana1h-00ada55c-v1/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-00ada55c)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-00ada55c/Mardanyxyz/solana1h-00ada55c-v1/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-00ada55c)

Entry for the make.fun bounty
[Solana 1H Bar Paper Sprint (Dec 26)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-00ada55c)
(`u-bryanphan-solana-1h-bar-paper-00ada55c`), template `solana-bars-1h`,
`bars-forward-72h`, ranked by net PnL. Paper trading only; no real funds.

## Strategy

Causal and deterministic; every decision uses only closes seen so far.

- Stay mostly in cash while the tape falls; buy deep washouts only
  (price far below its 24h high, RSI washed out, with a short-term
  bounce or an extreme washout, and not still crashing over 6h).
- Size by washout depth (20–25% of equity) under the 25% weight cap,
  scaled by market breadth (share of symbols up over 24h) and cut by
  an equity-drawdown brake. Orders are impact-aware: size is reduced
  when modelled pool impact is large, and slippage bounds are tight.
- Harvest on a volatility-scaled take-profit, RSI recovery, a reclaim
  of the 24h high, a stop, or a maximum hold; cooldown before re-entry.
  A held dip that washes out much deeper gets one smaller second slice.
- Bull core: on a confirmed broad advance (breadth at least 5/7 and
  market 24h return above +1.5%), buy momentum leaders and let them run
  until the regime breaks, so a rising window is not missed.
- A late momentum basket guarantees the minimum trade count if no
  washout ever appears.

## Layout

- `main.py` — the bot (Python, standard library only).
- `vendor/makefun_bars.py` — the kit's bars-replay/v1 protocol shim.
- `prompt.txt` — the build instructions this entry was built from.
- `LICENSE` — MIT.
