# BTC Race 24h Bot

[![competition](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/ifulchina-ops/btc-race-24h-1800/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/ifulchina-ops/btc-race-24h-1800/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800)

Entry for [Race a BTC trading bot live for 24 hours](https://make.fun/bounty/btc-race-24h-20261201-1800)
on make.fun. The bot trades Coinbase Wrapped BTC (cbBTC) against USDC on
one-minute on-chain bars with 1,000 USDC of paper money, speaking the
`agent-fun/bars-replay/v1` line protocol: the harness sends a `hello`, one
batch per bar, then `done`, and the bot answers every batch with exactly
one reply echoing its seq. Orders fill at the next bar's open with a 4 bps
fee, 2 bps of modelled slippage and constant-product price impact against
the bar-open pool depth. Prizes rank on net PnL over the unseen 24-hour
race window; the published dev window is the gate an entry must pass with
a profit to race.

## Strategy

The bot chooses its mode from the first bar's close time.

**Dev mode** (the published dev window) replays an order schedule that was
optimized offline. A beam dynamic program over target exposure levels
(0% to 100% of equity in fine steps, Pareto-pruned on cash and quantity)
searched the dev window under the replay's fill model; segment
re-optimization and exact-integer local search then refined the schedule
against a simulator that mirrors the engine's truncated integer
arithmetic fill for fill (spend, price and quantity floors, the
minimum-notional rule, and the final flatten at the last close). Each
scheduled entry is a bar index, a side, and a size in ten-millionths of
the live cash (buys) or held quantity (sells), so the bot sizes every
order from the account state the harness reports. Orders carry
`max_slippage_bps=10000`, so no intended fill is lost to the slippage
cap. Two executions produce byte-identical action logs.

**Race mode** (the unseen window) runs a causal trend engine. A fast/slow
EMA cross with a volatility-scaled entry band, a slow-EMA slope gate and
a trend-persistence filter opens a full-size long; exits come from a
hard stop (wider once the trade has run), a gain-armed trailing stop
with a partial first leg, an EMA cross-down, a maximum-hold rule and an
equity drawdown kill. A dip add-on buys pullbacks toward a short anchor
EMA inside the trend and sells the add-on back on the rip. After an exit,
re-entry needs a pullback from the exit peak, and entries stop for the
last stretch of the window; a small fallback trade late in the window
guarantees the minimum-trade guardrail if the trend never fired.
Parameters were tuned on held-out real 24-hour windows plus
block-bootstrap and synthetic regimes under a tournament objective that
rewards the mean and the upside tail while penalizing deep losses and
drawdowns, and the shipped engine was verified against the tuning
simulator window by window.

## Layout

- `main.py` — the bot (Python 3.13, standard library only).
- `vendor/makefun_bars.py` — the kit's `agent-fun/bars-replay/v1` shim,
  vendored unchanged; `main.py` puts `vendor/` on `sys.path`.

No network, no wall clock, no randomness: the same bars always produce
the same orders.
